// The autopilot's loop state and its pure decisions (3.23-autopilot.md, "The loop (router `pa`)" and "Stops, holds and
// decisions"): `.run/mod/loop.json`, project-level, written at every transition and read first at session start. Its
// types live in the contract, types/index.d.ts. Pure, no `$`: autopilot.tsx reads the clock and files and acts.
import type { HoldName, LoopState, LoopStateName, LoopTask, Shell, WaitFor } from '../types'

import { parseExpertContract } from './contract'

export const LOOP_V = 1
export const LOOP_FILE = '.run/mod/loop.json'
/** The owner writes its heartbeat this often (3.23 T5d1). */
export const HEARTBEAT_MS = 15_000 // was 30_000 (autopilot.tsx)
/** The loop runs only in the owner session while its heartbeat is younger than this; older, a session takes it over. */
export const OWNER_STALE_MS = 45_000 // was 120_000; T5d1: three missed heartbeats
/**
 * A run has ended only this long after its last turn.complete (with no busy child and nothing queued to it). T5d1: a
 * `-p` run ended ~25 s after its expert's `done`, before 60 s of quiet, so the routing was never seen (T5c.c3 log).
 */
export const RUN_QUIET_MS = 15_000 // was 60_000
/**
 * With no STATUS yet (no `pendingContract`), a run has ended only after this much silence since the agent's last activity
 * (3.23 T11-fix: a closer ended a turn to wait on its own background shell; read as ended at 15 s, "no contract").
 */
export const NO_CONTRACT_QUIET_MS = 10 * 60_000
/** `talk` ends after this much developer silence, unless Claude's last reply asked something. */
export const TALK_SILENCE_MS = 15 * 60_000
/** A WAIT-FOR's file is polled this often (3.23 T5d2a; pa-session step 2). */
export const WAIT_POLL_MS = 30_000
/** A WAIT-FOR not met this long goes to the review stop. */
export const WAIT_MAX_MS = 50 * 60_000
/** A forward with no turn.complete after it stops counting as queued after this (3.23 T5d2a.c2: undelivered, parent gone). */
export const FORWARD_TTL_MS = 5 * 60_000
/**
 * 3.32.1: no forced route (TerrainDiffusion's coders worked 20 to 59 minutes past their expert's `handoff`). A report
 * in hand this long while something still counts as busy gets one snapshot and one notice per attempt; nothing routes.
 */
export const STALL_NOTICE_MS = 30 * 60_000

const STATES: readonly LoopStateName[] = ['off', 'boundary', 'running', 'routing', 'closing']
const HOLDS: readonly HoldName[] = ['talk', 'report', 'review', 'question', 'plan', 'close', 'window', 'stopped', 'generation', 'session']

export function defaultLoop(): LoopState {
  return {
    v: LOOP_V, ownerSid: '', heartbeatAt: 0, state: 'off', holds: [], task: null, queuedEdits: [], chainStep: '',
    dialog: false, waitFor: null, resumeAt: 0, lastDevAt: 0, lastAnswerAt: 0, talkAnswerAt: 0, lastAnswerAsked: false,
  }
}

const str = (v: unknown): string => (typeof v === 'string' ? v : '')
const num = (v: unknown): number => (typeof v === 'number' && Number.isFinite(v) ? v : 0)

function parseTask(v: unknown): LoopTask | null {
  if (typeof v !== 'object' || v === null) {
    return null
  }
  const t = v as Record<string, unknown>
  if (str(t['id']) === '') {
    return null
  }
  return {
    ...t,
    id: str(t['id']), title: str(t['title']), agent: str(t['agent']), coder: str(t['coder']),
    attempt: num(t['attempt']) || 1, kind: str(t['kind']) || 'task', agentId: str(t['agentId']), startSha: str(t['startSha']),
    spawnedAt: num(t['spawnedAt']), lastCompleteAt: num(t['lastCompleteAt']),
    contract: typeof t['contract'] === 'string' ? t['contract'] : null,
  }
}

function parseWaitFor(v: unknown): WaitFor | null {
  const w = typeof v === 'object' && v !== null ? (v as Record<string, unknown>) : null
  return w === null || str(w['task']) === '' || str(w['file']) === ''
    ? null
    : { task: str(w['task']), file: str(w['file']), literal: str(w['literal']), since: num(w['since']) }
}

/** A plan entry's `wait-for` (`<file> contains <literal>`, a quoted or backticked literal unwrapped); null when it is not one. */
export function waitSpec(spec: string): { file: string; literal: string } | null {
  const m = /^\s*`?(.+?)`?\s+contains\s+(.+?)\s*$/.exec(spec)
  if (m === null) {
    return null
  }
  const literal = (m[2] ?? '').replace(/^(["'`])(.*)\1$/, '$2')
  return literal === '' ? null : { file: m[1] ?? '', literal }
}

/** 3.33.3: the most former experts a task keeps (a respawn per attempt; the oldest drop first). */
export const MAX_FORMER = 20

/**
 * 3.33.3: a task's experts: its current one, then those a respawn of the same task replaced (`formerIds`), whose coders
 * may still work (bfm T22: coder c15 ran on after its cold expert gave the task to a fresh one, and was nobody's).
 */
export function expertsOf(t: LoopTask | null): string[] {
  return t === null ? [] : [...new Set([t.agentId, ...formerOf(t)])].filter(x => x !== '')
}

const formerOf = (t: LoopTask): string[] => (Array.isArray(t.formerIds) ? t.formerIds.filter((x): x is string => typeof x === 'string') : [])

/** 3.33.3: whether an agent was started by one of the task's experts (its `parentId` among `expertsOf`). */
export const taskChild = (t: LoopTask | null, a: { parentId?: string }): boolean =>
  (a.parentId ?? '') !== '' && expertsOf(t).includes(a.parentId ?? '')

/**
 * 3.33.3: where a hand-back addressed to `parent` goes instead: the task's current expert when `parent` is an expert the
 * task replaced (never woken: a send resumes a finished agent from its transcript), with a line saying whose helper it
 * is; null: to `parent`, as addressed.
 */
export function redirectOf(t: LoopTask | null, parent: string, child: string): { to: string; line: string } | null {
  if (t === null || t.agentId === '' || parent === '' || parent === t.agentId || !expertsOf(t).includes(parent)) {
    return null
  }
  return { to: t.agentId, line: `‹pa› ${child} was started by an earlier ${t.id} expert (${parent}). You are ${t.id}'s expert now, so its report comes to you:` }
}

/** 3.33.3: the `formerIds` a spawn for task `id` carries: `prev`'s experts, oldest first, when it is the same task. */
export function formerIdsOf(prev: LoopTask | null, id: string): string[] {
  if (prev === null || prev.id !== id) {
    return []
  }
  return [...new Set([...formerOf(prev), prev.agentId])].filter(x => x !== '').slice(-MAX_FORMER)
}

/** 3.24 T17b: whose model and effort an approved plan records (`plan_edit.py approve --planner`): the latest `pa-planner`
 * the presenting caller spawned (Claude briefs it, then presents its draft), else the caller itself. */
export function plannerIdOf(list: readonly { id: string; type: string; parentId?: string }[], caller: string): string {
  const mine = list.filter(a => a.type === 'pa-planner' && a.parentId === caller)
  return mine[mine.length - 1]?.id ?? caller
}

/** loop.json text as a LoopState: tolerant (a bad field takes its default, unknown fields are kept); default when absent or unreadable. */
export function parseLoop(text: string | null): LoopState {
  const d = defaultLoop()
  if (text === null) {
    return d
  }
  let doc: unknown
  try {
    doc = JSON.parse(text)
  } catch {
    return d
  }
  if (typeof doc !== 'object' || doc === null || Array.isArray(doc)) {
    return d
  }
  const o = doc as Record<string, unknown>
  const state = STATES.find(s => s === o['state']) ?? d.state
  const holds = Array.isArray(o['holds']) ? (o['holds'] as unknown[]).filter((h): h is HoldName => HOLDS.includes(h as HoldName)) : []
  const queued = Array.isArray(o['queuedEdits']) ? (o['queuedEdits'] as unknown[]) : []
  return {
    ...o,
    v: LOOP_V, ownerSid: str(o['ownerSid']), heartbeatAt: num(o['heartbeatAt']), state, holds, task: parseTask(o['task']),
    queuedEdits: queued.flatMap(q => {
      const e = typeof q === 'object' && q !== null ? (q as Record<string, unknown>) : {}
      return str(e['command']) === '' ? [] : [{ command: str(e['command']), why: str(e['why']), at: num(e['at']), caller: str(e['caller']) }]
    }),
    chainStep: str(o['chainStep']), dialog: o['dialog'] === true, waitFor: parseWaitFor(o['waitFor']), resumeAt: num(o['resumeAt']),
    lastDevAt: num(o['lastDevAt']), lastAnswerAt: num(o['lastAnswerAt']),
    talkAnswerAt: num(o['talkAnswerAt'] ?? o['lastAnswerAt']), lastAnswerAsked: o['lastAnswerAsked'] === true,
  }
}

export function serializeLoop(s: LoopState): string {
  return `${JSON.stringify(s, null, 1)}\n`
}

/** The hold on top of the stack, or null. */
export function topHold(s: LoopState): HoldName | null {
  return s.holds[s.holds.length - 1] ?? null
}

/** Pushes a hold once: `talk` overlays any other (always on top); another hold goes beneath a `talk`. */
export function pushHold(s: LoopState, hold: HoldName): LoopState {
  if (s.holds.includes(hold)) {
    return s
  }
  const holds = [...s.holds]
  if (hold !== 'talk' && holds[holds.length - 1] === 'talk') {
    holds.splice(holds.length - 1, 0, hold)
  } else {
    holds.push(hold)
  }
  return { ...s, holds }
}

/** Removes the named hold wherever it sits. */
export function popHold(s: LoopState, hold: HoldName): LoopState {
  return s.holds.includes(hold) ? { ...s, holds: s.holds.filter(h => h !== hold) } : s
}

/** 3.33.2 (GitHub #22): the process that owns the loop, loop.json's `ownerProc` (register.tsx's procOf); '' when an
 * older mod wrote the file. */
export const ownerProcOf = (s: LoopState): string => str((s as { ownerProc?: unknown }).ownerProc)

/**
 * This session runs the loop: nobody owns it, the owner's heartbeat is older than OWNER_STALE_MS, or (3.33.2) the owner
 * is a desktop-app session an older mod left holding it (`ownerDesktop`). Else, when both are known, by the process
 * (3.33.2): a `/clear` keeps its process, and the same session resumed in a second terminal is another one. With no
 * `ownerProc` (an older mod's file), by the session: its own, or T13b.c4's `prevSid`, this process's session before a
 * `/clear`.
 */
export function ownsLoop(s: LoopState, sid: string, now: number, prevSid = '', proc = '', ownerDesktop = false): boolean {
  if (s.ownerSid === '' || now - s.heartbeatAt > OWNER_STALE_MS || ownerDesktop) {
    return true
  }
  const op = ownerProcOf(s)
  return op !== '' && proc !== '' ? op === proc : s.ownerSid === sid || (prevSid !== '' && s.ownerSid === prevSid)
}

/**
 * This session takes the loop over (T5d1): it runs it, and the owner is another session, the heartbeat is stale (a
 * restart under the same id) or (3.33.2) the owner was a desktop-app session. A takeover with a task running and no stop
 * runs recovery.
 */
export function takesOver(s: LoopState, sid: string, now: number, prevSid = '', proc = '', ownerDesktop = false): boolean {
  return ownsLoop(s, sid, now, prevSid, proc, ownerDesktop) &&
    (s.ownerSid !== sid || now - s.heartbeatAt > OWNER_STALE_MS || ownerDesktop)
}

/** 3.33.2: a live owner: its heartbeat is younger than OWNER_STALE_MS. */
export const ownerLive = (s: LoopState, now: number): boolean => s.ownerSid !== '' && now - s.heartbeatAt <= OWNER_STALE_MS

/** 3.33.2 (GitHub #22): the answer to every message in a Claude desktop app session: PA3 runs in a terminal only. With a
 * live owner the project is already open in a terminal; else the two commands that open it, one a line (Windows
 * PowerShell 5 has no `&&`). */
export function desktopText(root: string, terminalLive: boolean): string {
  const head = '**Project Architect runs in a terminal only. The Claude desktop app is not supported.**'
  return terminalLive
    ? `${head}\n\nThis project is already open in a terminal: close this session and continue there.`
    : `${head}\n\nClose this session, open a terminal and run:\n\n\`\`\`\ncd "${root}"\nclaude\n\`\`\``
}

/** 3.33.2 (GitHub #22): the answer to every message in a second window on the project (another process owns the loop). */
export const SECOND_WINDOW_TEXT = '**Project Architect runs in one window per project, and this project is already open in ' +
  'another window.**\n\nClose this window and continue working in that one.'

/** 3.36.6 (GitHub #28): the wiki page on running PA3 with a Team or Enterprise login or managed settings. */
export const TEAM_PAGE = 'https://github.com/Druthulu/ProjectArchitect/wiki/Team-and-Enterprise'

/** 3.36.6 (GitHub #28): the answer to every message where Claude Code's built-in guard passes over PA3's mods: PA3's
 * mods are installed as the person's, not the organization's (refusalOf's settings-read probe). */
export const GUARD_TEXT = '**Project Architect can\'t run here: Claude Code\'s built-in guard (`cc-plugin-sec-default`) ' +
  'skips hooks PA3 needs.**\n\nThe guard loads on a Team or Enterprise login and on a computer with managed settings. ' +
  'There, PA3 runs only when your admin installs its two mods as your organization\'s. Without that it can\'t refuse ' +
  'compaction, keep the main session small or pick up after `/clear`. The steps for your admin:\n\n' + TEAM_PAGE +
  '\n\nPA3 does nothing until then. Once your admin has made the change, start Claude Code again (`/exit`, then `claude`).'

/** 3.36.6: the answer to every message where the organization's managed settings set `allowManagedHooksOnly`. */
export const HOOKS_ONLY_TEXT = '**Project Architect can\'t run here: your organization\'s managed settings turn on ' +
  '`allowManagedHooksOnly`.**\n\nThat setting stops the hooks in your own settings file, and PA3 needs them: its ' +
  'session start, its updates and its checks run there. PA3 does not support it:\n\n' + TEAM_PAGE +
  '\n\nPA3 does nothing while it is on.'

/** 3.28.1 T15: background shells (Bash `run_in_background`), recorded by pa-watch per agent in
 * `.run/mod/<sid>/shells.json` (`{ <agentId>: Shell[] }`) from start to completion notice; `exit` set when it ended badly. */
export const SHELLS_FILE = 'shells.json'

/** 3.32.1 T5: each helper's parent as pa-watch saw its Agent call return, `.run/mod/<sid>/parents.json` (`{ <child>: <parent> }`):
 * Claude Code leaves `parentId` out of `$.agent.list()` for some helpers. */
export const PARENTS_FILE = 'parents.json'
/** parents.json's child → parent pairs, non-empty strings only; {} for a missing or broken file. */
export function parentsOf(text: string | null): Record<string, string> {
  let v: unknown
  try {
    v = JSON.parse(text ?? '')
  } catch {
    return {}
  }
  if (typeof v !== 'object' || v === null || Array.isArray(v)) return {}
  return Object.fromEntries(Object.entries(v as Record<string, unknown>).filter((e): e is [string, string] => typeof e[1] === 'string' && e[1] !== ''))
}
/** The list with parents.json's parent first, else the list's own `parentId`. */
export function withParents<T extends { id: string; parentId?: string }>(list: readonly T[], parents: Record<string, string>): T[] {
  return list.map(a => (parents[a.id] === undefined ? a : { ...a, parentId: parents[a.id] }))
}

/** shells.json's records by agent, each well-formed; {} for a missing or broken file. */
export function shellsOf(text: string | null): Record<string, Shell[]> {
  let v: unknown
  try {
    v = JSON.parse(text ?? '')
  } catch {
    return {}
  }
  if (typeof v !== 'object' || v === null || Array.isArray(v)) return {}
  const out: Record<string, Shell[]> = {}
  for (const [agentId, list] of Object.entries(v as Record<string, unknown>)) {
    const shells = (Array.isArray(list) ? list : []).flatMap((x: unknown) => {
      const j = typeof x === 'object' && x !== null ? (x as Record<string, unknown>) : {}
      if (str(j['id']) === '') return []
      const sh: Shell = { id: str(j['id']), name: str(j['name']), at: num(j['at']), type: str(j['type']) }
      if (typeof j['exit'] === 'number') sh.exit = j['exit']
      if (typeof j['ended'] === 'number') (sh as Shell & { ended?: number }).ended = j['ended'] // 3.32.11 T2: when a failed shell ended
      if (j['moved'] === true) sh.moved = true // 3.32.1 T3: Claude Code pushed it into the background at its time limit
      if (str(j['desc']) !== '') sh.desc = str(j['desc']) // 3.34.1: the Bash call's description, the run's title
      if (str(j['guard']) !== '') sh.guard = str(j['guard']) // 3.37.3: the handover reads the run's pace there
      if (str(j['out']) !== '') sh.out = str(j['out'])
      return [sh]
    })
    if (shells.length > 0) out[agentId] = shells
  }
  return out
}

/** What a hand-back or answer waits on (`WAITING: shell <what is running>`), null when it is not a shell wait. */
export function waitingShell(text: string): string | null {
  const m = /^\s*WAITING:\s*shell\b[ \t:]*(.*)/i.exec(text)
  return m === null ? null : (m[1] ?? '').trim()
}

/** The live shells (no `exit`) of these agents. */
export function shellsOut(shells: Record<string, Shell[]>, ids: string[]): Shell[] {
  return ids.flatMap((id) => (shells[id] ?? []).filter((s) => s.exit === undefined))
}

/** 3.37.3: the handover message to a coder whose run outlasts its cache (policy.handoverDue): `logs` the runs' logs, `py` the
 * project's interpreter. The run goes on by itself; the coder ends while it is still warm, so the run's end never wakes it. */
export const handoverText = (logs: readonly string[], py: string, why: string): string =>
  `‹pa› Hand ${logs.length === 1 ? 'your run' : 'your runs'} over to your expert now: ${why}. Nothing is stopped: ` +
  `${logs.length === 1 ? 'the run goes on' : 'the runs go on'} without you. In this turn: 1. commit what is green, and write your log: what the ` +
  'run does, what to do with its result, what is left, what you learned; ' +
  `2. ${logs.map(l => `\`${py} tools/pa_guard.py --release ${l}\``).join(' and ')} (your shell ends, the run does not); ` +
  `3. hand back \`handoff\`, naming ${logs.length === 1 ? "the run's log" : "the runs' logs"} and the next step. Start nothing new.`

/** The spinner's frames; the frame comes from the clock. */
export const SPINNER = ['◐', '◓', '◑', '◒'] as const

/** The note Claude gets when a task's expert or coder hands back to wait on its background shell (3.28.1 T15 part d). */
export const shellNotice = (task: string, role: string, id: string, what: string): string =>
  `‹pa› ${task}'s ${role} (${id}) is waiting on a background shell${what === '' ? '' : `: ${what}`}. It picks up by itself ` +
  'when the shell ends. Tell the developer in one plain line: what is running, for which task, and that it picks up by itself.'

/** The text recovery sends the running task's expert (T5d1). */
export const CONTINUE_TEXT = 'continue: the session restarted; continue your task from your last step; your brief and the plan are unchanged'

/**
 * The text `release(stopped)` sends the stopped agent to resume it under the same id (3.23 T11-fix2): a stop is the
 * developer's (Ctrl+C), so the loop never resumes one on its own.
 */
export function stoppedText(note: string): string {
  return `continue: the developer stopped you and now wants you to go on.${note.trim() === '' ? '' : ` ${note.trim()}`} ` +
    'Check what your coder left (git status, git diff) before continuing; a coder stopped mid-edit may have left partial changes.'
}
/** 3.33: a child's hand-back its expert never got (autopilot's stop check): who, when (ms), the report, its type. */
export type UnreadReport = { id: string; at: number; text: string; type: string }

/** 3.33: how much of an unread report a stop notice carries. */
export const UNREAD_CHARS = 1_500

/** 3.36.7: how much of a question's or a block's text Claude's stop notice carries (was 800: bfm T22's 1,736-character
 * report would have lost its last lines, what it asked Claude to do). */
export const BLOCK_CHARS = 2_000

/** 3.36.7: Claude Code's notice that an agent's run ended (`completed`), not one that it stopped while its own background
 * work runs (2.1.299+: "waiting on its own background work"; it resumes when that work reports). */
export function runEndedNotice(text: string): boolean {
  return /<status>completed<\/status>/.test(text) && !/waiting on its own background work/i.test(text)
}

/**
 * 3.36.7: the words an expert whose run ended on its own left without a report: its last message to main (a note with
 * no report word, shown only) and its last text, the note first; '' when it left neither. bfm T22 2026-12-05: its report
 * went as a plain message, it ended its turn waiting for Claude, and the loop said it went away without a report.
 */
export function endedWords(note: string, last: string): string {
  const n = note.trim()
  const l = last.trim() === '.' ? '' : last.trim()
  if (n === '' || l === '' || n.includes(l)) {
    return n !== '' ? n : l
  }
  return `${n}\n\nIts last words: ${l}`
}

/**
 * 3.33: Claude's notice when a task's expert stops with no contract. Only Claude Code's `killed` is a stop the developer
 * made (Ctrl+C); `failed` is an error; anything else (`absent`: gone from the agent list) is no Ctrl+C: the expert went
 * away without a report. bfm-decomp 2026-11-23: on a full disk its coder's report ("the disk is full") was lost on the
 * way, and the notice blamed a Ctrl+C nobody pressed. `unread`, a child's report the expert never got, rides along.
 */
/** 3.39.0 (GitHub #32): Claude Code's error kinds a resume can't get past; any other (`overloaded`, `server_error`, ...) may. */
export const FIXED_ERRORS: readonly string[] = ['model_not_found', 'invalid_request', 'authentication_failed', 'billing_error',
  'oauth_org_not_allowed', 'account_on_hold', 'verification_required', 'cloud_credential_error']
const ERROR_CHARS = 240

/** `T3's expert couldn't start: the API refused its model, claude-opus-5-6 ("There's an issue ...").` and whether a resume can
 * help, for a failed expert whose last request was refused (refusalOf); '' when nothing was read. */
export function failedText(task: string, ref: { error?: string; text?: string } | null): string {
  const error = ref?.error ?? ''
  if (error === '' && (ref?.text ?? '') === '') {
    return ''
  }
  const said = (ref?.text ?? '').replace(/\s+/g, ' ').trim()
  const quote = said === '' ? error : said.length > ERROR_CHARS ? `${said.slice(0, ERROR_CHARS)} …` : said
  if (error === 'model_not_found') {
    const model = /selected model \(([^)]+)\)/.exec(said)?.[1] ?? ''
    return `${task}'s expert couldn't start: the API refused its model${model === '' ? '' : `, ${model}`} ("${quote}"). ` +
      'The task is paused; resuming won\'t help until the model is changed: tell the developer.'
  }
  return FIXED_ERRORS.includes(error)
    ? `${task}'s expert stopped on an error: "${quote}". The task is paused; resuming won't help until that is fixed: tell the developer.`
    : `${task}'s expert stopped on an error: "${quote}". The task is paused; you may resume it yourself once that has passed.`
}

export function stopNotice(task: string, agentId: string, status: string, unread: UnreadReport | null, now: number, ref: { error?: string; text?: string } | null = null): string {
  const who = `${task}'s expert`
  const mins = unread === null ? 0 : Math.round((now - unread.at) / 60_000)
  const when = mins < 1 ? 'moments' : `${String(mins)} min`
  const text = unread === null ? '' : unread.text.length > UNREAD_CHARS ? `${unread.text.slice(0, UNREAD_CHARS)} …` : unread.text
  const report = unread === null ? '' : ` Its ${unread.type || 'helper'} ${unread.id} handed back ${when} ago, and that ` +
    `report never reached the expert:\n${text}\n`
  if (status === 'failed') {
    const known = failedText(task, ref)
    return known !== '' ? `${known}${report}`
      : `${who} failed: reason unknown (an error, not the developer).${report} The task is paused; you may resume it yourself.`
  }
  const go = 'A go they already gave counts: if their latest message asked for this task or the work to go on'
  if (status === 'killed') {
    return `${who} was stopped (Ctrl+C); its coder too if it had one.${report} The task is paused until the developer ` +
      `wants it to go on. ${go}, resume it now (release stopped); otherwise ask them.`
  }
  return `${who} went away without a report: ${agentId} left Claude Code's agent list, and it was not a Ctrl+C (a ` +
    `Ctrl+C shows as killed).${report} The task is paused. Tell the developer plainly what happened, never as a ` +
    `Ctrl+C${unread === null ? '' : ', and what the report says'}. Recommend resuming only when nothing blocks the work ` +
    `(a full disk needs space first). ${go} and nothing blocks it, resume it now (release stopped); otherwise ask them.`
}

/** A loop agent absent from `$.agent.list()` this long after its spawn counts as killed (T11-fix2). */
export const ABSENT_MS = 15_000

/**
 * A loop agent's liveness from its `$.agent.list()` status (T11-fix2; engine AgentStatus): `pending`, `running` and
 * `waiting` (on its own background work) are busy, never ended; `idle` and `completed` go to runEnded's rules;
 * `killed` and `failed` are stopped, and so is an agent absent from the list ABSENT_MS after its spawn.
 */
export function liveness(status: string | undefined, sinceSpawn: number): 'busy' | 'idle' | 'stopped' {
  if (status === undefined) {
    return sinceSpawn > ABSENT_MS ? 'stopped' : 'busy'
  }
  return status === 'killed' || status === 'failed' ? 'stopped' : status === 'idle' || status === 'completed' ? 'idle' : 'busy'
}

/** The running-now note's word for an agent's status (T11-fix2): `stopped`, `waiting`, else '' (at work or idle). */
export function statusWord(status: string | undefined): string {
  return status === undefined || status === 'killed' || status === 'failed' ? 'stopped' : status === 'waiting' ? 'waiting' : ''
}

/**
 * The task's run has ended: no busy child, nothing queued to it, and RUN_QUIET_MS since its last turn.complete (one seen).
 * T5d2a.c2: and RUN_QUIET_MS since its children went idle (`childIdleAt`): a coder's `completed` can be listed a tick
 * before its hand-back's forward request lands.
 * T11-fix: with no `pendingContract`, NO_CONTRACT_QUIET_MS since the latest of lastCompleteAt, childIdleAt and
 * `activityAt` (the watcher facts' `updatedAt`, reset by any step the agent takes).
 * 3.24 T13A: `handbackAt`, the agent's hand-back time (0 none): once it is in, no RUN_QUIET_MS wait from the last turn
 * (round 2: 15 s of silence after the curator's hand-back); the wait stays where no hand-back arrived, and from children
 * that went idle after it (their hand-back's forward may still land).
 */
export function runEnded(task: LoopTask, childrenBusy: number, queuedToIt: number, now: number, activityAt = 0, handbackAt = 0): boolean {
  const idleAt = task.childIdleAt ?? 0
  const quiet = childrenBusy === 0 && queuedToIt === 0 && task.lastCompleteAt > 0 &&
    (handbackAt > 0 || now - task.lastCompleteAt >= RUN_QUIET_MS) &&
    ((handbackAt > 0 && handbackAt >= idleAt) || now - idleAt >= RUN_QUIET_MS)
  return quiet && ((task.pendingContract ?? null) !== null ||
    now - Math.max(task.lastCompleteAt, task.childIdleAt ?? 0, activityAt) >= NO_CONTRACT_QUIET_MS)
}

/**
 * Messages queued to the task's expert (3.23 T5c): a `steer` sent after its last turn.complete counts 1 until the next;
 * T5d2a: so does the router's forward of its child's hand-back (a revived run read as ended before it, "no contract"),
 * for at most FORWARD_TTL_MS (T5d2a.c2: an undelivered forward never gets its turn.complete).
 */
export function queuedTo(task: LoopTask, now: number): number {
  const fwd = task.forwardAt ?? 0
  return ((task.steerAt ?? 0) > task.lastCompleteAt ? 1 : 0) + (fwd > task.lastCompleteAt && now - fwd < FORWARD_TTL_MS ? 1 : 0)
}

/**
 * 3.32.1: an agent done in all but name: it handed back (`handbackAt`, not a `WAITING:` line) and took no tool call
 * since (its facts' `updatedAt`, a second's slack). Its busy listing and its live shells are leftovers, not work.
 */
export function doneInName(handbackAt: number, activityAt: number): boolean {
  return handbackAt > 0 && activityAt <= handbackAt + 1_000
}

/**
 * 3.32.1: the one notice Claude gets when a report is routed past leftovers (`what`: names); T2: `snapshot`, the
 * diagnostic snapshot's path when one was written.
 */
export function leftoverNotice(task: string, route: string, what: string[], snapshot = ''): string {
  return `‹pa› ${task}'s expert reported ${route} and the loop went on, but ${what.join(', ')} was left running in Claude ` +
    "Code after handing back. Tell the developer in one line, naming it: if they don't need it, they can stop it in " +
    `/tasks.${snapshot === '' ? '' : ` A diagnostic snapshot is at ${snapshot}.`}`
}

/** 3.32.1: the one notice when a report has been in hand STALL_NOTICE_MS and the loop still waits; nothing is routed. */
export function stallNotice(task: string, route: string, what: string[], snapshot = ''): string {
  return `‹pa› ${task}'s expert reported ${route} 30 minutes ago, and the loop is still waiting for ${what.join(', ')}.` +
    `${snapshot === '' ? '' : ` A diagnostic snapshot is at ${snapshot}.`} Tell the developer in one line; if it isn't ` +
    'needed, they can stop it in /tasks.'
}

/** The text a `steer` sends the running task's expert. */
export function steerText(text: string): string {
  return `‹pa› A correction from the developer, relayed by Claude: ${text}\n` +
    'Work out what it means for your task, tell your running coder with SendMessage what to stop, keep or undo (never stop it), and log the correction under Deviations.'
}

/** 3.23 T13d.c3: a confirmation that only says done is not sent to Claude (each one wakes it for a turn): a bare
 * `released: review|generation|question`, `released: stopped (resumed)`, `queued: …`, a plain `applied: …`, `steered: T<n>`. Refusals,
 * `applied: … (not committed: …)`, `released: stopped (restarted, …)` and a release with added text are sent.
 * 3.24 T13A (decision 3): `released: talk|close` too are quiet: a release Claude made itself, nothing refused or changed
 * (round 2: `released: talk` woke Claude for a reply that repeated its answer). The 3.23 record (`fbd6850f`) sent them
 * only because c3's brief did not list them; it gives no reason. */
export function quietReply(line: string): boolean {
  const l = line.trim()
  if (l.includes('\n')) {
    return false
  }
  return /^released: (report|review|generation|question|session|talk|close|batch)$/.test(l) || l === 'released: stopped (resumed)' || /^queued: /.test(l) ||
    (/^applied: /.test(l) && !l.includes('(not committed: ')) || /^steered: \S+$/.test(l) || /^drive: \S+$/.test(l)
}

export type Route = 'done' | 'handoff' | 'review' | 'question' | 'block'

/** The route of an expert's contract text: a missing or unparseable one, `blocked` or any other status is a block. */
export function routeStatus(contract: string | null): Route {
  const c = contract === null ? null : parseExpertContract(contract)
  switch (c?.status) {
    case 'done':
      return 'done'
    case 'handoff':
      return 'handoff'
    case 'review':
      return 'review'
    case 'question':
      return 'question'
    default:
      return 'block'
  }
}

export type Release = { ok: true; state: LoopState; note: string } | { ok: false; refused: string }

/** `release({hold, note})`: ends the named hold; `review` is refused while the task is still open. */
export function releaseHold(s: LoopState, r: { hold: HoldName; note: string }, taskOpen: boolean): Release {
  if (!s.holds.includes(r.hold)) {
    return { ok: false, refused: `not held: ${r.hold}` }
  }
  if (r.hold === 'review' && taskOpen) {
    return { ok: false, refused: `mark ${s.task?.id ?? 'the task'} done or reopen it first` }
  }
  return { ok: true, state: popHold(s, r.hold), note: r.note }
}

/** A `plan_edit` now is a decision on the stop (applied at once), not a change queued for the boundary. 3.30.1: the
 * developer's stop too (`stopped`, a pause included): no expert works then, and a reorder must land before it goes on. */
export function editIsDecision(s: LoopState): boolean {
  return s.holds.includes('report') || s.holds.includes('review') || s.holds.includes('question') || s.holds.includes('stopped')
}

/**
 * 3.39.3: a `tools/plan_edit.py` call (its arguments) that adds a task, or moves or marks one other than the running one. It
 * goes into the plan while the task runs: the running task's own row stays as it is, and what the statusline and Claude read
 * is the order that runs (bfm: T38 and T39, put first at 00:45, stood behind T36 until T34 ended at 03:19).
 */
export function ordersPlan(args: readonly string[], running: string): boolean {
  const [sub = '', ...rest] = args
  if (sub === 'add-task') {
    return true
  }
  for (let i = 0; (sub === 'move' || sub === 'set-status') && i < rest.length; i += 1) {
    const word = rest[i] ?? ''
    if (!word.startsWith('--')) {
      return word !== running && !word.startsWith(`${running}.`)
    }
    i += word.includes('=') ? 0 : 1 // an option's value
  }
  return false
}

/** 3.30.1: the plan statuses that set a held or cut-off task back: it is not resumed but set aside (Terrain T9: `blocked`). */
export const SET_BACK: readonly string[] = ['queued', 'blocked', 'superseded', 'done']

/** 3.30.1: the tasks set aside with their progress (loop.json `setAside`), id → the attempt cut short; {} when none. */
export function setAsideOf(s: LoopState): Record<string, { attempt: number }> {
  const v = s.setAside
  if (typeof v !== 'object' || v === null || Array.isArray(v)) {
    return {}
  }
  return Object.fromEntries(Object.entries(v).filter(([, x]) => typeof x === 'object' && x !== null && Number.isFinite(x.attempt)))
}

/** 3.32.1 T5 (#6): a pick's spawn refused because Claude Code's auto-mode check gave no verdict is tried again after this. */
export const SPAWN_RETRY_MS = 30_000
/** The no-verdict refusals of one task attempt; the last of them holds `question`. */
export const SPAWN_RETRIES = 3
/** A spawn refusal that says the auto-mode check gave no verdict or no answer (a transient Claude Code fault). */
export function noVerdict(deny: string): boolean {
  return /\bno (verdict|answer)\b/i.test(deny)
}
/** loop.json `spawnRetry` when well formed, else null. */
export function spawnRetryOf(s: LoopState): { task: string; attempt: number; n: number; at: number } | null {
  const v = s.spawnRetry
  return typeof v === 'object' && v !== null && typeof v.task === 'string' && Number.isFinite(v.attempt) &&
    Number.isFinite(v.n) && Number.isFinite(v.at) ? v : null
}

/**
 * Silence ends `talk` (the only hold it ends): on top, 15 min since the developer's last message and Claude's last
 * answer to him (3.28.1 T9b: an answer after a mod notice does not count), and that answer asked nothing.
 */
export function silenceReleases(s: LoopState, now: number): boolean {
  return topHold(s) === 'talk' && !s.lastAnswerAsked && now - Math.max(s.lastDevAt, s.talkAnswerAt) >= TALK_SILENCE_MS
}

/** An open task from `plan_edit.py show --tasks` rows (`T3 | next | agent | …`), whatever it waits for: the first next or queued
 * one; '' none. The close asks it. */
export function openTaskOf(rows: string): string {
  for (const line of rows.split(/\r?\n/)) {
    const [id = '', status = ''] = line.split('|').map(c => c.trim())
    if (/^T\d/.test(id) && (status === 'next' || status === 'queued')) {
      return id
    }
  }
  return ''
}

/** The `taskCount` the loop keeps in loop.json (an extra field, set at each spawn, 3.34): `[done, total]`
 * of the plan's non-superseded tasks (planCounts, the statusline's count); null none. An older mod's `taskPos` (the row
 * among all plan rows, 3.23 T13) is never read. */
export const taskCountIn = (s: LoopState): [number, number] | null => {
  const p = (s as LoopState & { taskCount?: unknown }).taskCount
  return Array.isArray(p) && p.length === 2 && p.every(v => typeof v === 'number' && Number.isFinite(v)) ? [p[0] as number, p[1] as number] : null
}

/** The band's loop line (3.23 T13): `Phase <p> · <task> · <done>/<total> · held: <holds>` (3.34: the statusline's count),
 * the close step (`close: assemble`) in place of the task while the chain runs; '' when the loop is off, or has no task,
 * hold or close step. */
export function bandLine(s: LoopState, phase: string): string {
  if (s.state === 'off' || (s.task === null && s.holds.length === 0 && s.chainStep === '')) {
    return ''
  }
  const parts = [`Phase ${s.chainPhase || phase || '?'}`]
  const count = taskCountIn(s)
  if (s.chainStep !== '') {
    parts.push(`close: ${s.chainStep}`)
  } else if (s.task !== null) {
    parts.push(s.task.id, ...(count === null || count[1] === 0 ? [] : [`${String(count[0])}/${String(count[1])}`]))
  }
  if (s.holds.length > 0) {
    parts.push(`held: ${s.holds.join(', ')}`)
  }
  return parts.join(' · ')
}

/**
 * The line the router puts before the developer's first message while the loop is active and `talk` is not held yet;
 * null otherwise. 3.23 T13d.c11: while `session` is held (a session start; nothing has started since), the waiting line
 * instead, on each developer message until the release. 3.32 B8: in `coop` neither: nothing to repeat to the developer.
 */
export function talkLine(s: LoopState, coop = false, next = ''): string | null {
  if (coop) {
    return null
  }
  if (s.holds.includes('session')) {
    const what = s.task !== null ? s.task.id : s.state === 'closing' ? 'the phase close' : s.holds.includes('generation')
      ? "the next generation's start" : 'the next step'
    return `‹pa› the loop is waiting for you: nothing has started or continued since this session began (waiting: ${what}). ` +
      'Call release({hold: "session"}) only when the developer asks for the work to go on. A question about where ' +
      'things stand, or any other talk, is not that: just answer it.'
  }
  if (s.state === 'off' || s.holds.includes('talk')) {
    return null
  }
  const running = s.task === null ? 'no task' : s.task.id
  return `‹pa› the queue is held while you talk (${running} running; next: ${next || 'none listed'}). ` +
    'Call release({hold: "talk"}) when the conversation is done or does not touch the plan.'
}

// 3.32 B8: `drive`, pa.json, read each tick (no restart). `autopilot`, the default: the queue runs up to the close
// question. `coop`: talk is the default. The queue moves only for a batch Claude locks in with the developer
// (`release({hold: "batch", tasks})`, loop.json `batch`); `talk` is never pushed, so a running batch is never interrupted;
// its end is the one notice, with the results. No hold or waiting line, no close question, no plan-needed nudge; the
// phase closes on the developer's word (`release({hold: "close"})`, no `close` hold needed).
export type Drive = 'autopilot' | 'coop'

/** pa.json's `drive`; anything but `coop`, a missing key or a bad file included, is `autopilot`. */
export function driveOf(paText: string | null): Drive {
  try {
    return (JSON.parse(paText ?? '') as { drive?: unknown } | null)?.drive === 'coop' ? 'coop' : 'autopilot'
  } catch {
    return 'autopilot'
  }
}

/** pa.json with `drive` set: its one line replaced, so the rest of the file stays as it is; null on a bad file. */
export function withDrive(paText: string | null, drive: Drive): string | null {
  let o: unknown
  try {
    o = JSON.parse(paText ?? '')
  } catch {
    return null
  }
  if (typeof o !== 'object' || o === null || Array.isArray(o)) {
    return null
  }
  const text = paText ?? ''
  return /"drive"\s*:\s*"[^"]*"/.test(text)
    ? text.replace(/"drive"\s*:\s*"[^"]*"/, `"drive": "${drive}"`)
    : `${JSON.stringify({ ...o, drive }, null, 2)}\n`
}

/** The locked-in batch's task ids (loop.json `batch`); [] none. */
export function batchOf(s: LoopState): string[] {
  const v = (s as LoopState & { batch?: unknown }).batch
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string' && x !== '') : []
}

/** A batch ended: its tasks' summaries, for Claude to bring back. */
export const batchDoneNotice = (ids: readonly string[], sums: Record<string, { title: string; summary: string }>): string => {
  const lines = Object.entries(sums).filter(([id]) => ids.some(b => id.split('.')[0] === b.split('.')[0]))
    .map(([id, x]) => `${id} ${x.title}: ${x.summary.replace(/\s*\r?\n\s*/g, ' ')}`)
  return `‹pa› The batch is done (${ids.join(', ')}).` + (lines.length === 0 ? ' No task left a summary.' : ` Each task's summary:\n${lines.join('\n')}\n`) +
    ' Bring the results to the developer, and end with what you recommend doing next and why.'
}

/** `held(window)` is over: its `resume_at` has passed. */
export function windowResumes(s: LoopState, now: number): boolean {
  return s.holds.includes('window') && s.resumeAt > 0 && now >= s.resumeAt
}

/** 3.32.22 (GitHub #17): a usage limit's restart waits this long past the window's reset. */
export const LIMIT_SLACK_MS = 2 * 60_000

/** One reading of a usage window (`$.session.usage().rateLimits`). */
export type RateLimit = { kind: string; percentUsed: number; resetsAt?: string }

/** The usage limit the account is at: the window at or over 100% whose reset is still ahead (the latest reset when several
 * are), or null. */
export function usageLimit(limits: readonly RateLimit[], now: number): { kind: string; resetsAt: number } | null {
  let best: { kind: string; resetsAt: number } | null = null
  for (const l of limits) {
    const at = Date.parse(l.resetsAt ?? '')
    if (l.percentUsed >= 100 && Number.isFinite(at) && at > now && (best === null || at > best.resetsAt)) {
      best = { kind: l.kind, resetsAt: at }
    }
  }
  return best
}

// 3.38.0 (GitHub #33): the buffer. The last percent of the 5-hour and the weekly limit (pa.json `usage_buffer`, 2 each) is
// kept for the developer's chat: the running task hands over at its edge and goes on after the reset, and no task starts
// in it. A new task needs more room in the 5-hour limit, by subscription tier (pa/limits.py RESERVE; it was 90% for
// everyone). With `anthropic_usage_credits` on and credits that can pay, the week has no buffer: work goes on past 100%.
// 3.39.0 (GitHub #32): with `gateway_limits` on, a gateway in front of Claude Code handles the limits: no buffer, no room
// check (limitHit is null); a limit an agent really hits still stops its task (refusalOf, usageLimit).
export type UsageRules = { five: number; week: number; credits: boolean; gateway?: boolean }
export const BUFFER_PCT = 2

/** pa.json's `usage_buffer` (`{"5h": n, "7d": n}`, or one number for both; 0 to 50), `anthropic_usage_credits` and
 * `gateway_limits`. A missing or unusable value is the default (pa/limits.py `settings` reads them the same way). */
export function usageRules(paText: string | null): UsageRules {
  type Settings = { usage_buffer?: unknown; anthropic_usage_credits?: unknown; gateway_limits?: unknown } | null
  const read = (): Settings => {
    try {
      return JSON.parse(paText ?? '') as Settings
    } catch {
      return null
    }
  }
  const o = read()
  const raw = o?.usage_buffer
  const pct = (key: string): number => {
    const n = typeof raw === 'object' && raw !== null ? (raw as Record<string, unknown>)[key] : raw
    return typeof n === 'number' && n >= 0 && n <= 50 ? n : BUFFER_PCT
  }
  return { five: pct('5h'), week: pct('7d'), credits: o?.anthropic_usage_credits === true, gateway: o?.gateway_limits === true }
}

/** `pa_ledger.py limits rules`: what a new task needs of the 5-hour limit on top of the buffer, whether credits can pay
 * (and when Anthropic said so), and the last known readings. An unreadable answer: Max's room, no credits, no readings. */
export type LimitDoc = { reserve: number; canPay: boolean; readAt: number; limits: RateLimit[] }
export function limitDocOf(stdout: string): LimitDoc {
  let o: Record<string, unknown> = {}
  try {
    const v: unknown = JSON.parse(stdout)
    o = typeof v === 'object' && v !== null && !Array.isArray(v) ? v as Record<string, unknown> : {}
  } catch {
    o = {}
  }
  const rows = Array.isArray(o['limits']) ? o['limits'] as Record<string, unknown>[] : []
  return {
    reserve: typeof o['reserve'] === 'number' ? o['reserve'] : 5, canPay: o['can_pay'] === true, readAt: num(o['read_at']) * 1000,
    limits: rows.flatMap(r => (typeof r?.['kind'] === 'string' && typeof r['pct'] === 'number' && typeof r['resets_at'] === 'number'
      ? [{ kind: r['kind'], percentUsed: r['pct'], resetsAt: new Date(r['resets_at'] * 1000).toISOString() }] : [])),
  }
}

export type LimitHit = { kind: string; pct: number; resetsAt: number }

/** The window whose edge is reached, the latest reset when both are; null none, and always null while a gateway handles the
 * limits (3.39.0). `reserve`: a new task's room in the 5-hour limit, 0 for the running one. `paying`: usage credits carry
 * the week past its end. */
export function limitHit(limits: readonly RateLimit[], rules: UsageRules, o: { reserve: number; paying: boolean }, now: number): LimitHit | null {
  if (rules.gateway === true) {
    return null
  }
  let best: LimitHit | null = null
  for (const l of limits) {
    const line = l.kind === 'five_hour' ? 100 - rules.five - o.reserve : l.kind === 'seven_day' && !o.paying ? 100 - rules.week : Infinity
    const at = Date.parse(l.resetsAt ?? '')
    if (l.percentUsed >= line && Number.isFinite(at) && at > now && (best === null || at > best.resetsAt)) {
      best = { kind: l.kind, pct: l.percentUsed, resetsAt: at }
    }
  }
  return best
}

/** loop.json's `limitHold` beside the `window` hold: the window it waits for and why: `buffer` (the running task handed over),
 * `start` (a new task had no room, with the room asked for) or `refused` (a request was refused). */
export type LimitHold = { kind: string; by: 'buffer' | 'start' | 'refused'; reserve: number }
export function limitHoldOf(s: LoopState): LimitHold | null {
  const v = (s as LoopState & { limitHold?: unknown }).limitHold
  const o = typeof v === 'object' && v !== null ? v as Record<string, unknown> : {}
  const by = o['by'] === 'buffer' || o['by'] === 'start' || o['by'] === 'refused' ? o['by'] : null
  return by === null ? null : { kind: str(o['kind']), by, reserve: num(o['reserve']) }
}

/** What refused a failed agent's last request, from its transcript: a usage window (`five_hour`, `seven_day`, its reset 0 when
 * the row has none), the `fable` limit, or `other`; null when its last answer is no error, or nothing can be read. 3.39.0
 * (GitHub #32): `other` carries Claude Code's error kind (`model_not_found`, `overloaded`, ...) and its text, for stopNotice. */
export type Refusal = { kind: string; resetsAt: number; error?: string; text?: string }
export function refusalOf(jsonl: string | null): Refusal | null {
  for (const line of (jsonl ?? '').split('\n').reverse()) {
    if (!line.includes('"assistant"')) {
      continue
    }
    let r: { type?: unknown; isApiErrorMessage?: unknown; error?: unknown; quotaLimits?: Record<string, unknown>; message?: { content?: unknown } }
    try {
      r = JSON.parse(line) as typeof r
    } catch {
      continue
    }
    if (r?.type !== 'assistant') {
      continue
    }
    if (r.isApiErrorMessage !== true) {
      return null
    }
    const kind = str(r.quotaLimits?.['rateLimitType'])
    if (r.error === 'rate_limit' && kind !== '') {
      return { kind, resetsAt: num(r.quotaLimits?.['resetsAt']) * 1000 }
    }
    const c: unknown = r.message?.content
    const textOf = (x: unknown): string => (typeof x === 'object' && x !== null && typeof (x as { text?: unknown }).text === 'string' ? (x as { text: string }).text : '')
    const said = Array.isArray(c) ? c.map(textOf).join(' ').trim() : typeof c === 'string' ? c.trim() : ''
    if (r.error === 'rate_limit' && /reached your Fable\b.* limit/i.test(JSON.stringify(r.message?.content ?? ''))) {
      return { kind: 'fable', resetsAt: 0 }
    }
    return { kind: 'other', resetsAt: 0, error: str(r.error), text: said }
  }
  return null
}

/** A task held at a usage limit carries `stopped.status` `limit:<kind>`; its kind, or null for any other stop. */
export const limitKindOf = (status: string | undefined): string | null =>
  status !== undefined && status.startsWith('limit:') ? status.slice('limit:'.length) : null

/** The developer's name for a limit window: `5-hour limit`, `weekly limit`, `Fable limit`, else `usage limit`. */
export const limitName = (kind: string): string =>
  kind === 'five_hour' ? '5-hour limit' : kind.startsWith('seven_day') ? 'weekly limit' : kind === 'fable' ? 'Fable limit' : 'usage limit'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const hm = (d: Date): string => `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`

/** When a limit's pause ends, in local time: `at 18:52`; a weekly one with its day, `Nov 10, 12:02`. */
export function limitWhen(kind: string, resumeAt: number): string {
  const d = new Date(resumeAt)
  return kind === 'five_hour' ? `at ${hm(d)}` : `${MONTHS[d.getMonth()] ?? ''} ${String(d.getDate())}, ${hm(d)}`
}

/** The transcript line when a task is held at a usage limit: `‹pa› T7 paused: 5-hour limit reached. Resumes at 18:52.`; a
 * weekly one with its day, `Resumes Nov 10, 12:02.` */
export const limitHeldLine = (id: string, kind: string, resumeAt: number): string =>
  `‹pa› ${id} paused: ${limitName(kind)} reached. Resumes ${limitWhen(kind, resumeAt)}.`

const pctText = (n: number): string => `${String(Math.floor(n * 10) / 10)}%`

/** 3.38.0: the lines at the buffer: the running task's hand-over asked for, the task paused, a new one that has no room. */
export const bufferAskedLine = (id: string, hit: LimitHit): string =>
  `‹pa› ${pctText(hit.pct)} of the ${limitName(hit.kind)} is used, and the rest is kept for you. ${id} is saving its progress and will pause.`
export const bufferHeldLine = (id: string, hit: LimitHit, resumeAt: number): string =>
  `‹pa› ${id} paused with its progress saved: ${pctText(hit.pct)} of the ${limitName(hit.kind)} is used. Resumes ${limitWhen(hit.kind, resumeAt)}.`
export const startHeldLine = (id: string, hit: LimitHit, resumeAt: number): string =>
  `‹pa› ${id} waits: ${pctText(hit.pct)} of the ${limitName(hit.kind)} is used. Starts ${limitWhen(hit.kind, resumeAt)}.`

/** The transcript line when a task held at a usage limit restarts; 3.38.0: at the Fable limit it goes on at once. */
export const limitResumedLine = (id: string, kind: string): string =>
  kind === 'fable' ? `‹pa› ${id} goes on with a fresh expert: the Fable limit is reached.` : `‹pa› ${id} resumed after the ${limitName(kind)}.`

/** The running-now note while `held(window)`: what waits, for which limit, until when; '' otherwise. */
export function limitNote(s: LoopState): string {
  const h = limitHoldOf(s)
  if (h === null || !s.holds.includes('window')) {
    return ''
  }
  const what = s.task !== null && limitKindOf(s.task.stopped?.status) !== null ? `${s.task.id} is paused` : 'the next task waits'
  return `‹pa› running now: no task · ${what} at the ${limitName(h.kind)} and goes on by itself ${limitWhen(h.kind, s.resumeAt)}`
}

/** What the running task's expert gets at the buffer. Nothing is stopped: it and its coder come to a safe point. */
export function bufferText(hit: LimitHit, resumeAt: number): string {
  return `‹pa› ${pctText(hit.pct)} of the ${limitName(hit.kind)} is used, and the rest is kept for the developer's chat, so this task pauses now. ` +
    'Tell your running coder with SendMessage to commit what is good, note where it stands and hand back at its next safe point (never stop it). ' +
    'A guarded run or an external coder may go on: note its log. Then write your progress and return `handoff`, as at the context threshold. ' +
    `A fresh expert goes on from it by itself (${limitWhen(hit.kind, resumeAt)}). If the task is a step or two from done, finish it instead.`
}

/** Claude's notice when credits begin to pay, once per limit. */
export const EXTERNAL_PAGE = 'https://github.com/Druthulu/ProjectArchitect/wiki/External-coders'
export const creditsNotice = (kind: string, resetsAt: number): string =>
  `‹pa› The ${limitName(kind)} is used up, and Anthropic Usage Credits pay for the work from now on, until ${limitWhen('seven_day', resetsAt)}. ` +
  "Tell the developer in two short sentences: that credits are paying now, as this project's `anthropic_usage_credits` allows, and that external " +
  `coders cost about 4 to 30 times less in our bench (${EXTERNAL_PAGE}). Work goes on; nothing waits for an answer.`

/** The agent to spawn for a plan entry's column (3.25 T6b: one agent per role): no column, or an old expert type
 * (`expert-opus55`, `expert-fable`, their `-5m` twins), is `pa-expert`; another column passes through, a `-5m` twin as
 * its 1h type. 3.37.0: a plan names no effort; every expert runs at its ladder row. */
export function agentFor(column: string | null): string {
  const c = (column ?? '').trim()
  if (c === '' || c === '-' || c === '—' || /^expert-/.test(c)) {
    return 'pa-expert'
  }
  return c.endsWith('-5m') ? c.slice(0, -3) : c
}

// 3.23 T6a1: an approved generation or phase plan being installed (loop.json `install`, an extra field), a step a tick so
// a crash resumes at the recorded step: `start` (a generation plan written and committed; a phase draft linted),
// `from-draft`, `approve`, `asks` (one ask per rules line, then per candidates line; `asked` the request id, `answer`
// its answer, null while owed), `commit`.
export type Install = {
  kind: 'generation' | 'phase'
  path: string
  title: string
  rules: string[]
  candidates: string[]
  caller: string
  step: 'start' | 'from-draft' | 'approve' | 'asks' | 'commit'
  i: number
  asked: string
  answer: string | null
  applied: string[]
  phase: string
}

const STEPS: readonly Install['step'][] = ['start', 'from-draft', 'approve', 'asks', 'commit']
const strs = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [])

/** loop.json's install in progress, null none. */
export function installOf(s: LoopState): Install | null {
  const v = (s as LoopState & { install?: unknown }).install
  if (typeof v !== 'object' || v === null) {
    return null
  }
  const o = v as Record<string, unknown>
  const kind = o['kind'] === 'generation' || o['kind'] === 'phase' ? o['kind'] : null
  if (kind === null || str(o['path']) === '') {
    return null
  }
  return {
    kind, path: str(o['path']), title: str(o['title']), rules: strs(o['rules']), candidates: strs(o['candidates']), caller: str(o['caller']),
    step: STEPS.find(x => x === o['step']) ?? 'start', i: num(o['i']), asked: str(o['asked']),
    answer: typeof o['answer'] === 'string' ? o['answer'] : null, applied: strs(o['applied']), phase: str(o['phase']),
  }
}

export const RULE_OPTIONS: readonly string[] = ['add (Recommended)', 'reject']
export const CANDIDATE_OPTIONS: readonly string[] = ['build this phase', 'defer', 'drop']

/** A lint run's ERROR lines, joined; '' none. */
export function lintErrors(out: string): string {
  return out.split(/\r?\n/).map(l => l.trim()).filter(l => l.startsWith('ERROR')).join('; ')
}

/** 3.32.10: a `rules` or `candidates` entry: its line (the first) and the planner's note under it, '' when none (the
 * simple-English why the mod draws as a card before the line's picker). */
export function proposalOf(entry: string): { line: string; note: string } {
  const [first = '', ...rest] = entry.split(/\r?\n/)
  return { line: first.trim(), note: rest.join('\n').trim() }
}

/** A rules line (`M13: <title>`, else the title alone under `nextId`) as `rules_add.py add` arguments. */
export function ruleArgs(line: string, nextId: string, origin: string): string[] {
  const m = /^\s*(?:-\s*)?([A-Za-z]+\d+(?:\.\d+)?)\s*[:|—]\s*(.+)$/.exec(line)
  const id = m?.[1] ?? nextId
  const title = (m?.[2] ?? line.replace(/^\s*-\s*/, '')).trim()
  return ['add', '--id', id, '--title', title, '--origin', origin]
}

/** 3.32.11 T14: an auditor's `- Rule candidate: <sentence> | from: <the row>` line: the sentence and the row ('' when
 * none); null for any other line (a tool candidate). */
export function ruleCandidateOf(line: string): { sentence: string; from: string } | null {
  const m = /^\s*(?:-\s*)?Rule\s+candidate:\s*(.+?)(?:\s*\|\s*from:\s*(.*))?$/i.exec(line)
  return m === null ? null : { sentence: (m[1] ?? '').trim(), from: (m[2] ?? '').trim() }
}

/** The next free `M<n>` among rule file names. */
export function nextRuleId(names: readonly string[]): string {
  const ns = names.map(n => /^M(\d+)\.md$/.exec(n)?.[1]).filter((x): x is string => x !== undefined).map(Number)
  return `M${String(ns.length === 0 ? 1 : Math.max(...ns) + 1)}`
}

/** An audit candidates line (`- Tool candidate: <name> | does: … | replaces: … | …`): its name, what it does, what it replaces. */
export function candidateOf(line: string): { name: string; does: string; replaces: string } {
  const body = line.replace(/^\s*-?\s*(?:Tool|Rule)\s+candidate:\s*/i, '').trim()
  const fields = body.split('|').map(f => f.trim())
  const name = fields[0] ?? body
  const get = (k: string): string => fields.find(f => f.startsWith(`${k}:`))?.slice(k.length + 1).trim() ?? ''
  return { name, does: get('does') || name, replaces: get('replaces') || `${name} is in place` }
}

// 3.23 T6a2: the generation start (launch.py mode `planner-gen`) or the migration curate line (any mode), loop.json
// `genStart`, a step a tick: `inbox` (status.py inbox-consume, then launch.py --state-json for curate, audit_flag and
// deferred), `ask` (the curator ask, `asked` the request id, `answer` null while owed), `curator` and `audit` (a loop
// agent: `agentId` spawned, its last answer read at runEnded), `notice` (one notice to Claude), `done`. `sid`: the
// session it ran in (a pause is asked again next session).
export type GenStart = {
  kind: 'gen' | 'migration'
  sid: string
  step: 'inbox' | 'ask' | 'curator' | 'audit' | 'notice' | 'done'
  curate: string
  auditFlag: string
  deferred: { id: string; text: string }[]
  asked: string
  answer: string | null
  agentId: string
  spawnedAt: number
  lastCompleteAt: number
  childBusy: boolean
  childIdleAt: number
  recap: string
  audit: string
}

const GEN_STEPS: readonly GenStart['step'][] = ['inbox', 'ask', 'curator', 'audit', 'notice', 'done']

/** A fresh generation-start record. */
export function newGenStart(kind: GenStart['kind'], sid: string, curate = ''): GenStart {
  return {
    kind, sid, step: 'inbox', curate, auditFlag: '', deferred: [], asked: '', answer: null, agentId: '', spawnedAt: 0,
    lastCompleteAt: 0, childBusy: false, childIdleAt: 0, recap: '', audit: '',
  }
}

/** launch.py --state-json's `deferred` list. */
export function deferredOf(v: unknown): { id: string; text: string }[] {
  return (Array.isArray(v) ? (v as unknown[]) : []).flatMap(x => {
    const o = typeof x === 'object' && x !== null ? (x as Record<string, unknown>) : {}
    return str(o['id']) === '' ? [] : [{ id: str(o['id']), text: str(o['text']) }]
  })
}

/** loop.json's generation start, null none. */
export function genStartOf(s: LoopState): GenStart | null {
  const v = (s as LoopState & { genStart?: unknown }).genStart
  if (typeof v !== 'object' || v === null) {
    return null
  }
  const o = v as Record<string, unknown>
  const kind = o['kind'] === 'gen' || o['kind'] === 'migration' ? o['kind'] : null
  if (kind === null) {
    return null
  }
  return {
    kind, sid: str(o['sid']), step: GEN_STEPS.find(x => x === o['step']) ?? 'inbox', curate: str(o['curate']), auditFlag: str(o['auditFlag']),
    deferred: deferredOf(o['deferred']), asked: str(o['asked']), answer: typeof o['answer'] === 'string' ? o['answer'] : null,
    agentId: str(o['agentId']), spawnedAt: num(o['spawnedAt']), lastCompleteAt: num(o['lastCompleteAt']), childBusy: o['childBusy'] === true,
    childIdleAt: num(o['childIdleAt']), recap: str(o['recap']), audit: str(o['audit']),
  }
}

export const CURATE_OPTIONS: readonly string[] = ['Run it now (Recommended)', 'Pause']

/** 3.24 T7b: the project's first run in 3.2 from `.claude/pa.json` (T5's `first_run: {from, at}`, pending while
 * `migrated` ≠ "3.2"): the curator's line `curate: migration 3.2 -> gen 3.2 · FROM: <from> · MEMORY: <dir>`; '' none. */
export function firstRunLine(paText: string | null, memoryDir: string): string {
  let o: Record<string, unknown>
  try {
    const v: unknown = JSON.parse(paText ?? '')
    o = typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : {}
  } catch {
    return ''
  }
  const fr = o['first_run']
  if (typeof fr !== 'object' || fr === null || o['migrated'] === '3.2') {
    return ''
  }
  return `curate: migration 3.2 -> gen 3.2 · FROM: ${str((fr as Record<string, unknown>)['from']) || 'unknown'} · MEMORY: ${memoryDir}`
}

/** The curator ask's question (pa-session.md:86-89). */
export const curateQuestion = (curate: string): string => `The memory curator runs at every generation start (${curate}). Run it now?`

/** Where the curator archives demoted memories: `gen<G>.md` (G the closing generation); for a migration the line's
 * target (`-> gen 3.2`: `gen3.2.md`, 3.24 T7b), else `genlegacy.md`. */
export function archiveOf(curate: string): string {
  const g = /closing gen\s+(\d+)/.exec(curate)?.[1]
  const m = /migration.*?->\s*gen\s+([\w.]+)/.exec(curate)?.[1]
  return `.claude-state/memory/gen${/migration/.test(curate) ? (m ?? 'legacy') : (g ?? '<G>')}.md`
}

const natKey = (x: string): (string | number)[] => x.split(/(\d+)/).map((p, i) => (i % 2 === 1 ? Number(p) : p))
function natCmp(a: string, b: string): number {
  const x = natKey(a)
  const y = natKey(b)
  for (let i = 0; i < Math.max(x.length, y.length); i += 1) {
    const p = x[i]
    const q = y[i]
    if (p === undefined || q === undefined) {
      return p === undefined ? -1 : 1
    }
    const c = typeof p === 'number' && typeof q === 'number' ? p - q : String(p).localeCompare(String(q))
    if (c !== 0) {
      return c
    }
  }
  return 0
}

/** The newest `PhaseEnd_*.md` among `phase-ends/` names (natural order), its phase id and the one before; null none. */
export function phaseEndsOf(names: readonly string[]): { newest: string; previous: string; phase: string } | null {
  const pes = names.flatMap(n => {
    const m = /^PhaseEnd_(?:Phase)?(.+)\.md$/.exec(n)
    return m === null ? [] : [{ name: n, phase: m[1] ?? '' }]
  }).sort((a, b) => natCmp(a.phase, b.phase))
  const last = pes[pes.length - 1]
  return last === undefined ? null : { newest: last.name, previous: pes[pes.length - 2]?.name ?? '', phase: last.phase }
}

/** The generation start's one notice to Claude: the recap and archive, the audit counts, the deferred items, the plan. */
export function genNotice(o: {
  kind: GenStart['kind']
  curate: string
  recap: string
  audit: { verdicts: string; fixed: string; candidates: string } | null
  auditText: string
  deferred: readonly { id: string; text: string }[]
}): string {
  const out = [o.kind === 'gen' ? '‹pa› Generation start.' : `‹pa› The memory curator ran (${o.curate}).`]
  if (o.curate !== '') {
    out.push(`memory curator recap:\n${o.recap.trim() === '' ? '(no recap)' : o.recap.trim()}`,
      `archived memories: ${archiveOf(o.curate)} (tell the developer, in case he wants to keep something)`)
  }
  if (o.audit !== null) {
    out.push(`auditor: VERDICTS ${o.audit.verdicts || '?'}, FIXED ${o.audit.fixed || '?'}, CANDIDATES ${o.audit.candidates || '?'}; ` +
      'its candidates are in phase-ends/current/AUDIT.md; carry them in plan(candidates)')
  } else if (o.auditText.trim() !== '') {
    out.push(`auditor: no contract: ${o.auditText.trim().slice(0, 400)}`)
  }
  if (o.deferred.length > 0) {
    out.push(`deferred items:\n${o.deferred.map(d => `- ${d.id}: ${d.text}`).join('\n')}\n` +
      'settle these with the developer (tools/discussion.py triage) before drafting')
  }
  if (o.kind === 'gen') {
    out.push('a generation plan is needed: brief pa-planner for it and present its draft with plan(kind: generation)')
  }
  return out.join('\n')
}

// 3.23 T6a2: drift at boundaries (pa-session.md:166-170): loop.json `drift`, one ask per `managed.py drift` row.
export type DriftRow = { rel: string; ids: string }
export type Drift = { rows: DriftRow[]; i: number; asked: string; answer: string | null; done: string[] }
export const DRIFT_OPTIONS: readonly string[] = ['stamp (Recommended)', 'decline']

/** `managed.py drift` output (`none`, or `<rel> | base … | <sha8> | edited in <ids>` lines) as rows. */
export function driftRows(out: string): DriftRow[] {
  return out.split(/\r?\n/).map(l => l.trim()).filter(l => l !== '' && l !== 'none' && l.includes('|')).map(l => {
    const f = l.split('|').map(x => x.trim())
    const ed = f.find(x => x.startsWith('edited in')) ?? ''
    return { rel: f[0] ?? '', ids: ed.replace(/^edited in\s*/, '') || '—' }
  }).filter(r => r.rel !== '')
}

export const driftQuestion = (r: DriftRow): string =>
  `${r.rel} differs from the installed copy (edited in ${r.ids}). Keep it as your version?`

/** loop.json's drift asks in progress, null none. */
export function driftOf(s: LoopState): Drift | null {
  const v = (s as LoopState & { drift?: unknown }).drift
  if (typeof v !== 'object' || v === null) {
    return null
  }
  const o = v as Record<string, unknown>
  const rows = (Array.isArray(o['rows']) ? (o['rows'] as unknown[]) : []).flatMap(x => {
    const r = typeof x === 'object' && x !== null ? (x as Record<string, unknown>) : {}
    return str(r['rel']) === '' ? [] : [{ rel: str(r['rel']), ids: str(r['ids']) }]
  })
  return rows.length === 0
    ? null
    : { rows, i: num(o['i']), asked: str(o['asked']), answer: typeof o['answer'] === 'string' ? o['answer'] : null, done: strs(o['done']) }
}

// 3.23 T6a2: hook-context lines (session_start.py's update lines, renewal.py's renewal line).
const CONTEXT_RE = /PA3: (?:update available|the installed copy|this project's files|the plan renewal day)/

/** The update and renewal lines in a hook-context row's text, each from its `PA3:` on. */
export function contextLines(text: string): { kind: 'update' | 'renewal'; line: string }[] {
  return text.split(/\r?\n/).flatMap(l => {
    const m = CONTEXT_RE.exec(l)
    if (m === null) {
      return []
    }
    const line = l.slice(m.index).trim()
    return [{ kind: line.startsWith('PA3: the plan renewal day') ? 'renewal' as const : 'update' as const, line }]
  })
}

/** 3.28.6 T19: an update line's fact without its steps (`Upgrade: auto: … run …`, `Say \`update pa3\` to run …`): in a
 * `mod: on` session the mod owns the update, so neither Claude nor the journal's seed gets a pre-3.2 router's command. */
export function updateFact(line: string): string {
  const i = line.search(/\s(?:Upgrade: |Say `update pa3`)/)
  return i < 0 ? line : line.slice(0, i).trim()
}

// 3.24 T6: the update ask is on in production, so this notice (a trial without PA_MOD_UPDATE=1) only reports the line.
export const updateNotice = (line: string): string =>
  `‹pa› PA3 says: ${line.replace(/\.\s*$/, '')}. Mention it to the developer once.`
export const renewalNotice = (line: string): string =>
  `‹pa› ${line} Ask the developer for the day once this session, then run the line's command with the day in place of <day>.`

// The update ask (3.24 T6: on in production, PA_MOD_PA3_DIR empty; a trial forces it with PA_MOD_UPDATE=1): loop.json `update`.
export type UpdateAsk = { line: string; asked: string; answer: string | null }
export const UPDATE_OPTIONS: readonly string[] = ['Update now (Recommended)', 'Later']

/** loop.json's update ask, null none. */
export function updateOf(s: LoopState): UpdateAsk | null {
  const v = (s as LoopState & { update?: unknown }).update
  const o = typeof v === 'object' && v !== null ? (v as Record<string, unknown>) : null
  return o === null || str(o['line']) === ''
    ? null
    : { line: str(o['line']), asked: str(o['asked']), answer: typeof o['answer'] === 'string' ? o['answer'] : null }
}

/** 3.28.1 T14: a running session checks for a newer release this often (the session start checks too). 3.35.2 (his
 * word: "lets do 15 minute updates"): was 8 hours; one fetch serves the machine (session_start.py MOD_FETCH_FRESH_S). */
export const RELEASE_CHECK_MS = 15 * 60_000
/** 3.32.9: the journal roll-up's period while a session runs (register.tsx); 3.35.2: its own, the update check's was. */
export const JOURNAL_ROLLUP_MS = 8 * 3_600_000
/** 3.35.2: under `upgrade: ask`, a release put off ("Not now") is asked again this long after its picker. */
export const RELEASE_ASK_AGAIN_MS = 8 * 3_600_000
/** 3.35.2: an update's kind from the two versions: the first two numbers differ, a feature update; else a hotfix. */
export function updateKind(from: string, to: string): string {
  const two = (v: string): string | null => /^\d+\.\d+/.exec(v)?.[0] ?? null
  const f = two(from), t = two(to)
  return f !== null && t !== null && f !== t ? 'feature update' : 'hotfix'
}
/** 3.35.2: Claude's one line once an update loaded by itself (his words from the silent-updates note); its notice
 * carries the `update` toast (his word: "toast and push once an update happens. just to alert the user that an pa
 * update happened, no action required"), raised with that line (one toast, in the your-turn toast's place). */
const updatedLine = (version: string, kind: string): string =>
  `**PA3 updated to ${version}** (${kind}): <what changed, in one plain sentence>. No action needed; work goes on.`
/** The check's release (`{version, kind, state}`, state `later` | `install`) for the statusline's green line
 * (pa/statusline.py): "available", "installs at the next safe point", then "installed" once the installed VERSION
 * reaches it. The mod empties it when it starts. */
export const RELEASE_MARKER = '.run/mod/release.json'
/** The restart that loads an installed update: a resume is a new process (the mod, the agents, the session-start
 * check all load) and keeps the session id; /clear starts none of it. */
export const RESTART = '/exit, then claude --continue (not /clear); you\'ll pick up where you left off'
/** 3.28.2 T16: the restart line Claude relays on its own line, after a blank line, in bold. */
export const RESTART_LINE = '**To load it: /exit, then claude --continue (not /clear)**'
/** 3.28.2 T16: the first start after an installed release: Claude's first line, so the restart doesn't read as a loop.
 * 3.35: also the mod's own reload after an install (no restart): with `from`, what changed comes with it (the install's
 * report waits for this, so Claude says it once); work goes on by itself (no session hold). */
export const loadedNotice = (version: string, from = '', pa3 = ''): string =>
  (from !== '' && from !== version
    ? `‹pa› PA3 updated from ${from} to ${version}, and this session loaded it by itself (no restart). Read ` +
      `${pa3}/CHANGES.md for the entries after ${from} up to ${version}, then tell the developer this one line, ` +
      `before anything else:\n\n${updatedLine(version, updateKind(from, version))}\n\nWork goes on by itself; carry ` +
      'on as usual.'
    : `‹pa› PA3 ${version} was installed and this start loaded it. Say this one line first, before anything else:\n\n` +
      `**Project Architect ${version} is installed and loaded.**\n\nThen carry on as usual: work goes on by itself.`)
/** 3.29.1 T8: the start hook's note that this session start's update check has answered (pa/hooks/session_start.py
 * `_start_checked`): `{session, at (s), update}`. */
export const START_CHECK = '.run/mod/start-check.json'
/** 3.29.1 T8: how long work waits for that note before going on (a broken hook must not freeze the project). */
export const START_CHECK_WAIT_MS = 120_000
/** A note this much older than the mod's session start belongs to an earlier start of the same session (a resume). */
const START_CHECK_SKEW_MS = 60_000
/** 3.29.1 T8: this start's check: `pending` (no answer yet), `update` (it started an update run), `done`, or `timeout`. */
export function startCheckState(text: string | null, sid: string, startAt: number, now: number, ranAt = 0): 'pending' | 'update' | 'done' | 'timeout' {
  let doc: unknown = null
  try {
    doc = text === null ? null : JSON.parse(text)
  } catch {
    doc = null
  }
  const o = typeof doc === 'object' && doc !== null ? (doc as Record<string, unknown>) : {}
  const at = typeof o['at'] === 'number' ? o['at'] * 1000 : 0
  // 3.37.1: a load right after an update run (`ranAt`, its end) is the mod's own reload: this session's check, answered
  // before the run, still counts (bfm 2026-12-22: a run of 96 s made it too old, and work waited the whole two minutes)
  const reloaded = ranAt > at && startAt >= ranAt && startAt - ranAt < START_CHECK_SKEW_MS
  if (o['session'] === sid && (at >= startAt - START_CHECK_SKEW_MS || reloaded) && o['state'] !== 'checking') { // 3.29.2: still checking
    return o['update'] === true ? 'update' : 'done'
  }
  return now - startAt >= START_CHECK_WAIT_MS ? 'timeout' : 'pending'
}
/** 3.30.2: this start's update check got no answer from PA3's source in time (its fetch failed or timed out). */
export function startCheckOffline(text: string | null, sid: string, startAt: number): boolean {
  let doc: unknown = null
  try {
    doc = text === null ? null : JSON.parse(text)
  } catch {
    doc = null
  }
  const o = typeof doc === 'object' && doc !== null ? (doc as Record<string, unknown>) : {}
  const at = typeof o['at'] === 'number' ? o['at'] * 1000 : 0
  return o['session'] === sid && at >= startAt - START_CHECK_SKEW_MS && o['state'] === 'offline'
}
/** 3.32.5: the command that updates PA3 by hand, run in the project (the prompt's `!` runs it there). 3.33.4 (GitHub
 * #23): an interpreter path with a space is quoted, one shell word. */
export const manualUpdate = (python: string): string =>
  `${python === '' ? 'python' : /\s/.test(python) ? `"${python}"` : python} tools/pa3_update.py`
/** 3.33.4 (GitHub #23): the update run's environment over the session's: Python's UTF-8 mode, which the detached run
 * and its installer steps inherit, so a profile path's letter outside the Windows code page cannot break it. */
export const UPDATE_ENV: Readonly<Record<string, string>> = { PYTHONUTF8: '1' }

/** 3.36.15: what a notice about one session start says (offlineNotice's 'start' form). A resume reloads the session's
 * outbox, so such a notice that never reached Claude (bfm: two starts closed within seconds) reached the next start's
 * Claude as that start's news ("could not reach", seconds before "PA3 updated"); a start drops them first. */
export const START_NOTICE_MARK = 'The update check at this start '
export function withoutStartNotices<T extends { kind: string; text: string }>(outbox: readonly T[]): T[] {
  return outbox.filter(m => !(m.kind === 'other' && m.text.includes(START_NOTICE_MARK)))
}

/** 3.30.2: said once when this start's update check got no answer, so the statusline's vanished line is no mystery.
 * 3.32.5: the 8-hour check says it too (`check`), and both give the command that updates PA3 by hand. */
export const offlineNotice = (cmd: string, when: 'start' | 'check' = 'start'): string =>
  `‹pa› ${when === 'start' ? START_NOTICE_MARK : 'The update check PA3 runs every 15 minutes '}could not reach PA3's source, so ` +
  'no update was looked for. PA3 checks again every 15 minutes. Tell the developer in one line, with ' +
  `the command that updates PA3 by hand, to type in the prompt: \`! ${cmd}\`.`

/** 3.36: this start's update check refused the source or its newest release (pa.release), why; '' none. */
export function startCheckRefused(text: string | null, sid: string, startAt: number): string {
  let doc: unknown = null
  try {
    doc = text === null ? null : JSON.parse(text)
  } catch {
    doc = null
  }
  const o = typeof doc === 'object' && doc !== null ? (doc as Record<string, unknown>) : {}
  const at = typeof o['at'] === 'number' ? o['at'] * 1000 : 0
  const why = typeof o['refused'] === 'string' ? o['refused'] : ''
  return o['session'] === sid && at >= startAt - START_CHECK_SKEW_MS ? why : ''
}
/** 3.36.10: this start's refusal is the public scan's (start-check.json `scan`): a release that passes fixes it. */
export function startCheckScan(text: string | null): boolean {
  try {
    const o = text === null ? null : (JSON.parse(text) as unknown)
    return typeof o === 'object' && o !== null && (o as Record<string, unknown>)['scan'] === true
  } catch {
    return false
  }
}
/** 3.36: an update refused (its source, or its newest release, failed PA3's release check: the signature, its lines,
 * its archive): nothing was installed and the installed PA3 is unchanged, so work goes on; the statusline's red line
 * until a check passes. 3.36.10: "release check", not "signature check" (bfm, 3.36.8: an archive mismatch was told as
 * a signature failure), and never a later release that installs itself (bfm's Claude said "simply wait for 3.36.10"). */
export const refusedNotice = (why: string, reinstall: string): string =>
  `‹pa› A PA3 update was refused: ${why}. Nothing was installed: the PA3 already installed is unchanged, and work ` +
  'goes on. Tell the developer once, in plain words, that an update did not pass PA3\'s release check and was not ' +
  `installed, and that to fix it they ${reinstall}. Never say a later release will install by itself: until they ` +
  'do this, PA3 cannot update.'
/** 3.36.10: the newest release did not pass its public scan (the public workflow's `release scan`): it is held, and
 * the next release that passes installs by itself; nothing for the developer to do, and no reinstall (a fresh install
 * holds it the same way). */
export const scanHeldNotice = (why: string): string =>
  `‹pa› A PA3 update is held: ${why}. Nothing was installed: the PA3 already installed is unchanged, and work goes ` +
  'on. Tell the developer once, in plain words, that the newest PA3 release did not pass its public virus scan, so ' +
  'PA3 stays on the version it has and installs the next release that passes, by itself. There is nothing for them ' +
  'to do, and reinstalling would not help.'
/** 3.36.10: the newest release has waited this long for its public scan when the statusline says so. */
export const SCAN_WAIT_SAY_MS = 24 * 3_600_000
/** 3.36: the reinstall step when the update check does not say it (pa.release.REINSTALL). */
export const REINSTALL_STEP = 'download PA3 again from https://github.com/Druthulu/ProjectArchitect (Code, then ' +
  'Download ZIP) and run install.cmd (Windows) or ./install.sh from its project-architect-3.0 folder'

/** 3.32.5: an update that failed: a manual update is required, and no work starts until it is done or the developer
 * skips it for the session. */
export function updateFailedNotice(version: string, cmd: string, rc?: number, tail?: string): string {
  // a standing failure (a later session start): no exit code or output in hand, only the log
  const what = rc === undefined
    ? `‹pa› the last automatic PA3 update${version === '' ? '' : ` to ${version}`} failed; its output is in ${UPDATE_LOG}.\n`
    : `‹pa› the automatic PA3 update${version === '' ? '' : ` to ${version}`} failed (exit ${String(rc)}); its whole ` +
      `output is in ${UPDATE_LOG}. Its end:\n${tail ?? ''}\n`
  return `${what}Tell the developer, in this shape: the line **Automatic update ` +
    'failed: manual update required.**, one plain sentence on what failed (from the output), then on its own line the ' +
    `command to type in the prompt:\n\n\`! ${cmd}\`\n\nand, once it finishes: ${RESTART}. Start no work until they ` +
    'update: to any request for work, say the bold line and the command again. If they say, in any words, to go on ' +
    'without updating, call release({hold: "skip-update"}): work goes on for this session, and PA3 asks again at its ' +
    'next check.'
}
/** 3.29.1 T9: a task paused on the developer's request, found at a session start once the update check let work go on. */
export const pausedNotice = (id: string): string =>
  `‹pa› ${id} was paused on the developer's request before the last session ended, and it has not resumed. Ask them in ` +
  'one line, such as "The session was paused on your request. Ready to resume?"; on their yes, in any words, call ' +
  'release({hold: "stopped"}).'
/** 3.30.1: a paused task's expert handed back (`handoff`): held, never restarted on its own. */
export const pausedHandbackNotice = (id: string): string =>
  `‹pa› ${id}'s expert handed back while ${id} is paused on the developer's request: it is held, not restarted. Tell ` +
  'the developer in one line; when they want it to go on, in any words, call release({hold: "stopped"}).'
/** 3.32.19: a paused task's expert finished it (`done`): the next task waits under the session hold. */
export const pausedDoneNotice = (id: string): string =>
  `‹pa› ${id} finished while paused on the developer's request: nothing new starts. Tell the developer in one line ` +
  `that ${id} is done and the work stays paused; when they want it to go on, in any words, call release({hold: "session"}).`
// 3.40.0 (bfm 2026-12-31: T28 closed with "T30 is too small, split it before it starts"; T30 started 5 s later and Claude
// read the report only when the developer asked): at `done` the loop stops (`held(report)`) and Claude reviews the closing
// report: every recommendation answered, the plan changed where it must be. Only its `release({hold: "report", note})` ends
// the stop; no time does (the developer's word). A turn that ends without it gets the report again, as a new session does.
export type Reading = {
  id: string; title: string; text: string
  /** The session and the time of the last asking, and how many there were. */
  sid: string; askedAt: number; asks: number
  /** Claude's last answer asked the developer something (coop waits for the answer). */
  asked: boolean
}
/** From a turn that ended without the release to the next asking, by askings so far; the last one repeats. */
export const REVIEW_AGAIN_MS: readonly number[] = [5_000, 120_000, 600_000, 1_800_000]
/** An asking that reached no turn is sent again after this long; so is one whose turn ended with a helper of Claude's at work. */
export const REVIEW_LOST_MS = 600_000
/** At this asking the developer gets a notification too. */
export const REVIEW_TOAST_ASK = 3
/** A report longer than this is cut; the summary file holds the rest. */
const REPORT_MAX = 12_000

export const newReading = (id: string, title: string, text: string, sid: string, now: number): Reading =>
  ({ id, title, text: text.length <= REPORT_MAX ? text : `${text.slice(0, REPORT_MAX)}\n(cut; the summary is phase-ends/current/tasks/${id}.md)`, sid, askedAt: now, asks: 1, asked: false })

export const reportNotice = (r: Reading, coop: boolean): string => [
  `‹pa› ${r.id} is done. Review its closing report now${r.title === '' ? '' : ` (${r.title})`}: the next task can't start until you finish this review.` +
    (r.asks > 1 ? ' (Sent again: your review is not finished until you call release as below.)' : ''),
  '1. Go through everything the report recommends, leaves open or asks for, one by one, and check it against the plan and phase-ends/current/INBOX.md.',
  coop
    ? '2. Nothing to change: finish the review and the batch goes on. Something to change: tell the developer what and why in plain words, with your recommendation, and wait for their answer; then make the change.'
    : '2. You decide; do not ask the developer. What the phase\'s goal needs goes into the plan now with plan_edit: add, move or supersede a task, or `append-change "T<n>: <what is added to it>"` for a task already ' +
      'planned (its expert reads that note with its entry). What goes beyond the goal goes into INBOX.md for a later phase; the goal itself never changes here. Several tasks to rewrite: a fresh pa-planner, as for a REPLAN.',
  '3. Finish with release({hold: "report", note}). The note\'s first line is what the developer sees, in plain words ("T30 split into three", "no change"). Then one line for each recommendation: ' +
    '`done: <what, where>`, `later: <what, where>` or `no: <what, why>`. Then answer with exactly `.`.',
  '',
  'The closing report:',
  r.text,
].join('\n')
/** The task whose closing report a message to Claude carries; '' for any other message. */
export const reportTaskOf = (text: string): string => /‹pa› (\S+) is done\. Review its closing report now/.exec(text)?.[1] ?? ''
/** The router state's mark for a message sent to Claude at `at`: its closing report, when it carries one. */
export const reportMark = (text: string, at: number): { reportSent?: { task: string; at: number } } => {
  const task = reportTaskOf(text)
  return task === '' ? {} : { reportSent: { task, at } }
}
/** Whether Claude is to be asked (again) for the review `r`. */
export function reviewDue(r: Reading, x: { sid: string; sent: { task: string; at: number } | null | undefined; lastTurnAt: number; running: boolean; helpers: boolean; coop: boolean }, now: number): boolean {
  if (r.sid !== x.sid) {
    return true
  }
  const ended = x.sent?.task === r.id && x.sent.at >= r.askedAt && x.lastTurnAt > x.sent.at
  if (!ended) {
    return !x.running && now - r.askedAt >= REVIEW_LOST_MS
  }
  if (x.coop && r.asked) {
    return false
  }
  const wait = REVIEW_AGAIN_MS[Math.min(r.asks, REVIEW_AGAIN_MS.length) - 1] ?? REVIEW_LOST_MS
  return now - x.lastTurnAt >= (x.helpers ? Math.max(wait, REVIEW_LOST_MS) : wait)
}
/** The developer's line for a finished review: the note's first line. */
export const reviewedLine = (id: string, note: string): string => `${id} reviewed: ${(note.trim().split(/\r?\n/)[0] ?? '').trim().slice(0, 240)}`
/** What the phase's reviews put off or turned down, a line each, for the plan's end. */
export const putOff = (reviews: Record<string, string> | undefined): string[] =>
  Object.entries(reviews ?? {}).flatMap(([id, note]) => note.split(/\r?\n/).map(x => x.replace(/^\s*[-*]\s*/, '').trim()).filter(x => /^(later|no):/i.test(x)).map(x => `${id} ${x}`))
/** 3.3 T7: Claude's line, with the session's first developer message, in a project that has not set up external
 * coders: '' when pa.json's `external` sets a `coder`, `remind: false` or `use: false` (or pa.json is unreadable).
 * 3.32.1 T5: once per project: the router sets `remind: false` when it goes. */
export function externalReminder(paJsonText: string | null): string {
  let doc: unknown = null
  try {
    doc = paJsonText === null ? null : JSON.parse(paJsonText)
  } catch {
    return ''
  }
  if (typeof doc !== 'object' || doc === null || Array.isArray(doc)) {
    return ''
  }
  const x = (doc as Record<string, unknown>)['external']
  const ext = typeof x === 'object' && x !== null && !Array.isArray(x) ? (x as Record<string, unknown>) : {}
  const coder = ext['coder']
  if ((coder !== undefined && coder !== null && coder !== '') || ext['remind'] === false || ext['use'] === false) {
    return ''
  }
  return 'PA3: external coders are available (OpenRouter or local models do the coding; experts and you stay on Claude), ' +
    'and this project has not set them up. Ask the developer once in this reply whether they want them. A yes: load the ' +
    'pa-external-agents skill. This reminder is shown once per project and not again; to have it back, run ' +
    'PY tools/pa_ext.py set --remind on.'
}
/** 3.3 T7: the external-coder setup's machine-level result (`<home>/` + this: `{at (s), ok, text}`), and the project's
 * note of the last one passed to Claude (`{at}`). */
export const EXT_STATUS = '.claude/pa3-ext/status.json'
export const EXT_SEEN = '.run/mod/ext-seen.json'
const EXT_FRESH_S = 24 * 3_600
/** A status or seen file's `at` (s); 0 when it does not parse. */
export function extAt(text: string | null): number {
  try {
    const o = (text === null ? null : JSON.parse(text)) as Record<string, unknown> | null
    return typeof o === 'object' && o !== null && typeof o['at'] === 'number' && Number.isFinite(o['at']) ? o['at'] : 0
  } catch {
    return 0
  }
}
/** 3.3 T7: Claude's line on the setup's result, once per project: null unless the status parses, is under 24 h old and
 * newer than the project's seen note. */
export function setupNotice(statusText: string | null, seenText: string | null, nowS: number): string | null {
  const at = extAt(statusText)
  if (at <= 0 || nowS - at >= EXT_FRESH_S || at <= extAt(seenText)) {
    return null
  }
  const o = JSON.parse(statusText ?? '') as Record<string, unknown>
  const text = typeof o['text'] === 'string' ? o['text'].trim().replace(/\.+$/, '') : ''
  return `PA3: the developer ran the external-coder setup: ${text}. If it failed, explain why and the fix from the ` +
    'pa-external-agents skill\'s troubleshooting table. If it saved, load that skill, lay out the config, run PY ' +
    'tools/pa_ext.py check, and ask how and when they want external coders used in this project.'
}
/** 3.29 T6: the one-time `.run/` cleanup's marker: offered once per project, at its first start on 3.29. */
export const RUN_REVIEW_MARKER = '.run/mod/run-review.json'
/** PA3's own `.run/` entries, never older work. */
const RUN_OWN = new Set(['mod', 'status.json', 'health.json', 'plans', 'PHASE_PLAN.draft.md', 'GENERATION_PLAN.draft.md'])
/** 3.29 T6: whether `.run/` holds work from before 3.29: an entry that is not PA3's own, or run.sh logs in `.run/logs/`. */
export const olderRunWork = (names: readonly string[], logsCount: number): boolean =>
  names.some(n => !RUN_OWN.has(n) && n !== 'logs') || logsCount > 0
/** 3.29.3: the mod's own picker for the one-time cleanup (the recommended answer first). */
export const RUN_REVIEW_QUESTION = 'PA3 3.29 added a cleanup step to every phase end: each phase keeps its temp work in ' +
  '.run/<phase>/, and the phase close clears it. This project\'s .run/ still holds work from before 3.29, which that ' +
  'step never covers. A one-time cleanup is highly recommended: Claude reviews it folder by folder and shows you what it ' +
  'would keep, rebuild or delete, with sizes. Nothing is deleted until you say yes. Clean it up?'
export const RUN_REVIEW_OPTIONS: readonly string[] = ['Clean it up (Recommended)', 'Not now']
/** 3.29.8: the cleanup's list (Claude writes it), the picker's ask (the mod writes it), the picker. */
export const CLEANUP_LIST = '.run/mod/cleanup.json'
export const CLEANUP_ASK = '.run/mod/cleanup-ask.json'
export const CLEANUP_OPTIONS: readonly string[] = ['Delete them', 'Not now']
export const cleanupQuestion = (summary: string, checked: string): string =>
  `Delete the items Claude listed above${summary === '' ? '' : ` (${summary})`}? ${checked}. Only those items are ` +
  'deleted, each by name; nothing outside .run/ is touched.'
/** 3.29.7: work waits for the developer's go after the update's after-restart work. 3.35: only after the work he chose
 * (the cleanup or the catch-up now): the mod holds the loop then (`session`), and Claude lets it go when that is done. */
const CONTINUE_ASK = ' Work waits while you do it: when it is done, call release({hold: "session"}) (and ' +
  'release({hold: "stopped"}) too when a task is held) and tell them work goes on.'
/** 3.37.2: the steps of both jobs, packaged: the notices and the `cleanup` tool name it, no agent file holds them. */
export const CLEANUP_STEPS = 'templates/RUN_CLEANUP.md'
/** 3.29.3: the developer's answer, to Claude. */
export const runReviewNotice = (go: boolean): string => go
  ? '‹pa› The developer chose the one-time `.run/` cleanup in the mod\'s picker. Do it now, by the steps in ' +
    `${CLEANUP_STEPS} ("The cleanup"; read it first): ` + 'review, then show them what you would keep, rebuild or delete; write exactly the items to delete to ' +
    '.run/mod/cleanup.json and call cleanup({summary}): the mod asks them with its picker and deletes on their yes ' +
    '(never delete anything yourself). When the cleanup is done (or they stop it), the update\'s after-restart work ' +
    'is done.' + CONTINUE_ASK
  : '‹pa› The developer put off the one-time `.run/` cleanup; do nothing about it unless they ask, it is not asked again. ' +
    'Tell them in one line; work goes on by itself.'
/** 3.33: the catch-up's version in the cleanup marker (`v`): a marker without it (3.29's) is offered the catch-up once. */
export const CATCH_UP_V = '3.33'
/** 3.33: PA3 lines a project edited, which the update's card refresh could not swap (pa/install/project.py writes it). */
export const CARD_MERGE_FILE = '.run/mod/card-merge.json'
/** 3.33: the lines to merge from card-merge.json; none when they were handed to Claude already (`handed`) or unreadable. */
export function cardMergeOf(text: string | null): { card: string[]; claudeMd: string[] } {
  const none = { card: [], claudeMd: [] }
  let o: unknown
  try {
    o = JSON.parse(text ?? '')
  } catch {
    return none
  }
  if (typeof o !== 'object' || o === null || 'handed' in o) {
    return none
  }
  const rec = o as Record<string, unknown>
  const lines = (k: string): string[] => (Array.isArray(rec[k]) ? (rec[k] as unknown[]).filter((x): x is string => typeof x === 'string' && x.trim() !== '') : [])
  return { card: lines('card'), claudeMd: lines('claude_md') }
}
/** 3.33: the card lines already handed to Claude: never handed again (a project may keep its own wording, and every
 * update's refresh lists the line once more). */
export const CARD_MERGE_SEEN = '.run/mod/card-merge-seen.json'
/** 3.33: the handed lines (whitespace collapsed) from card-merge-seen.json; none when unreadable. */
export function mergeSeenOf(text: string | null): string[] {
  try {
    const o = JSON.parse(text ?? '') as { lines?: unknown }
    return Array.isArray(o.lines) ? o.lines.filter((x): x is string => typeof x === 'string') : []
  } catch {
    return []
  }
}
const collapse = (l: string): string => l.replace(/\s+/g, ' ').trim()
/** 3.33: `merge` without the lines handed before (`seen`). */
export function unseenMerge(merge: { card: string[]; claudeMd: string[] }, seen: readonly string[]): { card: string[]; claudeMd: string[] } {
  const s = new Set(seen.map(collapse))
  return { card: merge.card.filter(l => !s.has(collapse(l))), claudeMd: merge.claudeMd.filter(l => !s.has(collapse(l))) }
}
/** 3.33: card-merge-seen.json with `merge`'s lines added. */
export const mergeSeenText = (seen: readonly string[], merge: { card: string[]; claudeMd: string[] }): string =>
  `${JSON.stringify({ lines: [...new Set([...seen.map(collapse), ...[...merge.card, ...merge.claudeMd].map(collapse)])] })}\n`
/** 3.33: the open phase's id from PHASE_PLAN.md's first line (`# Phase 3.45 ...`), '' when none. */
export const openPhaseOf = (planText: string | null): string =>
  /^#\s*Phase\s+([A-Za-z0-9._-]+)/.exec((planText ?? '').split(/\r?\n/, 1)[0] ?? '')?.[1] ?? ''
/**
 * 3.33: the open phase's finished tasks' folders: `.run/<phase>/` entries named `t<N>` (any suffix: `t14`, `t14_prevc2`)
 * whose plan line reads `- T<N> | done |`, the running task's never (run_cleanup.py's own check, mirrored).
 */
export function finishedTaskDirs(names: readonly string[], planText: string | null, running: string): string[] {
  const done = new Set<string>()
  for (const m of (planText ?? '').matchAll(/^- T(\d+) \| done \|/gm)) {
    done.add(m[1] ?? '')
  }
  const run = /^T(\d+)/i.exec(running)?.[1] ?? ''
  return names.filter(n => {
    const k = /^t(\d+)/i.exec(n)?.[1]
    return k !== undefined && k !== run && done.has(k)
  })
}
/** 3.33: the one-time catch-up's picker: offered once per project (again at the next start after "Not now"). */
export const CATCH_UP_QUESTION = "PA3 3.33 keeps .run/ a temp folder all phase long: coders and experts now clear their own " +
  "copies, a tool never relies on a phase's scratch, and nothing tracked points into .run/. This project's .run/ still " +
  "holds finished tasks' or earlier phases' work that this never covered. A one-time catch-up is highly recommended: " +
  'Claude moves what later work or docs still need out of .run/, makes each tool that relied on it rebuild its data or ' +
  'say so, and shows you what it would delete, with sizes. Nothing is deleted until you say yes. Catch up now?'
export const CATCH_UP_OPTIONS: readonly string[] = ['Catch up now (Recommended)', 'Not now']
/** 3.33: Claude's part of the card refresh: the PA3 lines the project had edited, to merge with judgment. */
export function mergeText(m: { card: string[]; claudeMd: string[] }): string {
  const part = (file: string, lines: string[]): string => lines.length === 0 ? ''
    : `\n${file}:\n${lines.map(l => `  ${l.trim()}`).join('\n')}`
  if (m.card.length + m.claudeMd.length === 0) {
    return ''
  }
  return ' The update refreshed PA3\'s lines in the card, but these current PA3 lines are missing because the project ' +
    'had edited their older wording. Merge each into its file where its section is, replacing the older wording it ' +
    'updates and keeping the project\'s own lines; commit it with commit_task.sh:' +
    part('HOW_WE_WORK.md', m.card) + part('CLAUDE.md', m.claudeMd) + '\n'
}
/** 3.33: after the catch-up's picker; `merge` rides along either way. */
export const catchUpNotice = (go: boolean, merge: { card: string[]; claudeMd: string[] }): string => go
  ? '‹pa› The developer chose the one-time 3.33 catch-up in the mod\'s picker. Do it now, by the steps in ' +
    `${CLEANUP_STEPS} ("The catch-up"; read it first): ` + 'start from `PY tools/run_cleanup.py --cites`; move what later work or docs still ' +
    'need out of .run/ (a coder for any code change); make each tool that read a phase\'s scratch rebuild its missing ' +
    'data or stop with a message naming the rebuild command, nothing more; fix the links; then write exactly the items ' +
    'to delete to .run/mod/cleanup.json and call cleanup({summary}): the mod asks the developer with its picker and ' +
    'deletes on their yes (never delete anything yourself).' + mergeText(merge) + ' When it is done (or they stop it), ' +
    'the update\'s after-restart work is done; a held task\'s resume note (release stopped, note) names what moved.' +
    CONTINUE_ASK
  : '‹pa› The developer put off the one-time 3.33 catch-up; it is offered again at the next session start.' +
    mergeText(merge) + ' Tell them in one line; work goes on by itself.' // 3.35: no hold, no "Ready to continue work?"
/** 3.33: after an update whose card refresh left lines to merge, with no catch-up due. 3.35: work goes on meanwhile. */
export const mergeNotice = (merge: { card: string[]; claudeMd: string[] }): string =>
  `‹pa› The update's after-restart work:${mergeText(merge)} Work goes on by itself meanwhile.`
/** 3.30: the one-time cookbook banking of the lessons the 3.2 close stopped promoting: offered once per project with
 * the mod's picker when its task summaries mark lessons for the cookbook (`tools/task_log.py gotchas`). */
export const BANK_MARKER = '.run/mod/bank-backlog.json'
/** 3.30: a task summary's lessons marked for the cookbook, counted as tools/task_log.py's _TAG_RE finds them. */
export const generalizableCount = (text: string): number =>
  text.split(/\r?\n/).filter(l => /^\s*(?:-\s*)?(?:[A-Za-z][A-Za-z ]*:\s*)?generalizable:\s*\S/.test(l)).length
export const BANK_OPTIONS: readonly string[] = ['Add the banking task (Recommended)', 'Not now']
export const bankQuestion = (all: number, current: number): string =>
  'PA3 3.30 brings back cookbook banking: each expert now banks what a coder learned before it starts the next one ' +
  `(the step was lost in PA3 3.2). This project's task summaries mark ${String(all)} lesson${all === 1 ? '' : 's'} ` +
  `for the cookbook (${String(current)} in the current phase), and some were never banked. A one-time task can bank ` +
  "the missing ones by this project's own cookbook guidelines. Add it to the plan?"
/** 3.30: the one-time banking task as bare plan_edit.py args, placed after `after` (the running or last done task). */
export const bankTask = (after: string): string =>
  'add-task --title "Bank the waiting cookbook lessons (one time, PA3 3.30)" --done-when "every lesson a task summary ' +
  'marks generalizable is banked in the cookbook or ruled out, by the project cookbook guidelines: PY tools/task_log.py ' +
  'gotchas --kind generalizable --all lists them, each is checked against the cookbook (its index cites a source phase ' +
  'and task), the ones never banked are banked, and a tool bug or a one-off is ruled out in one line of the summary" ' +
  '--coder none' +
  (after === '' ? '' : ` --after ${after}`)
export const bankNotice = (go: boolean, after = ''): string => go
  ? '‹pa› The developer chose the one-time cookbook banking in the mod\'s picker. Add the task now with plan_edit, ' +
    `command \`${bankTask(after)}\`, why "PA3 3.30: bank the lessons the 3.2 close stopped promoting"; it runs at the ` +
    'next task boundary. Tell the developer in one line.'
  : '‹pa› The developer put off the one-time cookbook banking; do nothing about it unless they ask, it is not asked again.'
/** loop.json `release`: the check's release, asked once per version (`asked` the picker's request id); `step` asked →
 * install (the developer's yes) → running (pa3_update.py started) → done, or later (not now, or no answer). */
export type Release = { version: string; kind: string; asked: string; step: 'asked' | 'install' | 'running' | 'later' | 'done' }
export const RELEASE_OPTIONS: readonly string[] = ['Install now (agents at work pause at a safe point)', 'Not now (I\'m away or busy)']

/** loop.json's release record, null none. */
export function releaseOf(s: LoopState): Release | null {
  const v = (s as LoopState & { release?: unknown }).release
  const o = typeof v === 'object' && v !== null ? (v as Record<string, unknown>) : null
  const step = str(o?.['step'])
  return o === null || str(o['version']) === '' || !['asked', 'install', 'running', 'later', 'done'].includes(step)
    ? null
    : { version: str(o['version']), kind: str(o['kind']) || 'hotfix', asked: str(o['asked']), step: step as Release['step'] }
}

/** The release picker's question: the release, its title, what "Not now" does. */
export function releaseQuestion(version: string, kind: string, title: string): string {
  return `Project Architect ${version}, a ${kind}${title === '' ? '' : ` (${title})`}, is out. Install it? Tasks keep ` +
    'running while you decide.\nNot now: I ask again in 8 hours. When you\'re back at this machine, just tell Claude ' +
    'you\'re back and want the update — it installs at the next safe point. Or restart (/exit, then claude --continue) ' +
    'and it installs on the way in.'
}

/** The check's line to Claude, once, with the picker. */
export function releaseNotice(version: string, kind: string): string {
  return `‹pa› PA3 ${version}, a ${kind}, is out; the developer is asked with a picker whether to install it now (at ` +
    'the next safe point). Tasks keep running; no answer means not now. Tell the developer this once, in one line. Whenever ' +
    'they say, in any words, that they want the update now, call release({hold: "update"}).'
}
/** 3.35.1: how often an open project compares the machine's install with its own record. 3.35.2: the installing
 * lines (3.28.5 T18's, 3.35.1's machine-ahead and project-catch-up lines) are gone: an update says nothing in chat
 * until it loaded (loadedNotice). */
export const AHEAD_CHECK_MS = 60_000

// 3.24 T6: the update run's marker and log (tools/pa3_update.py writes both; pa/health.py writes the running marker of a
// run the session-start hook starts). The mod starts no task while the marker says running and reports a finished run once.
export const UPDATE_MARKER = '.run/mod/update.json'
export const UPDATE_LOG = '.run/mod/update.log'
export const UPGRADE_MD = '.claude/pa3-upgrade/UPGRADE.md'
/** A running marker this old is stale (pa/health.py RUN_STALE_S, pa3_update.py's lock: 20 min). */
export const RUN_STALE_MS = 20 * 60_000
/** A finished run first seen this long after it ended is not reported (a marker older than this loop.json's record). */
export const RUN_REPORT_MS = 24 * 3_600_000
/** Conflict rounds (UPGRADE.md's expert, then the rerun) before the conflicts go to Claude instead. */
export const UPGRADE_ROUNDS = 2
export type RunRecord = { phase: string; git: string }
export type UpdateMarker = { state: 'running' | 'done'; mode: string; rc: number; atMs: number; from: RunRecord; to: RunRecord }

const recordOf = (v: unknown): RunRecord => {
  const o = typeof v === 'object' && v !== null ? (v as Record<string, unknown>) : {}
  return { phase: str(o['phase']), git: str(o['git']) }
}

/** The run marker (`at` in seconds, as Python writes it), null when absent or malformed. */
export function markerOf(text: string | null): UpdateMarker | null {
  let o: Record<string, unknown>
  try {
    const v: unknown = JSON.parse(text ?? '')
    o = typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : {}
  } catch {
    return null
  }
  const state = o['state'] === 'running' || o['state'] === 'done' ? o['state'] : null
  if (state === null || num(o['at']) === 0) {
    return null
  }
  return { state, mode: str(o['mode']) || 'update', rc: num(o['rc']), atMs: Math.round(num(o['at']) * 1000), from: recordOf(o['from']), to: recordOf(o['to']) }
}

export const runRunning = (m: UpdateMarker | null, now: number): boolean =>
  m !== null && m.state === 'running' && now - m.atMs < RUN_STALE_MS
/** A finished run not yet reported: newer than loop.json `updateSeenAt` and recent. */
export const runToReport = (m: UpdateMarker | null, seenAt: number, now: number): boolean =>
  m !== null && m.state === 'done' && m.atMs > seenAt && now - m.atMs < RUN_REPORT_MS

/** What a run's whole output says: conflicts staged (managed.py `! <rel> kept yours; upstream staged`) and the
 * installer's `restart: needed` (both indented note lines). */
export function updateOutcome(log: string): { conflicts: boolean; restart: boolean } {
  return { conflicts: /^\s*! \S.* kept yours; upstream staged\s*$/m.test(log), restart: /^\s*restart: needed\b/m.test(log) }
}

/** 3.32.11 T11 (session_start.py `release_kind`): an update whose first two numbers change crosses a feature release
 * and is a feature update titled by the feature releases crossed; else a hotfix with its own title. An unknown
 * installed version keeps the old rule (three numbers: a hotfix). */
export function releaseKindText(from: string, to: string): string {
  const two = (v: string): string | null => /^\d+\.\d+/.exec(v)?.[0] ?? null
  const f = two(from), t = two(to)
  if (f !== null && t !== null && f !== t) return "feature update (<the titles of the feature releases' CHANGES.md headings>)"
  if (f !== null && t !== null) return 'hotfix (<the title of its CHANGES.md heading>)'
  return `${to.split('.').length >= 3 ? 'hotfix' : 'feature update'} (<the title of its CHANGES.md heading>)`
}

const recordText = (r: RunRecord): string => (r.phase || '?') + (r.git === '' ? '' : ` (${r.git.slice(0, 8)})`)

/** The finished run's notice to Claude: from X to Y and where the changes are, else the failure; a restart; conflicts. */
export function updateDoneNotice(m: UpdateMarker, o: { conflicts: boolean; restart: boolean; loaded?: boolean }, pa3: string, tail: string): string {
  const what = m.mode === 'repair' ? 'reinstall' : 'update'
  if (m.rc !== 0) {
    return `‹pa› the PA3 ${what} failed (exit ${String(m.rc)}); its whole output is in ${UPDATE_LOG}. Its end:\n${tail}\nTell the developer in plain words what failed.`
  }
  const head = m.mode === 'repair'
    ? `‹pa› the PA3 reinstall finished: the installed release is restored (the project at ${recordText(m.to)}). Tell the developer in plain words.`
    : m.from.phase === m.to.phase && m.from.git === m.to.git
      ? `‹pa› the PA3 update finished; the project stays at ${recordText(m.to)}. Tell the developer once.`
      : `‹pa› PA3 updated from ${recordText(m.from)} to ${recordText(m.to)}. Read ${pa3}/CHANGES.md for the entries after ${m.from.phase || 'the old version'} up to ${m.to.phase || 'the new one'} and tell the developer in plain words what changed.` +
        // 3.28.1 T14: the mod loads at a session start or /reload-plugins (3.35: agents, skills and settings reload by
        // themselves, tested on 2.1.335; the mod reloads itself after an install, and this restart line is its fallback)
        // 3.28.2 T16: the restart on its own bold line after a blank line, so it stands out
        // 3.28.2 T17: a restart already loaded the new mod before the run ended: the loaded line, no restart
        (o.loaded === true
          ? ` This session already runs ${m.to.phase} (a restart loaded it before the run ended): no restart for it. Tell them in this one line:\n\n${updatedLine(m.to.phase, updateKind(m.from.phase, m.to.phase))}\n\nThen carry on as usual: work goes on by itself.`
          : ` Then tell them once, in this shape: the line "Project Architect ${m.to.phase}, a ${releaseKindText(m.from.phase, m.to.phase)}, is installed.", a blank line, then on its own line:\n\n${RESTART_LINE}\n\nStart no work until then: if they ask for work, say that bold line again.`)
  // 3.35.1: no restart for `restart: needed` (a pin or the mod switch changed): Claude Code reloads settings files by
  // itself (2.1.335 docs), and the mod's reload re-reads pa.json (TerrainDiffusion 2026-12-03: told, and not needed)
  return head +
    (o.conflicts ? ` Some files the developer edited also changed in PA3 (${UPGRADE_MD}): an expert resolves them at the next boundary, then the project step runs once more.` : '')
}

/** Said once when the mod's own files changed under a running session (3.24 T2 row P11i: no hot reload). 3.35: only when
 * the mod's own reload is not tried (a setting that needs a restart, files to merge); else the mod reloads itself. */
export const RELOAD_NOTICE = `‹pa› the PA3 mod's own files changed in this update: the new mod loads at the next start of Claude Code (${RESTART}). No task starts until then; tell the developer once, with the update.`
/** 3.35: how long the mod waits for its own `/reload-plugins` (queued until the session is idle) before the restart line:
 * a reload replaces this module, so a wait still running here at the end means it never happened. */
export const RELOAD_WAIT_MS = 10 * 60_000

/** 3.29.1 T8: why the session start's update gate holds work back (autopilot's `gateWhy`). */
export const GATE_CHECK = 'the update check has not answered'
export const GATE_RUN = 'an update is running'
export const GATE_STALE = 'the new mod is not loaded yet'
export const GATE_LOADING = 'the new mod is loading' // 3.35: its own /reload-plugins is queued
export const GATE_FAILED = 'the PA3 update failed: a manual update is required' // 3.32.5
export const GATE_PARK = 'a PA3 update waits for a safe point' // 3.36.7: the agents at work park, then it installs

/** 3.32.1 T5 (#6): the one reply to a work hold's release the update gate holds back; it stays queued and goes through by itself. */
export function gateWaitReply(hold: string, why: string): string {
  const what = why === GATE_LOADING
    ? 'the new PA3 is loading (the mod reloads itself, no restart): it goes through once it has loaded'
    : why === GATE_STALE
    ? `the new PA3 is not loaded yet: ask the developer to restart Claude Code (${RESTART})`
    : why === GATE_FAILED ? 'the last PA3 update failed and a manual update is required (its notice gave the command): ' +
        'it goes through once PA3 is updated, or if the developer says to go on without updating: then call ' +
        'release({hold: "skip-update"})'
    : why === GATE_RUN ? 'a PA3 update is running: it goes through when the update ends'
    : why === GATE_PARK ? 'a PA3 update waits for the agents at work to reach a safe point, then installs: it goes through once it is in'
      : `this session start's update check has not answered yet: it answers by itself within ${String(START_CHECK_WAIT_MS / 60_000)} minutes of the start`
  return `waiting: ${hold} (${what}; the release stays queued and goes through by itself, no need to send it again)`
}

/** The conflicts' notice when the rounds are spent. */
export const upgradeLeftNotice = (rounds: number): string =>
  `‹pa› PA3 update conflicts remain in ${UPGRADE_MD} after ${String(rounds)} rounds; tell the developer: each line wants \`| resolve: keep|upstream|merged: <path>\`, then \`update pa3\` applies them.`

/** The `mod/` entries of a root MANIFEST.json (`files: {rel: sha256}`) as one comparable key; '' when unreadable. */
export function modFilesKey(text: string | null): string {
  try {
    const v: unknown = JSON.parse(text ?? '')
    const files = typeof v === 'object' && v !== null ? (v as Record<string, unknown>)['files'] : undefined
    if (typeof files !== 'object' || files === null) {
      return ''
    }
    return JSON.stringify(Object.entries(files as Record<string, unknown>).filter(([k]) => k.startsWith('mod/')).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)))
  } catch {
    return ''
  }
}

/** loop.json's conflict task (3.24 T6): its expert, spawn time and round; null none. */
export type UpgradeTask = { agentId: string; at: number; round: number }
export function upgradeOf(s: LoopState): UpgradeTask | null {
  const v = (s as LoopState & { upgrade?: unknown }).upgrade
  const o = typeof v === 'object' && v !== null ? (v as Record<string, unknown>) : null
  return o === null ? null : { agentId: str(o['agentId']), at: num(o['at']), round: num(o['round']) }
}
export const updateSeenOf = (s: LoopState): number => num((s as LoopState & { updateSeenAt?: unknown }).updateSeenAt)

export type TaskSummary = { title: string; summary: string }

/** loop.json's kept SUMMARY lines (3.23 T13b), by task id in capture order; malformed entries dropped. */
export function summariesOf(s: LoopState): Record<string, TaskSummary> {
  const v = (s as LoopState & { summaries?: unknown }).summaries
  const o = typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : {}
  const out: Record<string, TaskSummary> = {}
  for (const [id, x] of Object.entries(o)) {
    const r = typeof x === 'object' && x !== null ? (x as Record<string, unknown>) : {}
    if (str(r['summary']).trim() !== '') {
      out[id] = { title: str(r['title']), summary: str(r['summary']).trim() }
    }
  }
  return out
}

/** `s` with task `t`'s contract SUMMARY kept (a later capture of the same task replaces it); `s` when it has none. */
export function keepSummary(s: LoopState, t: LoopTask, contract: string | null): LoopState {
  const summary = (parseExpertContract(contract ?? '')?.summary ?? '').trim()
  return summary === '' ? s : { ...s, summaries: { ...summariesOf(s), [t.id]: { title: t.title, summary } } }
}

/** 3.30: an expert's `EXT-HEALTH:` proposals in its report (what later external coders need, from a finished one's
 * HEALTH lines), each without the prefix; [] when none. */
export function extHealthOf(contract: string): string[] {
  return contract.split(/\r?\n/).map(l => l.trim()).filter(l => /^EXT-HEALTH:/i.test(l))
    .map(l => l.replace(/^EXT-HEALTH:\s*/i, '')).filter(l => l !== '')
}

/** 3.30: the notice that takes an expert's EXT-HEALTH proposals to Claude, for the developer's word. */
export const extHealthNotice = (task: string, proposals: readonly string[]): string =>
  [`‹pa› ${task}'s expert proposes changes for later external coders. Tell the developer each in plain words with its ` +
    'evidence and apply only the ones they approve (the pa-external-agents skill, "Learning from each run"):',
  ...proposals.map(p => `- ${p}`)].join('\n')

// The phase close (3.23 T6b): the close question, the chain's steps in order (chainStep names the next), the recap.
// T13b: the notice carries each finished task's summary; Claude's card says how to report it. 3.25 T2: the yes carries
// Claude's report as release's note (the mod writes it to RECAP.md); `gen`, the generation a generation-end close ends.
// 3.30: `ext`, the external coder runs since the last external review (`pa_ext.py runs --count`): after the close, the
// auditor reviews them.
export const extReviewLine = (phase: string, ext: number): string =>
  ` ${String(ext)} external coder run${ext === 1 ? '' : 's'} finished since the last external review: once` +
  ' the close is released, start the auditor in the background with `EXTERNAL REVIEW · PHASE ' + phase + '` and bring' +
  ' its proposals to the developer (the pa-external-agents skill, "Learning from each run").'
export const closeNotice = (phase: string, sums: Record<string, TaskSummary> = {}, gen = '', ext = 0, off: readonly string[] = []): string => {
  const lines = Object.entries(sums).map(([id, x]) => `${id} ${x.title}: ${x.summary.replace(/\s*\r?\n\s*/g, ' ')}`)
  return `‹pa› Plan end: phase ${phase} has no task left.` +
    (lines.length === 0 ? ' No task left a summary.' : ` Each task's summary:\n${lines.join('\n')}\n`) +
    (off.length === 0 ? '' : ` Your reviews of the closing reports put these off or turned them down; list them for the developer in plain words, so they can object before the phase closes:\n${off.join('\n')}\n`) +
    ' Report the phase to the developer, then ask "Phase ' + phase + ': every task is done. Is the milestone met: does' +
    ' what the phase built run?" with the answers "Yes, close the phase (recommended)" and "Not yet: <what is missing>",' +
    ' and wait. What is missing goes through plan_edit; on yes, call release({hold: "close", note: "<your report>"}).' +
    (gen === '' ? '' : ` This close also ends Generation ${gen}, so the report covers the whole generation.`) +
    (ext > 0 ? extReviewLine(phase, ext) : '')
}
// 3.23 T13d.c4: the archived line, one feed record (3.25 T2: the mod's own; no recap turn).
// The generation end parks the loop in `held(generation)` (T13b.c3); its sentence says the next one is the developer's.
export const closedLine = (phase: string, genEnd = false): string =>
  `Phase ${phase} closed. Push when ready.` + (genEnd ? ' The generation is complete; the next one is yours to start.' : '')
export const CHAIN_STEPS: readonly string[] = ['recalc', 'assemble', 'commit', 'archive', 'run', 'archived', 'clear', 'recap'] // 3.25 T2: no lint

/** The plan's first line `# Phase <N> — <name> (implements … <G>)`: the phase id, its generation phase ('' unknown) and
 * its short name (3.34 C5: the name before its first `:`; '' none). */
export function planPhase(text: string): { phase: string; gen: string; name: string } {
  const head = (text.split(/\r?\n/)[0] ?? '').trim()
  const m = /^#\s*Phase\s+(\S+)\s*[-—]+\s*(.*?)\s*(?:\(implements(.*)\))?$/.exec(head)
  const g = m?.[3] === undefined ? null : /([0-9]+(?:\.[0-9]+)*)/.exec(m[3])
  return { phase: m?.[1] ?? '', gen: g?.[1] ?? '', name: shortName(m?.[2] ?? '') }
}

/** A title's short name (3.34 C5): the text before its first `:`, trimmed. */
export const shortName = (title: string): string => (title.split(':')[0] ?? '').trim()

type PlanRow = { id: string; status: string; deps: string[] }

/** The phase plan's task rows as the status line reads them (pa/statusline.py scan_phase_plan): `- T<digits/dots> | <status> | …`
 * (plan_edit TASK_RE); a row whose second field is a `key: value` names no status and is `queued`. */
function planRows(text: string): PlanRow[] {
  const out: PlanRow[] = []
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim()
    if (!line.startsWith('- T') || !line.includes('|')) {
      continue
    }
    const fields = line.split('|').map(f => f.trim())
    const id = (fields[0] ?? '').slice(2).trim()
    if (!/^T[0-9]+(\.[0-9]+)*$/.test(id)) { // plan_edit TASK_RE: `T<digits/dots> |`, never a Context bullet (3.24 T13f)
      continue
    }
    const second = (fields[1] ?? '').toLowerCase()
    const deps = (fields.find(f => f.startsWith('deps:')) ?? '').slice(5).split(',').map(d => d.trim())
    out.push({ id, status: second === '' || /^[a-z][\w-]*\s*:/.test(second) ? 'queued' : second,
      deps: deps.filter(d => !['', '-', '—', 'none'].includes(d)) })
  }
  return out
}

/** The phase plan's task rows, counted as the status line counts them: `superseded` is not in the total, `done` is done
 * (3.23 T13d.c2). */
export function planCounts(text: string): { rows: number; done: number; total: number } {
  const rows = planRows(text)
  return { rows: rows.length, done: rows.filter(r => r.status === 'done').length, total: rows.filter(r => r.status !== 'superseded').length }
}

/**
 * 3.39.3: the tasks that can still run, in the order they will (tools/plan_edit.py `run_order`, whose rule this is: top to
 * bottom, `next` before `queued`, each once its deps are done), as if every one before it, and `running`, ends done. Read
 * from the plan each time: it was kept from the running task's start, by another rule than the pick's.
 */
export function runOrder(plan: string, running = ''): string[] {
  const rows = planRows(plan)
  const status = new Map(rows.map(r => [r.id, r.id === running ? 'done' : r.status]))
  const met = (dep: string): boolean => {
    if (status.get(dep) !== 'superseded') {
      return status.get(dep) === 'done'
    }
    const live = rows.filter(r => r.id.startsWith(`${dep.split('.')[0] ?? ''}.`) && status.get(r.id) !== 'superseded')
    return live.length > 0 && live.every(r => status.get(r.id) === 'done')
  }
  const out: string[] = []
  for (;;) {
    const row = ['next', 'queued'].flatMap(st => rows.filter(r => status.get(r.id) === st)).find(r => r.deps.every(met))
    if (row === undefined) {
      return out
    }
    status.set(row.id, 'done')
    out.push(row.id)
  }
}

/** The project's name for the session title: pa.json's `"project"`, else the root folder's name. */
export function projectName(paJson: string | null, root: string): string {
  try {
    const p = paJson === null ? null : (JSON.parse(paJson) as Record<string, unknown>)['project']
    if (typeof p === 'string' && p.trim() !== '') {
      return p.trim()
    }
  } catch {
    // not JSON: the folder's name
  }
  return root.split(String.fromCharCode(92)).join('/').split('/').filter(x => x !== '').pop() ?? '' // the loader's parser trips on a backslash regex
}

/** The session title (3.23 T13d.c2), the status line header's form: `<project> · <id> <short name> · <done>/<total>`
 * (3.34: the phase's short name, planPhase; none: `Phase <id>`); no count when every row is superseded. With no open
 * phase or no task rows (3.23 T13d.c6a): `<project> · <next> <short name>`, the next phase GENERATION_PLAN.md names
 * (nextPhaseIn); `<project>` alone when it names none. */
export function sessionTitle(project: string, planText: string, genText = ''): string {
  const pp = planPhase(planText)
  const c = planCounts(planText)
  const named = (id: string, name: string): string => (name === '' ? `Phase ${id}` : `${id} ${name}`)
  if (pp.phase === '' || c.rows === 0) {
    const next = nextPhaseIn(genText)
    return next.phase === '' ? project : `${project} · ${named(next.phase, next.name)}`
  }
  return [project, named(pp.phase, pp.name), ...(c.total > 0 ? [`${String(c.done)}/${String(c.total)}`] : [])].filter(x => x !== '').join(' · ')
}

/** The next phase of GENERATION_PLAN.md's `## Phases` (3.23 T13d.c6a): the first row not `status: closed`; every row
 * closed (a generation end), the next generation's first phase `<generation + 1>.1`; '' with no phase rows. */
export const nextPhaseOf = (genText: string): string => nextPhaseIn(genText).phase

/** nextPhaseOf with its row's short name (3.34: `- <n> <name> | …`, cut before `:`); '' for a generation end's `<g + 1>.1`. */
export function nextPhaseIn(genText: string): { phase: string; name: string } {
  let inPhases = false
  let top = 0
  for (const raw of genText.split(/\r?\n/)) {
    if (/^##\s/.test(raw)) {
      inPhases = /^##\s+Phases\s*$/.test(raw.trim())
      continue
    }
    const m = inPhases ? /^\s*-\s+([0-9]+)((?:\.[0-9]+)*)\s([^|]*)/.exec(raw) : null
    if (m === null) {
      continue
    }
    if (!/status:\s*closed(\s|$)/.test(raw)) {
      return { phase: `${m[1] ?? ''}${m[2] ?? ''}`, name: shortName(m[3] ?? '') }
    }
    top = Math.max(top, Number(m[1]))
  }
  return { phase: top === 0 ? '' : `${String(top + 1)}.1`, name: '' }
}

/** loop.json's `phaseSids` (3.24 T10b: every session that owned the open phase) with `sid` appended once; tolerant. */
export function withPhaseSid(v: unknown, sid: string): string[] {
  const a = Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string' && x !== '') : []
  return sid === '' || a.includes(sid) ? a : [...a, sid]
}

/** The sessions the close's ledger recalc reads (3.24 T10b): loop.json's `phaseSids`, every session that owned the
 * phase (a `/clear`, a restart); else 3.23 T13d.c6a's one: `ownerSid`, else status.json's Gen 3 `router_session`, else
 * the router's own session; [] none. */
export function recalcSessions(phaseSids: unknown, ownerSid: string, routerSession: string, sid: string): string[] {
  const all = withPhaseSid(phaseSids, '')
  const one = [ownerSid, routerSession, sid].find(x => x !== '') ?? ''
  return all.length > 0 ? all : one === '' ? [] : [one]
}

/** Every other phase of `gen`'s generation is `status: closed` in GENERATION_PLAN.md (phaseend_index._other_open_phases). */
export function genEndOf(genText: string, gen: string): boolean {
  if (gen === '') {
    return false
  }
  const major = gen.split('.')[0]
  return genText.split(/\r?\n/).every(line => {
    const m = /^\s*-\s+([0-9]+(?:\.[0-9]+)*)\s/.exec(line)
    if (m === null || m[1] === gen || m[1]?.split('.')[0] !== major) {
      return true
    }
    return /status:\s*closed(\s|$)/.test(line)
  })
}

/** archive's output: its `stage:` paths and `RUN:` commands, in order. */
export function archiveLines(out: string): { stage: string[]; runs: string[] } {
  const lines = out.split(/\r?\n/).map(l => l.trim())
  return {
    stage: lines.filter(l => l.startsWith('stage:')).map(l => l.slice('stage:'.length).trim()).filter(l => l !== ''),
    runs: lines.filter(l => l.startsWith('RUN:')).map(l => l.slice('RUN:'.length).trim()).filter(l => l !== ''),
  }
}

/** The loop's own agents (never forwarded, never filed as children): the task's expert, the generation start's and the
 * background job's (3.32 B6). */
export function loopAgentIds(s: LoopState): string[] {
  const g = genStartOf(s)
  return [s.task?.agentId ?? '', g === null || g.step === 'done' ? '' : g.agentId, bgJobOf(s)?.agentId ?? ''].filter(x => x !== '')
}

// 3.32 B9: the PA3 intake, the mod's one-time background job: one memory-curator, one run, while the developer works, for
// a first run and once for every project with a past (pa.json `intake`: `pending` from the install, then `done`, or
// `incomplete` at INTAKE_TRIES). What it still owes is read from the files, so a try cut off at any point leaves the next
// one only what is missing. Plans wait for it (intakeDue); talk never does.
export type IntakeStep = 'memories' | 'living docs' | 'state page'
export type BgJob = { steps: IntakeStep[]; agentId: string; sid: string; spawnedAt: number; lastCompleteAt: number }
export const STATE_PAGE = 'docs/PRE_PA3_STATE.md'
export const INTAKE_TRIES = 3
const INTAKE_STEPS: readonly IntakeStep[] = ['memories', 'living docs', 'state page']

/** 3.32 B9: why plans wait while the intake is due (intakeDue): Claude's seed line, and the refusal's reason ("Not
 * presented:", "not installed:"). */
export const INTAKE_WAITS = 'The PA3 intake is reading this project once, in the background. The planner builds on what it ' +
  'writes, so no plan is drafted, presented or installed until it is done. Talk goes on as usual; the developer sees its ' +
  "card. Don't mention it unless they ask for a plan."

/** The cap's one notice to Claude. */
export const intakeCapNotice = (owed: readonly string[]): string =>
  `‹pa› The PA3 intake stopped after ${String(INTAKE_TRIES)} tries; planning goes ahead without: ${owed.join(', ')}. Tell the developer that in one line.`

/** The plan gate, from pa.json alone: `intake` pending, or a first run owed (an install with no git never wrote the
 * marker) unless the intake gave up. */
export function intakeDue(paText: string | null): boolean {
  let o: Record<string, unknown>
  try {
    const v: unknown = JSON.parse(paText ?? '')
    o = typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : {}
  } catch {
    return false
  }
  return o['intake'] === 'pending' || (o['intake'] !== 'incomplete' && firstRunLine(paText, '') !== '')
}

/** The card has living docs: a `- ` line in its section other than the template's `- (none yet`. */
function hasLivingDocs(card: string | null): boolean {
  const m = /^## Living docs\b[^\n]*\n/m.exec(card ?? '')
  if (m === null) {
    return false
  }
  const rest = (card ?? '').slice(m.index + m[0].length)
  const next = /^## /m.exec(rest)
  return (next === null ? rest : rest.slice(0, next.index)).split(/\r?\n/).some(l => l.startsWith('- ') && !l.startsWith('- (none yet'))
}

/** The steps the intake still owes, in order. */
export function intakeOwed(o: { paText: string | null; card: string | null; page: boolean }): IntakeStep[] {
  return [
    ...(firstRunLine(o.paText, '') !== '' ? ['memories' as const] : []),
    ...(hasLivingDocs(o.card) ? [] : ['living docs' as const]),
    ...(o.page ? [] : ['state page' as const]),
  ]
}

/** loop.json's count of intake spawns; losing it is harmless. */
export const intakeTriesOf = (s: LoopState): number => num((s as LoopState & { intakeTries?: unknown }).intakeTries)

/** loop.json's background job, null none. */
export function bgJobOf(s: LoopState): BgJob | null {
  const v = (s as LoopState & { bgJob?: unknown }).bgJob
  if (typeof v !== 'object' || v === null) {
    return null
  }
  const o = v as Record<string, unknown>
  const steps = Array.isArray(o['steps']) ? INTAKE_STEPS.filter(x => (o['steps'] as unknown[]).includes(x)) : []
  return str(o['agentId']) === '' ? null : { steps, agentId: str(o['agentId']), sid: str(o['sid']), spawnedAt: num(o['spawnedAt']), lastCompleteAt: num(o['lastCompleteAt']) }
}

/**
 * 3.36.7 (his word, 2026-12-05: "if no agent is actively running, its safe to install and reload, such as shells. but if
 * an agent is actively thinking ... tells the agent to pause its work quickly so an update can install, reload plugins,
 * then it resumes automatically"): a found release installs while a task runs once no agent is in a turn. One that is
 * (Claude, an expert, a coder) is sent `parkText`: it reaches a safe point and runs `tools/pa_park.py`, which waits on
 * PARK_FILE while PA3 installs and reloads, then tells it to go on in the same turn. Nothing is stopped or killed.
 */
export const PARK_FILE = '.run/mod/park.json'
/** Agents asked to park that have not within this long: the update is put off (`off`), installed when nobody is in a turn. */
export const PARK_WAIT_MS = 10 * 60_000
/** After a put-off, the agents are asked again no sooner than this. */
export const PARK_RETRY_MS = 60 * 60_000
/** Agent types that only read and report: never asked, never wait for (retrievers, the thinkers, the planner). */
const PARK_EXEMPT = /^(retriever-.*|pa-thinker|deep-thinker|pa-planner|Explore)$/

/** The agents an install waits for: in a turn (running, pending), not exempt, not parked. */
export function thinkingIds(list: readonly { id: string; status?: string; type?: string }[], parked: ReadonlySet<string>): string[] {
  return list.filter(a => (a.status === 'running' || a.status === 'pending') && !PARK_EXEMPT.test(a.type ?? '') && !parked.has(a.id))
    .map(a => a.id)
}

/** This process's ask for the release `version`: when (0 none yet), whom, and when the last one was put off (0 never). */
export type Park = { version: string; askAt: number; asked: string[]; putOffAt: number }

/** The install gate's step: install now (nobody in a turn), ask the agents in a turn not asked yet, wait, or put it off. */
export function parkStep(thinking: readonly string[], p: Park, now: number):
  { do: 'install' } | { do: 'ask'; ids: string[] } | { do: 'wait' } | { do: 'off' } {
  if (thinking.length === 0) {
    return { do: 'install' }
  }
  if (p.askAt === 0) {
    return p.putOffAt > 0 && now - p.putOffAt < PARK_RETRY_MS ? { do: 'wait' } : { do: 'ask', ids: [...thinking] }
  }
  if (now - p.askAt >= PARK_WAIT_MS) {
    return { do: 'off' }
  }
  const fresh = thinking.filter(id => !p.asked.includes(id))
  return fresh.length > 0 ? { do: 'ask', ids: fresh } : { do: 'wait' }
}

/** PARK_FILE's text: the release, the state (`asked`, `installing`, `done`, `off`) and when. */
export function parkDoc(version: string, state: 'asked' | 'installing' | 'done' | 'off', at: number, why = ''): string {
  return `${JSON.stringify({ version, state, at, ...(why === '' ? {} : { why }) })}\n`
}

/** The message an agent in a turn gets: no stop, a safe point, the park command, go on after. */
export function parkText(python: string, root: string, version: string): string {
  return `‹pa› A PA3 update (${version}) is ready to install. This is no stop and nothing is wrong. Reach a safe point ` +
    'soon: finish the step in hand, leave nothing half-done or staged, and start no new coder or long command. Then run, ' +
    `in the foreground: cd "${root}" && ${python} tools/pa_park.py\n` +
    'It waits while PA3 installs and reloads (usually a minute or two), then tells you to go on: carry on with your ' +
    'work where you left it. If it says to run it again, run it again. If your work is already done and reported, ' +
    'ignore this message and end your turn.'
}
