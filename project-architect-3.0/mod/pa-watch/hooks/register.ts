// PA 3.2 watcher plugin `pa-watch` (phase 3.22): activation, the debug log (T5a); the tools as inbox requests,
// `thinking` journal entries and the per-agent stream facts (T7); the activity lines and the usage line (T8b).
// 3.23 T5c: approach notes become `note` journal entries (experts `T<n>`, coders); the facts file carries type, description,
// parent, the latest note and the last three steps, for the router's running-now note; the sixth tool, `steer`.
// 3.23 T8: activity lines by role (the `colors` userConfig, PA_MOD_COLORS over it): glyphs, ANSI colors or a render rule.
// 3.23 T13d: each visible-text segment of an agent's step is a record in the live feed's folder (feed.ts). T13d.c3: the
// feed replaces the activity lines: the watcher draws nothing in the transcript (no `$.ui.log`), and `colors` retired.
// The router's own hooks never see the steps and tool calls of the agents it spawned (3.21 T4); this plugin does.
// The engine allows `$` only as `$.noun.method(...)` at the call site, so helpers are pure (activation.ts, debug.ts)
// and every `$` call is spelled inline in a hook (design.md, "Execution model").
// 3.24 T6: an active activation writes `.run/mod/heartbeat.json`; an activation hook that throws writes
// `.run/mod/error.json` (pa/health.py reads both; an inert session writes neither).
// 3.24 T8b: a successful Edit, MultiEdit, Write or NotebookEdit by Claude, an expert or a coder is an `edit` feed record
// (edit.ts): the router draws it in the native edit look as a note; no other tool call is recorded for display.
// 3.24 T13n: an Opus 5.5 narration block (a `thinking` block Claude Code draws white, told by its signature) feeds like
// text; the step's records are written at its end, in block order, once the api messages hold its signatures.
// 3.24 T13C: the usage line (`$.ui.status`) and the prices and spend it alone used are gone; the memory curator and the
// auditor feed like the experts (retrievers still never do); a plan draft's edit record is one labelled line (edit.ts).
// 3.24 T17b: the ladder (ladder.ts): a spawn asks T17a's resolver for its type's row (kept per session in `ladder`) and
// a managed agent is spawned on the row's model; its requests get the row's effort (Claude's never); the spawn's model
// and effort go to its facts file at once (the router shows them on its first feed line), and its first request's
// to a `spawn` journal entry. A resolver failure leaves the spawn as it is.
// 3.25 T6b: a spawn description's trailing `[effort <level>]` hint picks the row (`ladder-row --effort`, kept as
// `<type>@<level>`); that agent's requests keep its own row's effort; the hint is never shown (facts, feed, journal).
// 3.37.4: the one thing it draws in the transcript is nothing: the row of a copy of the developer's message (copiedAtom).
import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import { decide, ERROR_FILE, errorText, HEARTBEAT_FILE, heartbeatText, ledgerPath, paSetting, releaseOf, versionOf } from './activation'
import { eventFile } from './debug'
import { bashEditOf, EDIT_TOOLS, editHeader, editOf, editsShown } from './edit'
import type { FeedEdit } from './edit'
import { feedDirOf, feedName, feedPieces, feedRecord, feeds, lastLine, narrationIndexes, startsLine, startText, workOut } from './feed'
import type { StepBlock } from './feed'
import { displayWho, entryPath, entryText, filingOf, noteLines, noteWho, partnerIdOf, stamp, stepFactsText, whoOf } from './journal'
import { asksOther, effortLine, fallbackLine, hintOf, keepRow, ladderArgv, ownChoiceLine, PLANNER, retrieverCap, rowKey, rowOf, spawnFields, spawnModel, stepEffort, UNSET } from './ladder'
import type { LadderRow } from './ladder'
import { argLine, depthOf, HANDBACK, isPingStep, planningAfter, ctxOf } from './stream'
import type { StepUsage } from './stream'
import { argsOf, argSummary, holdsLeft, queuedReply, requestBody, requestName, TOOL_NAMES, TOOL_SPECS, validateInput } from './tools'
import { trimCut } from './trim'
import { heldBack, SHORT_CACHE, type Wait, waitLimit } from './wait'

const activeAtom = atom({ plugin: 'pa-watch', key: 'active' } as const, false)
const ladderAtom = atom({ plugin: 'pa-watch', key: 'ladder' } as const, {}) // 3.24 T17b: rows by agent type (3.25 T6b: `<type>@<level>` for a hint)

/** 3.37.4: the copies of the developer's messages left out of agents' requests, newest last: their rows are not drawn. An atom, so a
 * reload keeps them, and a row that read it is drawn again when a copy joins. */
const copiedAtom = atom({ plugin: 'pa-watch', key: 'copied' } as const, [] as string[])
const COPIES_KEPT = 200

// Module variables are lost on a hot reload; the next session.start or re-arm sets them again.
let debugDir = '' // `<root>/.run/mod/<sid>/debug` under PA_MOD_DEBUG=1 in an active session, else '' (no debug log)
let debugWanted = false // PA_MOD_DEBUG=1; 3.24 T8: an inert session writes nothing, so debugDir opens only when active
let counter = 0
let reqSeq = 0 // per-load sequence of inbox requests
let journalSeq = 0 // per-load sequence of journal entries
let entryPending: { path: string; text: string; since: number }[] = [] // 3.33: journal entries that did not land whole
const ENTRY_RETRY_MS = 6 * 60 * 60_000 // 3.33: how long such an entry is written again (a full disk freed by hand)
let feedSeq = 0 // per-load sequence of feed records (3.23 T13d)

/** Stream facts per agent (T8b draws the stream and usage lines from them); in-memory, lost on reload. */
type Facts = {
  model: string; effort: string; usage: unknown; tool: string; args: string; at: number
  type: string; description: string; parentId: string; note: string; steps: string[] // 3.23 T5c
  line: string // 3.23 T13d.c2: the last line of the latest feed segment
}
const facts = new Map<string, Facts>()
const factsOf = (id: string): Facts => facts.get(id) ??
  { model: '', effort: '', usage: null, tool: '', args: '', at: 0, type: '', description: '', parentId: '', note: '', steps: [], line: '' }
/** The facts file text of `f` written at `now` (the last step's `at` kept). */
const factsText = (f: Facts, ctx: number, now: number): string =>
  stepFactsText(f.model, f.effort, ctx, f.at, { type: f.type, description: f.description, parentId: f.parentId, note: f.note, steps: f.steps, updatedAt: now, line: f.line })

/** One debug event file: [path, text] for `$.fs.write`. */
function ev(kind: string, data: Record<string, unknown>): [string, string] {
  const ms = Date.now()
  counter += 1
  return [eventFile(debugDir, ms, counter, `watch.${kind}`), JSON.stringify({ ms, ev: `watch.${kind}`, ...data }, null, 1)]
}

const quiet = (): undefined => undefined

/** 3.28.1 T15: background shells (Bash `run_in_background`) per agent, `.run/mod/<sid>/shells.json` (pa loop.ts
 * SHELLS_FILE, shellsOf): `{ <agentId>: [{ id, name, at, type, exit?, moved? }] }`, from the call to its completion notice;
 * 3.32.1 T3: `moved` when Claude Code pushed a foreground call into the background at its time limit; 3.32.11 T2:
 * `ended` (ms) beside a failed shell's `exit`: the band drops its red row 2 minutes after it; 3.32.17: a stopped agent's
 * records go at the next turn's start (shellsPrune); 3.33.5: `proc`, the Claude Code process that started it (procOf).
 * 3.34: where its output goes (shellPaths): `cmd` (at most 300 chars), `out` (Claude Code's output file), `log` (the last
 * stdout redirect target), `guard` (a `pa_guard.py` run's status file); paths as written, a relative one joined to a
 * leading `cd <dir> &&`'s folder, else relative to the project root. 3.34.1: `desc`, the Bash call's own description
 * (the coder's title for the run; bfm: "Run pass-1 batch md_01 via loop in background"), at most 120 chars. */
type ShellRec = {
  id: string; name: string; at: number; type: string; exit?: number; ended?: number; moved?: boolean; proc?: string
  cmd?: string; out?: string; log?: string; guard?: string; desc?: string
}
let shellsChain: Promise<unknown> = Promise.resolve() // one read-modify-write at a time
/** A shell's name: the last script-like token's basename (`bake_rest.sh`), else the last command's first word; 3.3 T7:
 * a `pa_ext.py run` is `external <stem>`, its brief's basename without the extension (`external T4.c1`). 3.32.8: the
 * brief is the word after `run <config>/<alias>`, not the line's last (a redirect after it named the row after its
 * output file, so the row found no facts); `run --resume <label>` is `external <label>`. */
const shellName =(command: string): string => {
  const words = command.split(/\s+/).map(w => w.replace(/^["']|["';]$/g, '')).filter(w => w !== '')
  const ext = words.findIndex((w, i) => /(^|[\/\\])pa_ext\.py$/.test(w) && words[i + 1] === 'run')
  if (ext >= 0 && words.length > ext + 3) {
    const arg = words[ext + 3] ?? ''
    return `external ${words[ext + 2] === '--resume' ? arg : (arg.split(/[\/\\]/).pop()?.replace(/\.[^.]*$/, '') ?? '')}`
  }
  const script = [...words].reverse().find(w => /\.(sh|py|ps1|js|ts|cmd|bat)$/i.test(w))
  const last = command.split(/&&|\|\||;/).pop()?.trim().split(/\s+/)[0] ?? ''
  return (script ?? last).split(/[\/]/).pop() ?? ''
}
/** 3.34 (C2): a command's output paths for its ShellRec: `log`, the last `>`, `>>`, `&>` or `1>` target that is not
 * `/dev/null` or `&N` (`2>&1` is none); `guard`, `pa_guard.py`'s `--log` value + `.guard.json`; `out`, from the Bash
 * result's "Output is being written to: <path>." (the final dot stripped). */
const unquote = (w: string): string => w.replace(/^"(.*)"$|^'(.*)'$/, (_, a?: string, b?: string) => a ?? b ?? '')
/** 3.34.3 (bfm: `P=.run/3.45/t22; … --log $P/x13/loopA2.log` was recorded as written, so its row found no status
 * file): `$P` or `${P}` in a path becomes the value the command itself gives it (`P=…`, `export P=…`, in order, a
 * value's own references expanded). Each Bash call is a fresh shell, so a path's variable is set in its command; one
 * it does not set stays as written. */
const expandVars = (p: string, vars: ReadonlyMap<string, string>): string =>
  p.replace(/\$\{([A-Za-z_]\w*)\}|\$([A-Za-z_]\w*)/g, (all: string, a?: string, b?: string) => vars.get(a ?? b ?? '') ?? all)
const shellVars = (command: string): Map<string, string> => {
  const vars = new Map<string, string>()
  for (const x of command.matchAll(/(?:^|[;&|(]|\s)(?:export\s+)?([A-Za-z_]\w*)=("[^"]*"|'[^']*'|[^\s;&|()<>]*)/g)) {
    vars.set(x[1] ?? '', expandVars(unquote(x[2] ?? ''), vars))
  }
  return vars
}
const shellPaths = (command: string, resultText: string): { cmd: string; out?: string; log?: string; guard?: string } => {
  const vars = shellVars(command)
  const ex = (w: string): string => expandVars(unquote(w), vars)
  const cdw = /^\s*cd\s+("[^"]*"|'[^']*'|[^\s;&|]+)\s*&&/.exec(command)?.[1]
  const cd = cdw === undefined ? undefined : ex(cdw)
  const at = (p: string): string => (cd === undefined || /^([\/\\~]|[A-Za-z]:[\/\\])/.test(p) ? p
    : `${cd.replace(/[\/\\]+$/, '')}/${p}`)
  const targets = [...command.matchAll(/(?<![\w&>])(?:&>>?|1?>>?)\s*("[^"]*"|'[^']*'|[^\s;&|()<>]+)/g)]
    .map(x => ex(x[1] ?? '')).filter(t => t !== '' && t !== '/dev/null')
  const log = targets[targets.length - 1]
  const words = command.split(/\s+/).map(ex)
  const g = words.findIndex(w => /(^|[\/\\])pa_guard\.py$/.test(w))
  const rest = g < 0 ? [] : words.slice(g + 1, words.includes('--', g) ? words.indexOf('--', g) : undefined)
  const li = rest.findIndex(w => w === '--log' || w.startsWith('--log=') || w === '--wait') // 3.37.3: a run taken over
  const lw = li < 0 ? '' : (rest[li] ?? '')
  const glog = li < 0 ? '' : (lw.startsWith('--log=') ? lw.slice(6) : (rest[li + 1] ?? ''))
  // 3.34.1: the path alone (it has no spaces), its sentence's final dot stripped; the sentences after it are not part
  // of it (bfm: "….output. You will be notified when it completes …" was taken whole).
  const out = /Output is being written to: (\S+)/.exec(resultText)?.[1]?.replace(/\.$/, '')
  return {
    cmd: command.slice(0, 300), ...(out ? { out } : {}), ...(log === undefined ? {} : { log: at(log) }),
    ...(glog === '' ? {} : { guard: `${at(glog)}.guard.json` }),
  }
}
/** 3.35: what an agent reads right after it starts a run under PA3's guard (the Bash result's `context`). */
export const guardLaunchNote = (id: string): string =>
  `PA3: this run (${id}) is under the guard, and its statusline row shows only the counts it prints (the long-run ` +
  'recipe, project-architect section 9). Its script prints them itself into the guard log, one per level of its ' +
  'work with its own word (`PROGRESS: batches 2/7`, `PROGRESS: keys 41/187`), at least every few minutes and only ' +
  `when a count changes. If it does not, stop it now (TaskStop ${id}), add them to the script, and start it again; ` +
  'never a second shell to report for it (3.36.11). --estimate comes from measured times when you have them.'
/** 3.34 (C4): PA3's guard exits 124 on a stall, its only stop (3.34.2: the overrun stop, 125, removed: "not force
 * timelimits"); the line's reason when the status file has none. */
const GUARD_REASON: Readonly<Record<number, string>> = { 124: 'no CPU and no output for 10 min' }
/** 3.34.2: the head of a shell's output read for the guard's `pa_guard: status <path>` line (a command may print first). */
const GUARD_HEAD = 16384
/** 3.32.7: `pa_ext.py run`'s exit when it refused to start the coder (pa_ext `claim`); its shell leaves no record. */
const EXT_REFUSED = 4
/** The completion notice's task id and outcome: removed (`exit` undefined) on a clean end, else its exit code (-1 unknown). */
const shellEnd = (text: string): { id: string; exit?: number } | null => {
  const id = /<task-id>([^<]+)<\/task-id>/.exec(text)?.[1]?.trim() ?? ''
  if (!text.includes('<task-notification>') || id === '') {
    return null
  }
  const status = /<status>([^<]*)<\/status>/.exec(text)?.[1]?.trim() ?? ''
  const code = /exit code:?\s*(-?\d+)/i.exec(text)?.[1]
  const exit = code === undefined ? undefined : Number(code)
  return status === 'completed' && (exit === undefined || exit === 0) ? { id } : { id, exit: exit ?? -1 }
}
const shellsEdit = async ($: Pick<EngineInterface, 'fs' | 'session'>, f: (s: Record<string, ShellRec[]>) => Record<string, ShellRec[]> | null): Promise<void> => {
  const run = shellsChain.then(async () => {
    const path = `${await $.session.root()}/.run/mod/${await $.session.id()}/shells.json`
    let cur: Record<string, ShellRec[]> = {}
    try {
      const v = JSON.parse((await $.fs.read(path).catch(() => null)) ?? '{}') as unknown
      cur = typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Record<string, ShellRec[]>) : {}
    } catch {
      cur = {}
    }
    const next = f(cur)
    if (next !== null) {
      await $.fs.write(path, JSON.stringify(Object.fromEntries(Object.entries(next).filter(([, l]) => l.length > 0))))
    }
  })
  shellsChain = run.catch(quiet)
  await run.catch(quiet)
}
/** 3.37.3 (developer 2026-12-23: his messages go to Claude only, and PA3 brings them there): Claude Code (2.1.347 on, auto and
 * plan mode; anthropics/claude-code#118256) copies what he types in the main session, and the answers he picks, into every
 * agent's requests. A copy opens with one of its two headings: "What the user said to the coordinator session that started this
 * agent, copied in when ..." or "Background recorded in the coordinator session that started this agent, whose author is not
 * established, copied in when ...". Only the first line counts: a correction or a notice that quotes the words has its own. */
export const isCopiedMessage = (type: string, text: string): boolean =>
  type === 'queued_command' && /^\s*[^\n]{0,60}\bthe coordinator session that started this agent\b[^\n]*\bcopied in\b/.test(text)
/** 3.37.4: a copy's words as its row shows them: without the heading, on one line. */
export const copiedText = (text: string): string => flatText(text.replace(/^\s*[^\n]*\n/, '')).slice(0, 4000)
/** 3.37.4: whether a transcript row is such a copy's (developer 2026-12-23: a new coder's view showed his old messages as if he had
 * typed them there). Claude Code draws the row from its full text before it asks what the agent reads, and never again. Both must
 * hold: nobody is named as its sender (`unclassified`; what he types to an agent is `composer`), and its words are in a copy that
 * was left out. */
export const isCopiedRow = (origin: string, text: string, copies: readonly string[]): boolean => {
  const row = flatText(text).slice(0, 2000)
  return origin === 'unclassified' && row !== '' && copies.some(c => c.includes(row))
}
const flatText = (text: string): string => text.replace(/\s+/g, ' ').trim()
/** 3.24 T17b: the ladder's row for a spawn, asked at every agent's start (3.37.5, 0.1 s: the same call sees another subscription tier
 * or another ladder at once; was once per session and type); the last one known when the resolver gives none. */
const ladderRow = async ($: Pick<EngineInterface, 'env' | 'fs' | 'process' | 'session' | 'state'>, type: string, level: string): Promise<{ row: LadderRow | null; exitCode: number | null }> => {
  const key = rowKey(type, level)
  const root = await $.session.root()
  const paText = await $.fs.read(`${root}/.claude/pa.json`).catch(() => null)
  const home = (await $.env.get('USERPROFILE')) ?? (await $.env.get('HOME')) ?? ''
  const argv = ladderArgv(paSetting(paText, 'python'), ledgerPath(await $.env.get('PA_MOD_PA3_DIR'), home), type, root, level)
  const ran = argv === null ? null : await $.process.run(argv, { cwd: root, timeoutMs: 10_000 }).catch(() => null)
  const got = ran !== null && ran.exitCode === 0 ? rowOf(ran.stdout, key) : null
  if (got !== null) {
    await update($, ladderAtom, rs => keepRow(rs, got))
  }
  return { row: got ?? (await read($, ladderAtom))[key] ?? null, exitCode: ran?.exitCode ?? null }
}
/** 3.37.3: a coder's cache life, and the states in which only a message would wake it. */
const CODER = 'pa-coder'
const CODER_CACHE_MS = 300_000
const IDLE: ReadonlySet<string> = new Set(['waiting', 'idle', 'completed'])
/** What an agent reads when its message would wake a cold coder. `runs`: the logs (or names) of runs that coder still waits on. */
export const coldCoderRefusal = (id: string, idleMs: number, ctx: number, runs: readonly string[]): string =>
  `Refused by PA3: coder ${id} is cold. Its last request was ${String(Math.round(idleMs / 60_000))} min ago, so this message would write its whole ` +
  `context again${ctx > 0 ? ` (${String(Math.round(ctx / 1000))}k tokens)` : ''}. Brief a fresh pa-coder instead, naming this one's commit and log.` +
  (runs.length === 0 ? '' : ` It still waits on: ${runs.join(', ')}. That goes on; \`PY tools/pa_guard.py --stop <log>\` stops a guarded run when it must not.`)
/** 3.32.17: the records of agents Claude Code lists as stopped (`killed`, `failed`) are dropped: a stop kills the agent's
 * shells and no completion notice comes for them (bfm, 2026-11-13: a stopped coder's `type_census.py` stayed on the
 * status line 13 hours, under every later task). */
const STOPPED: ReadonlySet<string> = new Set(['killed', 'failed'])
/** 3.33.5: the agents whose last call was a hand-back other than `WAITING: shell` (bfm, 2026-12-01: T22's c15, stopped,
 * handed back "blocked" first, so listed `completed`; Claude Code killed its shell 24 s later and no notice came: its row
 * stayed 2.5 days). Once listed `completed`, its hand-back is delivered and nothing of its runs on. */
const handed = new Set<string>()
const WAITING_SHELL = /^\s*WAITING:\s*shell\b/i
/** 3.33.5: this Claude Code process's token (PA_WATCH_PROC; pa's PA_MOD_PROC is pa's own): kept in the process's
 * environment, so a lost hooks worker keeps it. A shell's notice reaches only the process that started it, so a record
 * of another process (or of a mod before 3.33.5, which loads only at a start) can never clear: it goes. */
let procTok = ''
const procOf = async ($: Pick<EngineInterface, 'env' | 'session' | 'clock'>): Promise<string> => {
  const env = (await $.env.get('PA_WATCH_PROC').catch(() => undefined)) ?? ''
  if (env !== '') {
    procTok = env
    return env
  }
  if (procTok === '') {
    procTok = `${(await $.session.id()).slice(0, 8)}-${String(await $.clock.now())}`
  }
  await $.env.set('PA_WATCH_PROC', procTok).catch(quiet)
  return procTok
}
const shellsPrune = async ($: Pick<EngineInterface, 'fs' | 'session' | 'agent' | 'env' | 'clock'>): Promise<void> => {
  const list = await $.agent.list().catch(() => [])
  const gone = new Set(list.filter(a => STOPPED.has(a.status) || (a.status === 'completed' && handed.has(a.id))).map(a => a.id))
  const proc = await procOf($)
  const keep = (a: string, x: ShellRec): boolean => !gone.has(a) && x.proc === proc
  await shellsEdit($, s => (Object.entries(s).some(([a, l]) => l.some(x => !keep(a, x)))
    ? Object.fromEntries(Object.entries(s).map(([a, l]) => [a, l.filter(x => keep(a, x))])) : null))
}

/** 3.32.1 T5: each helper's parent, `.run/mod/<sid>/parents.json` (pa loop.ts PARENTS_FILE, parentsOf): `{ <child>: <parent> }`,
 * from the Agent call that started it; Claude Code leaves `parentId` out of its list for some helpers. */
let parentsChain: Promise<unknown> = Promise.resolve() // one read-modify-write at a time
const parentsSet = async ($: Pick<EngineInterface, 'fs' | 'session'>, child: string, parent: string): Promise<void> => {
  const run = parentsChain.then(async () => {
    const path = `${await $.session.root()}/.run/mod/${await $.session.id()}/parents.json`
    let cur: Record<string, string> = {}
    try {
      const v = JSON.parse((await $.fs.read(path).catch(() => null)) ?? '{}') as unknown
      cur = typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Record<string, string>) : {}
    } catch {
      cur = {}
    }
    if (cur[child] !== parent) {
      await $.fs.write(path, JSON.stringify({ ...cur, [child]: parent }))
    }
  })
  parentsChain = run.catch(quiet)
  await run.catch(quiet)
}

/** Each agent seen: who it is, how deep, its last context (the facts file's `ctx`). */
type Who = { who: string; depth: number; ctx: number; noted?: string; planning?: boolean } // noted: the turn whose approach note was taken; planning: after a pa-planning Skill call, until `plan` (3.23 T8)
const agents = new Map<string, Who>()

/** 3.24 T17b: agents spawned in this load whose first request is not journalled yet: their type and row. */
const spawned = new Map<string, { type: string; row: LadderRow | null }>()
/** 3.25 T6b: a hinted agent's own spawn row (`<type>@<level>`): its requests get this row's effort, not its type's. */
let fableSaid = 0 // 3.38.0: the end (epoch s) of the Fable limit the developer was last told of
const ownRows = new Map<string, LadderRow>()
/** 3.40.0: each agent's reply at work: its request's start and its command moved to the background (wait.ts). */
const waits = new Map<string, Wait>()

/** 3.24 T6: the error record pa/health.py reads, for an activation hook that threw; only where the mod would be active
 * (pa.json mod: on), so an inert session still writes nothing. Never throws. */
async function errorRecord($: Pick<EngineInterface, 'fs' | 'session' | 'env' | 'clock'>, sid: string, hook: string, error: string): Promise<void> {
  try {
    const root = await $.session.root()
    const paText = await $.fs.read(`${root}/.claude/pa.json`).catch(() => null)
    if (decide(paText, await $.env.get('PA_MOD_OFF'), versionOf(await $.session.version())).active) {
      await $.fs.write(`${root}/${ERROR_FILE}`, errorText(sid === '' ? await $.session.id() : sid, 'pa-watch', hook, error, await $.clock.now()))
    }
  } catch {
    // best effort: the record must never fail the handler that writes it
  }
}

/** Claude Code's refusal of `$.tool.register` in a process with no session ("... is not available in this mode: no
 * session is bound in this process ...; catch it and carry on"). */
const NO_SESSION = /is not available in this mode/

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const root = await $.session.root()
    const sid = await $.session.id()
    debugWanted = (await $.env.get('PA_MOD_DEBUG')) === '1'
    const paText = await $.fs.read(`${root}/.claude/pa.json`).catch(() => null)
    const version = versionOf(await $.session.version())
    const decision = decide(paText, await $.env.get('PA_MOD_OFF'), version)
    await update($, activeAtom, () => decision.active)
    debugDir = debugWanted && decision.active ? `${root}/.run/mod/${sid}/debug` : ''
    if (decision.active) {
      // 3.24 T6: the heartbeat pa/health.py checks (the release from the plugin's root, two up).
      const release = releaseOf(await $.fs.read(`${$.plugin.root}/../../VERSION`).catch(() => null))
      await $.fs.write(`${root}/${HEARTBEAT_FILE}`, heartbeatText(sid, release, version, await $.clock.now(), 'pa-watch')).catch(quiet)
      for (const spec of TOOL_SPECS) {
        try {
          await $.tool.register(spec)
        } catch (err) {
          // 3.32.19 (bfm 3.32.18): a process with no session (a sign-out that ended at once) registers no tools; Claude
          // Code's own error says to catch it and carry on. Recorded as a failure, it started a repair at the next start.
          if (NO_SESSION.test(err instanceof Error ? err.message : String(err))) {
            break
          }
          throw err
        }
      }
    }
    if (debugDir !== '') {
      await $.fs.write(...ev('activation', { why: 'start', sid, version, decision })).catch(quiet)
    }
    return next(e)
  }).catch(async ($, e, next) => {
    if (next.error.kind === 'throw') {
      await errorRecord($, '', 'session.start', next.error.message ?? '')
    }
    return next(e)
  })

  // A /clear or a resume resets $.state (or starts a new process): decide again under the session id it goes on with.
  on('classic.SessionStart', async ($, e, next) => {
    const source = e.source
    if (source === 'resume' || source === 'clear') {
      const root = await $.session.root()
      const paText = await $.fs.read(`${root}/.claude/pa.json`).catch(() => null)
      const version = versionOf(await $.session.version())
      const decision = decide(paText, await $.env.get('PA_MOD_OFF'), version)
      await update($, activeAtom, () => decision.active)
      debugDir = debugWanted && decision.active ? `${root}/.run/mod/${e.session_id}/debug` : ''
      if (decision.active) { // 3.24 T6: the heartbeat under the session id it goes on with
        const release = releaseOf(await $.fs.read(`${$.plugin.root}/../../VERSION`).catch(() => null))
        await $.fs.write(`${root}/${HEARTBEAT_FILE}`, heartbeatText(e.session_id, release, version, await $.clock.now(), 'pa-watch')).catch(quiet)
      }
      if (debugDir !== '') {
        await $.fs.write(...ev('activation', { why: `classic.SessionStart:${source}`, sid: e.session_id, version, decision })).catch(quiet)
      }
    }
    return next(e)
  }).catch(async ($, e, next) => {
    if (next.error.kind === 'throw') {
      await errorRecord($, e.session_id, `classic.SessionStart:${e.source}`, next.error.message ?? '')
    }
    return next(e)
  })

  // 3.29.9: the router's display trim. The router's `$.session.compact({ instructions: 'pa-trim …' })` skips its own
  // hooks, so this one answers it, no model: the main conversation's rows from the validated cut point on, the very
  // objects handed in (their handles kept). Every other compaction goes on (the router refuses those, as before).
  on('session.compact', async ($, e, next) => {
    if (e.agentId !== undefined || e.trigger !== 'plugin') {
      return next(e)
    }
    const k = trimCut(e.instructions, e.messages)
    if (k === null) {
      return next(e)
    }
    if (debugDir !== '') {
      await $.fs.write(...ev('trim', { k, rows: e.messages.length })).catch(quiet)
    }
    return k < 0 ? { skip: 'pa trim: no cut point' } : { messages: e.messages.slice(k) }
  })

  // 3.24 T17b: every spawn asks the ladder for its type's row (ladderRow), sets a managed agent's model, and writes the spawn's
  // model and effort to its facts file. Never blocks or fails a spawn: no row leaves it as it is.
  on('agent.spawn', async ($, e, next) => {
    const type = e.subagentType
    if (!(await read($, activeAtom).catch(() => false)) || e.fork || UNSET.includes(type)) {
      return next(e)
    }
    let row: LadderRow | null = null
    const { level, desc } = hintOf(e.description) // 3.25 T6b: an `[effort <level>]` hint picks the row
    if (e.resume === undefined) { // a resume (a warming ping, a message) keeps what it runs on: no question to ask
      try {
        const got = await ladderRow($, type, level)
        row = got.row
        if (debugDir !== '') {
          await $.fs.write(...ev('ladder', { type: rowKey(type, level), row, exitCode: got.exitCode })).catch(quiet)
        }
      } catch {
        row = null
      }
    } else {
      row = ownRows.get(e.resume.agentId) ?? (await read($, ladderAtom).catch(() => ({})) as Record<string, LadderRow | undefined>)[rowKey(type, level)] ?? null
    }
    const model = spawnModel(row, e)
    const r = await next(model === null ? e : { ...e, model })
    const id = r.agentId
    if (id !== undefined && r.deny === undefined) {
      // 3.29 T2: a message to a finished agent (a warming ping) resumes it through this hook under its own id. Its
      // facts file is already written, so it is a resume: no second spawn entry and no second start line.
      const factsPath = `${await $.session.root()}/.run/mod/${await $.session.id()}/agents/${id}.json`
      const prior = await $.fs.read(factsPath).catch(() => null)
      const resumed = prior !== null
      if (!resumed) {
        spawned.set(id, { type, row })
      }
      if (row !== null && !(resumed && ownRows.has(id))) {
        // 3.25 T6b, every agent since 3.37.5: it keeps the effort it started with, whatever changes later (Claude Code keeps
        // its model on a resume); after a reload of the mod its facts file still says which
        const had = resumed ? /"effort":\s*"([a-z]+)"/.exec(prior)?.[1] ?? '' : ''
        ownRows.set(id, had === '' ? row : { ...row, effort: had as LadderRow['effort'] })
      }
      const line = resumed ? null : ownChoiceLine(type, row)
      if (line !== null) {
        $.ui.log(line, { to: 'transcript' })
      }
      const off = resumed || Math.abs((row?.fallback?.until ?? fableSaid) - fableSaid) < 3_600 ? null : fallbackLine(type, row) // 3.38.0: once per limit
      if (off !== null) {
        fableSaid = row?.fallback?.until ?? 0
        $.ui.log(off, { to: 'transcript' })
      }
      const effort = row?.effort ?? ''
      const f = { ...factsOf(id), model: r.model, effort, type, description: desc, parentId: e.parentAgentId ?? '' }
      facts.set(id, f)
      const write = async (): Promise<void> => {
        await $.fs.write(`${await $.session.root()}/.run/mod/${await $.session.id()}/agents/${id}.json`, factsText(f, 0, Date.now()))
      }
      await write().catch(quiet)
    }
    return r
  }).catch(async ($, e, next) => next(e)) // a failed hook leaves the spawn as it is

  // Every agent's steps: chunks pass through unchanged; the feed records, the facts file, and a step that had thinking
  // becomes a journal `thinking` entry. A `.` ping turn writes no record. The text before a SubagentHandback call is no note.
  // 3.24 T17b: a managed agent's request gets its row's effort (`stream` is made once its type is known).
  on('turn.step', async function* ($, e, next) {
    const agentId = e.agentId
    const active = await read($, activeAtom).catch(() => false)
    let me: Who | undefined
    if (active && agentId !== undefined) {
      me = agents.get(agentId)
      if (me === undefined) {
        const list = await $.agent.list().catch(() => [])
        const row = list.find(a => a.id === agentId)
        const f0 = factsOf(agentId) // 3.24 T17b: the spawn's facts when the list has no row
        let who = displayWho(row?.type ?? f0.type)
        facts.set(agentId, { ...f0, type: row?.type ?? f0.type, description: row === undefined ? f0.description : hintOf(row.description).desc, parentId: row?.parentId ?? f0.parentId })
        if (who === '') {
          const root = await $.session.root()
          const sid = await $.session.id()
          const partnerId = partnerIdOf(await $.fs.read(`${root}/.run/mod/${sid}/state.json`).catch(() => null))
          who = partnerId !== '' && partnerId === agentId ? 'Claude' : 'agent'
        }
        me = { who, depth: depthOf(agentId, list), ctx: 0 }
        agents.set(agentId, me)
      }
    }
    const type = agentId === undefined ? '' : factsOf(agentId).type
    const own = agentId === undefined ? undefined : ownRows.get(agentId)
    const want = me === undefined ? null : stepEffort(own ?? (await read($, ladderAtom).catch(() => ({})) as Record<string, LadderRow | undefined>)[type], type) ?? retrieverCap(type, e.effort)
    const stream = next(want === null ? e : { ...e, effort: want })
    if (agentId !== undefined) {
      waits.set(agentId, { at: Date.now(), moved: '' }) // 3.40.0: this reply's request reads the cache now (wait.ts)
    }
    const effort = String(want ?? e.effort ?? '')
    // 3.33: a journal entry written and read back; one that did not land whole (bfm-decomp 2026-11-23: a full disk left
    // two thinking entries empty) is written again at a later step, oldest first, for ENTRY_RETRY_MS
    const entry = async (path: string, text: string): Promise<void> => {
      const todo = [...entryPending, { path, text, since: Date.now() }]
      entryPending = []
      let stuck = false
      for (const p of todo) {
        if (Date.now() - p.since > ENTRY_RETRY_MS) {
          continue
        }
        if (stuck) {
          entryPending.push(p)
          continue
        }
        let ok = true
        try {
          await $.fs.write(p.path, p.text)
        } catch {
          ok = false
        }
        if (!ok || (await $.fs.read(p.path).catch(() => null)) !== p.text) {
          stuck = true
          entryPending.push(p)
        }
      }
    }
    // 3.24 T17b: an agent spawned in this load: its first request's model and effort, as a `spawn` journal entry.
    const first = agentId === undefined ? undefined : spawned.get(agentId)
    if (agentId !== undefined && first !== undefined) {
      spawned.delete(agentId)
      const ms = Date.now()
      const [date, time] = stamp(ms)
      journalSeq += 1
      const fields = spawnFields({ ts: new Date(ms).toISOString(), session: await $.session.id(), agentId, type: first.type, model: e.model, effort, row: first.row })
      const rel = entryPath(date, time, journalSeq, 'w', whoOf(first.type, agentId, '', factsOf(agentId).description), 'spawn')
      const body = `${first.type} ran on ${e.model} at ${effort === '' ? 'no effort' : effort}.`
      await entry(`${await $.session.root()}/${rel}`, entryText(fields, body))
    }
    // 3.23 T13d: the feed. Text before each tool chunk but the hand-back, and after the last tool chunk of a step that
    // made tool calls, is one record each (`kind` "text"); the final report and the text before the hand-back are not.
    // 3.23 T13d.c7: statements only (the developer's rule: what is white in a subagent's view); the step summaries
    // (`thinking` chunks) and tool calls never feed. c5's `kind` "summary" records are gone; `kind` stays "text".
    // 3.24 T13n: but a narration block does (white in the view); all the step's records are written at its end, which
    // comes before its tools run.
    // 3.31 T2b: the partner's hidden filing turn (the router's state: `filingInFlight`) feeds nothing; its thinking
    // entries stay.
    const feedOn = me !== undefined && agentId !== undefined && feeds(factsOf(agentId).type) &&
      !filingOf(await $.fs.read(`${await $.session.root()}/.run/mod/${await $.session.id()}/state.json`).catch(() => null), agentId)
    let feedDir = ''
    const feedOut = async (raw: string): Promise<void> => {
      const t = raw.trim()
      if (!feedOn || t === '' || agentId === undefined || me === undefined) {
        return
      }
      if (feedDir === '') {
        const root = await $.session.root()
        const sid = await $.session.id()
        feedDir = feedDirOf(await $.fs.read(`${root}/.run/mod/${sid}/state.json`).catch(() => null), root, sid)
      }
      const f = { ...factsOf(agentId), line: lastLine(t) }
      const at = Date.now()
      feedSeq += 1
      const body = feedRecord({ agent: agentId, type: f.type, desc: f.description, planning: me.planning === true, text: t, at, kind: 'text' })
      await $.fs.write(`${feedDir}/in/${feedName(at, feedSeq)}`, body).catch(quiet)
      // 3.23 T13d.c2: the facts' `line` (the band's step), written with the record.
      facts.set(agentId, f)
      await $.fs.write(`${await $.session.root()}/.run/mod/${await $.session.id()}/agents/${agentId}.json`, factsText(f, me.ctx, at)).catch(quiet)
    }
    // 3.24 T17g: a shown agent's start line at its first request, its facts carrying this request's model and effort, so
    // its first titled run names them even if it never feeds (feed.ts startsLine).
    if (first !== undefined && agentId !== undefined && startsLine(first.type)) {
      facts.set(agentId, { ...factsOf(agentId), model: e.model, effort })
      await feedOut(startText(factsOf(agentId).description))
    }
    const blocks: StepBlock[] = [] // the step's blocks in order, for the feed (3.24 T13n)
    let sawTool = false
    let thinking = ''
    let text = '' // text since the last tool chunk: an approach note when a tool chunk follows
    let approach = '' // the text before the turn's first tool call (T5c), '' when this step has none
    for await (const chunk of stream) {
      if (me !== undefined) {
        const lastBlock = blocks[blocks.length - 1]
        if ((chunk.kind === 'thinking' || chunk.kind === 'text') && lastBlock !== undefined && lastBlock.kind === chunk.kind && lastBlock.index === chunk.index) {
          lastBlock.text += chunk.text
        } else if (chunk.kind === 'thinking' || chunk.kind === 'text') {
          blocks.push({ kind: chunk.kind, index: chunk.index, text: chunk.text })
        } else if (chunk.kind === 'tool') {
          blocks.push({ kind: 'tool', index: chunk.index, id: chunk.id, handback: chunk.name === HANDBACK })
        }
        if (chunk.kind === 'thinking') {
          thinking += chunk.text
        } else if (chunk.kind === 'text') {
          text += chunk.text
        } else if (chunk.kind === 'tool' && chunk.name !== HANDBACK) {
          sawTool = true
          if (me.noted !== e.turnId) {
            me.noted = e.turnId
            approach = text.trim()
          }
          text = ''
        } else if (chunk.kind === 'tool') {
          sawTool = true // the text before the hand-back is no feed line (feedPieces)
        }
      }
      yield chunk
    }
    const result = await stream.result
    const usage = result.usage as StepUsage | null
    if (agentId === undefined || me === undefined) {
      return result
    }
    const ping = e.index === 0 && isPingStep(result.answer, result.toolUses)
    // 3.24 T13n: the narration blocks by their signatures (the probe: the api messages end on this step's message here).
    const narration = feedOn && sawTool ? narrationIndexes(await $.session.messages({ agentId, as: 'api' }).catch(() => null), blocks) : new Set<number>()
    // 3.32.20: a step with no tool call ends the turn: its text is the final answer (the report comes by the hand-back),
    // or a waiting line when the agent still has work out, its own shell or helper (feed.workOut): that one feeds too
    // (bfm: 782 such lines in six days never reached the main session). Claude's words go through its hand-back.
    let waiting = false
    if (feedOn && !sawTool && !ping && me.who !== 'Claude' && blocks.some(b => b.kind === 'text' && b.text.trim() !== '')) {
      const base = `${await $.session.root()}/.run/mod/${await $.session.id()}`
      waiting = workOut(agentId, await $.fs.read(`${base}/shells.json`).catch(() => null),
        await $.fs.read(`${base}/parents.json`).catch(() => null), await $.agent.list().catch(() => []))
    }
    for (const piece of sawTool || waiting ? feedPieces(blocks, narration, sawTool ? !ping : true) : []) {
      await feedOut(piece)
    }
    me.ctx = usage === null ? me.ctx : ctxOf(usage)
    const now = Date.now()
    const f0 = factsOf(agentId)
    const f = { ...f0, model: e.model, effort, usage: result.usage, at: now, note: approach === '' ? f0.note : noteLines(approach) }
    facts.set(agentId, f)
    const root = await $.session.root()
    const sid = await $.session.id()
    // 3.22 T8f: the agent's last-step facts; the router stamps model and effort on its answer from them (T5c: and more).
    await $.fs.write(`${root}/.run/mod/${sid}/agents/${agentId}.json`, factsText(f, me.ctx, now)).catch(quiet)
    // T5c: an expert's or a coder's approach note is a `note` journal entry (the partner's text is its answer).
    const noter = approach === '' ? '' : noteWho(f.type, f.description)
    if (noter !== '') {
      const [date, time] = stamp(now)
      journalSeq += 1
      const body = entryText({ ts: new Date(now).toISOString(), session: sid, agentId, model: e.model, turnId: e.turnId }, approach)
      await entry(`${root}/${entryPath(date, time, journalSeq, 'w', noter, 'note')}`, body)
    }
    if (debugDir !== '') {
      await $.fs.write(...ev('step', { agentId, model: f.model, effort: f.effort, usage: f.usage, thinking: thinking.length, narration: narration.size })).catch(quiet)
    }
    if (thinking.trim() !== '') {
      const row = (await $.agent.list().catch(() => [])).find(a => a.id === agentId)
      const type = row?.type ?? ''
      const partnerId = type === '' ? partnerIdOf(await $.fs.read(`${root}/.run/mod/${sid}/state.json`).catch(() => null)) : ''
      const ms = Date.now()
      const [date, time] = stamp(ms)
      journalSeq += 1
      const rel = entryPath(date, time, journalSeq, 'w', whoOf(type, agentId, partnerId, row === undefined ? f.description : hintOf(row.description).desc), 'thinking')
      const text = entryText({ ts: new Date(ms).toISOString(), session: sid, agentId, model: e.model, effort: f.effort, turnId: e.turnId }, thinking.trim())
      await entry(`${root}/${rel}`, text)
    }
    return result
  })

  // Every agent's tool calls: the last one per agent goes to the stream facts (3.23 T13d.c3: no `↳` line).
  on('tool.call', async ($, e, next) => {
    if (e.agentId !== undefined && (await read($, activeAtom).catch(() => false))) {
      const args = argsOf(e as unknown as Record<string, unknown>)
      const me = agents.get(e.agentId)
      if (me !== undefined) {
        me.planning = planningAfter(me.planning === true, e.tool, args) // the Skill line before, the plan line in planning
      }
      // 3.33.5: a final hand-back marks its agent for shellsPrune; any other call (a resumed agent at work) lifts it.
      if (e.tool === HANDBACK && !WAITING_SHELL.test(String(args['message'] ?? ''))) {
        handed.add(e.agentId)
      } else {
        handed.delete(e.agentId)
      }
      const f0 = factsOf(e.agentId)
      // T5c: the last three steps, `Tool short-arg`, into the facts file at once (the step's own write came before its calls).
      const steps = e.tool === HANDBACK ? f0.steps : [...f0.steps, `${e.tool} ${argLine(args, 60)}`.trim()].slice(-3)
      const f = { ...f0, tool: e.tool, args: argSummary(args), steps }
      facts.set(e.agentId, f)
      if (steps !== f0.steps) {
        const root = await $.session.root()
        const sid = await $.session.id()
        await $.fs.write(`${root}/.run/mod/${sid}/agents/${e.agentId}.json`, factsText(f, me?.ctx ?? 0, Date.now())).catch(quiet)
      }
      if (debugDir !== '') {
        await $.fs.write(...ev('tool', { agentId: e.agentId, tool: f.tool, args: f.args })).catch(quiet)
      }
      if (e.tool === 'Bash') {
        // 3.28.1 T15: a background shell is recorded under its agent until its completion notice (session.append).
        // 3.32.1 T3: so is a call Claude Code moved to the background at its time limit (`moved: true`).
        // 3.40.0: a foreground command of a 5-minute agent ends its wait before the cache does (wait.ts)
        const wait = SHORT_CACHE.includes(f.type) && args['run_in_background'] !== true ? waits.get(e.agentId) : undefined
        if (wait !== undefined && wait.moved !== '') {
          return { deny: heldBack(wait.moved) }
        }
        const limit = wait === undefined ? null : waitLimit(wait.at, Date.now(), args['timeout'])
        const r = await next(limit === null ? e : ({ ...e, timeout: limit } as typeof e))
        let launchNote = '' // 3.35: a guarded run's launch reminder, read by the agent in the same turn
        const res = r.result as { backgroundTaskId?: unknown } | undefined
        const bg = args['run_in_background'] === true
        const id = typeof res?.backgroundTaskId === 'string' ? res.backgroundTaskId
          : ((bg ? /ID: (\w+)/ : /moved to the background \(ID: (\w+)\)|background with ID: (\w+)/).exec(r.text ?? '')?.slice(1).find(x => x !== undefined) ?? '')
        if (id !== '') {
          if (wait !== undefined) {
            wait.moved = id
          }
          const agent = e.agentId
          const type = f.type !== '' ? f.type : ((await $.agent.list().catch(() => [])).find(a => a.id === agent)?.type ?? '')
          const command = String(args['command'] ?? '')
          const said = [r.text ?? '', typeof r.result === 'string' ? r.result : ''].join('\n') // 3.34: the output file's sentence
          // 3.34: a guarded run is named by its command, the text after the guard's `--`.
          const guarded = /pa_guard\.py["']?\s.*?\s--\s+(.+)$/s.exec(command)?.[1]
          // 3.34.1: the call's own description is the run's title on the statusline row.
          const desc = String(args['description'] ?? '').replace(/\s+/g, ' ').trim().slice(0, 120)
          const rec: ShellRec = { id, name: shellName(guarded ?? command), at: Date.now(), type, ...(bg ? {} : { moved: true }), proc: await procOf($), ...shellPaths(command, said), ...(desc === '' ? {} : { desc }) }
          await shellsEdit($, s => ({ ...s, [agent]: [...(s[agent] ?? []).filter(x => x.id !== id), rec] }))
          if (guarded !== undefined) {
            launchNote = guardLaunchNote(id)
          }
        }
        // 3.32.20: the files the command changed (Claude Code's `bashEditDiff`), one card (edit.bashEditOf).
        await editCard(root => bashEditOf(r, root))
        // 3.35 (bfm 2026-12-03: an old loop relaunched under 3.34.4 printed only `batches 0/20`, ~13 h for an hour):
        // the long-run rule at the moment of the launch, so a run without its counts is fixed within seconds
        return launchNote === '' ? r : { ...r, context: [...(r.context ?? []), launchNote] }
      }
      if (e.tool === 'Agent' || e.tool === 'Task') {
        // 3.32.1 T5: the new helper's parent is the caller, recorded for pa (parents.json) and in its facts when empty.
        const r = await next(e)
        const res = r.result as { agentId?: unknown } | undefined
        const child = typeof res?.agentId === 'string' && res.agentId !== '' ? res.agentId : (/agentId: ([\w-]+)/.exec(r.text ?? '')?.[1] ?? '')
        const parent = e.agentId
        if (child !== '' && child !== parent) {
          await parentsSet($, child, parent)
          const fc = facts.get(child)
          if (fc !== undefined && fc.parentId === '') {
            const f2 = { ...fc, parentId: parent }
            facts.set(child, f2)
            await $.fs.write(`${await $.session.root()}/.run/mod/${await $.session.id()}/agents/${child}.json`,
              factsText(f2, agents.get(child)?.ctx ?? 0, Date.now())).catch(quiet)
          }
        }
        return r
      }
      if (e.tool === 'SendMessage' || e.tool === HANDBACK) {
        // 3.28.1 T15: the agent's report: its dead shells are cleared; a contract (`STATUS:`) clears all of them.
        const msg = String(args['message'] ?? '')
        const agent = e.agentId
        await shellsEdit($, s => (s[agent] === undefined ? null
          : { ...s, [agent]: /^\s*STATUS:/.test(msg) ? [] : (s[agent] ?? []).filter(x => x.exit === undefined) }))
      }
      if (EDIT_TOOLS.includes(e.tool)) {
        // 3.24 T8b: a successful file edit by Claude, an expert or a coder is one `edit` feed record; the band's line names it.
        const r = await next(e)
        await editCard(root => [editOf(e.tool, args, r, root)].filter((x): x is FeedEdit => x !== null))
        return r
      }
    }
    return next(e)

    /** 3.24 T8b: one `edit` feed record for a change by Claude, an expert or a coder (editsShown), the band's line naming
     * it; 3.32.20: the cards from `build` (an edit tool's call; 3.32.21: the files a Bash command changed, one card each
     * for up to three files), a record each, in order. */
    async function editCard(build: (root: string) => FeedEdit[]): Promise<void> {
      if (e.agentId === undefined) {
        return
      }
      const f = factsOf(e.agentId)
      const me = agents.get(e.agentId)
      const root = await $.session.root()
      const sid = await $.session.id()
      const stateText = await $.fs.read(`${root}/.run/mod/${sid}/state.json`).catch(() => null)
      const row = f.type !== '' ? null : (await $.agent.list().catch(() => [])).find(a => a.id === e.agentId)
      const type = row === null ? f.type : (row?.type ?? '')
      const desc = row === null ? f.description : hintOf(row?.description ?? '').desc
      const cards = editsShown(type, partnerIdOf(stateText) === e.agentId) ? build(root) : []
      for (const edit of cards) {
        const at = Date.now()
        const text = editHeader(edit)
        feedSeq += 1
        const body = feedRecord({ agent: e.agentId, type, desc, planning: me?.planning === true, text, at, kind: 'edit', edit })
        await $.fs.write(`${feedDirOf(stateText, root, sid)}/in/${feedName(at, feedSeq)}`, body).catch(quiet)
        const f2 = { ...factsOf(e.agentId), line: text }
        facts.set(e.agentId, f2)
        await $.fs.write(`${root}/.run/mod/${sid}/agents/${e.agentId}.json`, factsText(f2, me?.ctx ?? 0, at)).catch(quiet)
      }
    }
  })

  // 3.28.1 T15: a background shell's completion notice (a row in its agent's conversation): a clean end removes its
  // record; a failed one keeps it with its exit code (shown dead) until the agent reports. 3.32.7: so does a `pa_ext.py
  // run` refused at its start (exit 4: learning mode, a full lane, its label running), which ran no coder.
  on('session.append', async ($, e, next) => {
    const r = await next(e)
    try {
      const content = (e.message as { content?: unknown }).content
      const text = typeof content === 'string' ? content
        : (Array.isArray(content) ? content : []).map(b => (typeof b === 'object' && b !== null && (b as { type?: unknown }).type === 'text' ? String((b as { text?: unknown }).text ?? '') : '')).join('\n')
      const end = text.includes('<task-notification>') ? shellEnd(text) : null
      if (end !== null && (await read($, activeAtom).catch(() => false))) {
        const ended = await $.clock.now() // 3.32.11 T2
        const gone = (x: ShellRec): boolean => x.id === end.id
          && (end.exit === undefined || (end.exit === EXT_REFUSED && x.name.startsWith('external ')))
        let stopped: { agent: string; rec: ShellRec } | null = null // 3.34 (C4): a guarded run's first stop notice
        await shellsEdit($, s => {
          if (!Object.values(s).some(l => l.some(x => x.id === end.id))) {
            return null
          }
          for (const [a, l] of Object.entries(s)) {
            // 3.34.2: a record without `guard` may still be a guard's (one inside a script): its output says so below
            const x = l.find(y => y.id === end.id && y.exit === undefined && (y.guard !== undefined || y.out !== undefined))
            if (x !== undefined && end.exit === 124) {
              stopped = { agent: a, rec: x }
            }
          }
          return Object.fromEntries(Object.entries(s).map(([a, l]) => [a, l.filter(x => !gone(x))
            .map(x => (x.id === end.id ? { ...x, exit: end.exit, ended } : x))]))
        })
        const stop = stopped as { agent: string; rec: ShellRec } | null
        const root = stop === null ? '' : await $.session.root()
        const abs = (p: string): string => (/^([\/\\~]|[A-Za-z]:[\/\\])/.test(p) ? p : `${root}/${p}`)
        // 3.34.2 (bfm: `--log $P/x13/loopA.log` was recorded as written): the status file the guard named in the
        // shell's output (`pa_guard: status <path>`, its first line) when the recorded one does not read
        const named = stop === null || stop.rec.out === undefined ? undefined
          : [...((await $.fs.read(abs(stop.rec.out)).catch(() => null)) ?? '').slice(0, GUARD_HEAD).matchAll(/^pa_guard: status (.+?)\s*$/gm)].pop()?.[1]
        if (stop !== null && end.exit !== undefined && (stop.rec.guard !== undefined || named !== undefined)) {
          // 3.34 (C4): one line under the shell's agent, drawn as its text (kind "text", as its statements and narration).
          // A record without `guard` whose output names none is no guard's: `timeout` exits 124 too.
          const sid = await $.session.id()
          let reason = ''
          for (const g of [stop.rec.guard, named]) {
            if (g === undefined || reason !== '') {
              continue
            }
            try {
              const v = JSON.parse((await $.fs.read(abs(g)).catch(() => null)) ?? '{}') as { reason?: unknown }
              reason = typeof v.reason === 'string' ? v.reason.trim() : ''
            } catch {
              reason = ''
            }
          }
          const stateText = await $.fs.read(`${root}/.run/mod/${sid}/state.json`).catch(() => null)
          const f = factsOf(stop.agent)
          const row = f.type !== '' ? null : (await $.agent.list().catch(() => [])).find(a => a.id === stop.agent)
          const type = row === null ? f.type : (row?.type ?? stop.rec.type)
          const desc = row === null ? f.description : hintOf(row?.description ?? '').desc
          const at = Date.now()
          feedSeq += 1
          // 3.34.1: the run's own title (its call's description) when it has one, else its name.
          const text = `‹pa› ${stop.rec.desc ?? stop.rec.name} stopped by PA3's guard: ${reason !== '' ? reason : (GUARD_REASON[end.exit] ?? '')}`
          const body = feedRecord({ agent: stop.agent, type, desc, planning: agents.get(stop.agent)?.planning === true, text, at, kind: 'text' })
          await $.fs.write(`${feedDirOf(stateText, root, sid)}/in/${feedName(at, feedSeq)}`, body).catch(quiet)
        }
      }
    } catch {
      // best effort: the row is kept whatever the record does
    }
    return r
  })

  // 3.34.1: Claude, experts and coders have TaskStop for shells only (bfm 2026-12-02: "pause all work" left a loop
  // running, Claude Code's auto mode refusing the `kill`). A TaskStop on a shell of this session runs and its record
  // goes at once (no completion notice comes for a stopped shell); on anything else (an agent) it is refused: PA3 never
  // stops an agent, corrections are messages.
  // 3.37.0: an Agent call asking for another level than medium starts its agent at medium (a managed one at its row,
  // turn.step above) and the line says so; the planner and the thinkers keep theirs. Never blocks a spawn.
  on('tool.call', { tool: 'Agent' }, async ($, e, next) => {
    const args = argsOf(e as unknown as Record<string, unknown>)
    const type = String(args['subagent_type'] ?? '') || 'general-purpose'
    if (!asksOther(type, args['effort'], String(args['description'] ?? '')) || !(await read($, activeAtom).catch(() => false))) {
      return next(e)
    }
    // 3.37.5: with a higher effort of the project's own (its ladder) that decides, and the spawn's own line says so
    const own = await ladderRow($, type, '').then(r => r.row, () => null)
    if (own === null || !own.set || !['high', 'xhigh', 'max'].includes(own.effort)) {
      $.ui.log(effortLine(type), { to: 'transcript' })
    }
    return next(args['effort'] === undefined ? e : { ...e, effort: 'medium' })
  }).catch(async ($, e, next) => next(e))

  // 3.37.3: Claude Code's copies of the developer's messages are left out of every agent's requests, Claude's included (it has
  // each message from PA3). Here, not in pa: a plugin's hooks never see the agents it spawned itself. Tested live 2026-12-23
  // (docs/pa3-build/3.3/copytest): corrections and shell notices, queued the same way, still arrive.
  on('prompt.attachment', async ($, e, next) => {
    if (e.agentId === undefined || !isCopiedMessage(e.type, e.text) || !(await read($, activeAtom).catch(() => false))) {
      return next(e)
    }
    if (debugDir !== '') {
      await $.fs.write(...ev('copy.out', { agentId: e.agentId, chars: e.text.length })).catch(quiet)
    }
    const words = copiedText(e.text)
    if (words !== '' && !(await read($, copiedAtom).catch(() => [words])).includes(words)) {
      await update($, copiedAtom, l => (l.includes(words) ? l : [...l, words].slice(-COPIES_KEPT))).catch(quiet)
    }
    return { text: null }
  }).catch(async ($, e, next) => next(e))

  // 3.37.4: the row of such a copy draws nothing. In the terminal only: the app draws a session's rows itself.
  on('ui.render', { component: 'UserMessage' }, async ($, e, next) => {
    if (e.props.origin.kind !== 'unclassified' || !isCopiedRow(e.props.origin.kind, e.props.text, await read($, copiedAtom))) {
      return next(e)
    }
    const { Box } = $.ui.resolve(e)
    return Box({})
  }).catch(async ($, e, next) => next(e))

  // 3.37.3 (developer 2026-12-23: a cold cache is never used): a message to a coder that is not at work and whose 5-minute
  // cache has lapsed is refused. Claude and the experts have their own check in pa (isCold); a coder had none.
  on('tool.call', { tool: 'SendMessage' }, async ($, e, next) => {
    if (e.agentId === undefined || !(await read($, activeAtom).catch(() => false))) {
      return next(e)
    }
    const to = String(argsOf(e as unknown as Record<string, unknown>)['to'] ?? '').trim()
    const target = (await $.agent.list().catch(() => [])).find(a => a.id === to || (a.name !== undefined && a.name === to))
    if (target === undefined || target.type !== CODER || !IDLE.has(target.status)) {
      return next(e)
    }
    const dir = `${await $.session.root()}/.run/mod/${await $.session.id()}`
    const json = async (path: string): Promise<Record<string, unknown>> => {
      try {
        const v = JSON.parse((await $.fs.read(path).catch(() => null)) ?? '{}') as unknown
        return typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : {}
      } catch {
        return {}
      }
    }
    const f = await json(`${dir}/agents/${target.id}.json`)
    const at = typeof f['at'] === 'number' ? f['at'] : 0
    const idle = (await $.clock.now()) - at
    if (at <= 0 || idle < CODER_CACHE_MS) {
      return next(e)
    }
    const shells = (await json(`${dir}/shells.json`))[target.id]
    const runs = (Array.isArray(shells) ? shells as ShellRec[] : []).filter(x => x.exit === undefined)
    return { result: coldCoderRefusal(target.id, idle, typeof f['ctx'] === 'number' ? f['ctx'] : 0, runs.map(x => x.guard?.replace(/\.guard\.json$/, '') ?? x.desc ?? x.name)) } as never
  }).catch(async ($, e, next) => next(e))

  on('tool.call', { tool: 'TaskStop' }, async ($, e, next) => {
    if (!(await read($, activeAtom).catch(() => false))) {
      return next(e)
    }
    const args = argsOf(e as unknown as Record<string, unknown>)
    const id = String(args['task_id'] ?? args['shell_id'] ?? '').trim()
    const path = `${await $.session.root()}/.run/mod/${await $.session.id()}/shells.json`
    let recs: Record<string, ShellRec[]> = {}
    try {
      const v = JSON.parse((await $.fs.read(path).catch(() => null)) ?? '{}') as unknown
      recs = typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Record<string, ShellRec[]>) : {}
    } catch {
      recs = {}
    }
    const all = Object.values(recs).flatMap(l => (Array.isArray(l) ? l : []))
    if (id === '' || !all.some(x => x.id === id)) {
      const live = all.filter(x => x.exit === undefined).map(x => `${x.desc ?? x.name} (${x.id})`)
      return {
        result: `Refused by PA3: ${id === '' ? 'no task id' : id} is not a shell of this session. PA3 never stops an agent: ` +
          `send it a message (SendMessage). ${live.length > 0 ? `Running shells: ${live.join(', ')}.` : 'No shell is running.'}`,
      } as never
    }
    const r = await next(e)
    await shellsEdit($, s => (Object.values(s).some(l => l.some(x => x.id === id))
      ? Object.fromEntries(Object.entries(s).map(([a, l]) => [a, l.filter(x => x.id !== id)])) : null))
    return r
  })

  // 3.32.17: each turn's start drops the shell records of stopped agents (shellsPrune); by then the list shows the stop.
  // 3.33.5: and those of an agent whose final hand-back was delivered, and those another Claude Code process started.
  on('turn.start', async ($, e, next) => {
    const r = await next(e)
    if (await read($, activeAtom).catch(() => false)) {
      await shellsPrune($).catch(quiet)
    }
    return r
  })

  // The eight tools: a good call becomes one request file in the router's inbox, which its one-second tick drains.
  for (const name of TOOL_NAMES) {
    on('tool.call', { tool: `mcp__pa-watch__${name}` }, async ($, e) => {
      const input = argsOf(e as unknown as Record<string, unknown>)
      const bad = validateInput(name, input)
      if (bad !== null) {
        return { result: `error: ${bad}` }
      }
      const ms = Date.now()
      reqSeq += 1
      const file = requestName(ms, reqSeq, name)
      const id = file.slice(0, -'.json'.length)
      const failed = await (async (): Promise<string> => {
        const root = await $.session.root()
        const sid = await $.session.id()
        await $.fs.write(`${root}/.run/mod/${sid}/inbox/${file}`, requestBody(id, name, e.agentId ?? '', input, ms))
        return ''
      })().catch((err: unknown) => String(err).slice(0, 200))
      if (failed !== '') {
        return { result: `error: the request was not queued (${failed})` }
      }
      if (debugDir !== '') {
        await $.fs.write(...ev('request', { id, kind: name, caller: e.agentId ?? '' })).catch(quiet)
      }
      // 3.34.1: a release names the holds left after it, so a resume that misses one (bfm: `talk`) is seen at once.
      const left = name === 'release'
        ? holdsLeft(await $.fs.read(`${await $.session.root()}/.run/mod/loop.json`).catch(() => null), (input as { hold?: unknown }).hold)
        : undefined
      return { result: queuedReply(name, id, left) }
    })
  }
}
