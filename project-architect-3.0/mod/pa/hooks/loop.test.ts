import { describe, expect, test } from 'claude-code/testing'

import type { LoopState, LoopTask } from '../types'
import {
  agentFor, bandLine, closeNotice, plannerIdOf, defaultLoop, keepSummary, summariesOf, editIsDecision, FORWARD_TTL_MS, NO_CONTRACT_QUIET_MS, OWNER_STALE_MS, ownsLoop, parseLoop, popHold, pushHold, queuedTo, releaseHold, routeStatus,
  desktopText, ownerLive, ownerProcOf, SECOND_WINDOW_TEXT, runEnded, RUN_QUIET_MS, serializeLoop, silenceReleases, takesOver, taskCountIn, topHold, waitSpec, windowResumes, planCounts, projectName, sessionTitle,
  quietReply, nextPhaseOf, recalcSessions, withPhaseSid, archiveOf, bgJobOf, curateQuestion, firstRunLine, intakeCapNotice, intakeDue, intakeOwed, intakeTriesOf,
  markerOf, modFilesKey, shellsOf, externalReminder, setupNotice, runRunning, runToReport, RUN_REPORT_MS, RUN_STALE_MS, updateDoneNotice, updateKind, updateOutcome, UPDATE_LOG, UPGRADE_MD,
  extHealthOf, extHealthNotice, generalizableCount, bankQuestion, bankTask, bankNotice, startCheckOffline, startCheckState,
  batchDoneNotice, batchOf, driveOf, ordersPlan, runOrder, talkLine, withDrive, doneInName, STALL_NOTICE_MS, proposalOf,
  stopNotice, failedText, UNREAD_CHARS, cardMergeOf, openPhaseOf, finishedTaskDirs, catchUpNotice, runReviewNotice, mergeNotice, mergeText, CATCH_UP_QUESTION, mergeSeenOf, mergeSeenText, unseenMerge,
  expertsOf, formerIdsOf, MAX_FORMER, redirectOf, taskChild, manualUpdate, UPDATE_ENV, endedWords, runEndedNotice, BLOCK_CHARS,
  newReading, putOff, reportMark, reportNotice, reportTaskOf, REVIEW_LOST_MS, reviewDue, reviewedLine,
  offlineNotice, START_NOTICE_MARK, withoutStartNotices, usageRules, limitDocOf, limitHit, limitNote, refusalOf, bufferText,
} from './loop'
import { ORDERS } from './order.vectors'

// 3.32.10: a rules or candidates entry carries the planner's simple-English note under its line (the card's body).
describe('proposalOf', () => {
  test('the first line is the line; the rest, trimmed, the note; none for a bare line', async () => {
    expect(proposalOf('T2 — a batch is not done until its residue ran\nWhy: 124 functions had no rows.\r\nWhat it fixes: rows stay right.'))
      .toEqual({ line: 'T2 — a batch is not done until its residue ran', note: 'Why: 124 functions had no rows.\nWhat it fixes: rows stay right.' })
    expect(proposalOf('  M13: never push  ')).toEqual({ line: 'M13: never push', note: '' })
    expect(proposalOf('')).toEqual({ line: '', note: '' })
  })
})

describe('the one-time cookbook banking (3.30)', () => {
  test('marks counted as task_log.py counts them: a list item or a labelled line; not other kinds, not empty', () => {
    expect(generalizableCount('- generalizable: a\n  generalizable: b\nGotchas: generalizable: c\n- harness: d\n- generalizable:\n')).toBe(3)
    expect(generalizableCount('')).toBe(0)
  })
  test('the picker, the task after the running one, and the notice', () => {
    expect(bankQuestion(1, 0)).toContain('mark 1 lesson for the cookbook (0 in the current phase)')
    expect(bankTask('T11')).toBe('add-task --title "Bank the waiting cookbook lessons (one time, PA3 3.30)" --done-when ' +
      '"every lesson a task summary marks generalizable is banked in the cookbook or ruled out, by the project cookbook ' +
      'guidelines: PY tools/task_log.py gotchas --kind generalizable --all lists them, each is checked against the cookbook ' +
      '(its index cites a source phase and task), the ones never banked are banked, and a tool bug or a one-off is ruled out ' +
      'in one line of the summary" --coder none --after T11')
    expect(bankTask('T11')).not.toMatch(/[;|`$]|&&/) // what plan_edit refuses
    expect(bankTask('')).not.toContain('--after')
    expect(bankNotice(true, 'T11')).toContain(`command \`${bankTask('T11')}\``)
    expect(bankNotice(false)).toContain('put off the one-time cookbook banking')
  })
})

describe('external coder health (3.30)', () => {
  test('EXT-HEALTH lines anywhere in a report, prefix dropped, any case; none is []', () => {
    expect(extHealthOf('done: ok\n  EXT-HEALTH: project: Bash(objdump:*)\nother\r\next-health: model a/b: x\nEXT-HEALTH:  \n')).toEqual(
      ['project: Bash(objdump:*)', 'model a/b: x'])
    expect(extHealthOf('done: nothing to change')).toEqual([])
  })
  test('the notice names the task and lists each proposal', () => {
    expect(extHealthNotice('T11', ['project: a', 'model c/d: b']).split('\n').slice(1)).toEqual(['- project: a', '- model c/d: b'])
    expect(extHealthNotice('T11', ['x'])).toContain('‹pa› T11\'s expert proposes changes for later external coders.')
  })
})

const TASK: LoopTask = {
  id: 'T4', title: 'pure modules', agent: 'expert-opus55', coder: 'opus55', attempt: 1, kind: 'task',
  agentId: 'a1', startSha: 'abc1234', spawnedAt: 1_000, lastCompleteAt: 0, contract: null,
}
const with_ = (p: Partial<LoopState>): LoopState => ({ ...defaultLoop(), ...p })

describe('loop.json', () => {
  test('round trip keeps unknown fields', async () => {
    const s = with_({ ownerSid: 'S1', heartbeatAt: 5, state: 'running', holds: ['review', 'talk'], task: TASK,
      waitFor: { task: 'T5', file: '.run/ready', literal: 'READY', since: 7 } })
    const back = parseLoop(serializeLoop({ ...s, future: { x: 1 } } as LoopState))
    expect(back).toEqual({ ...s, future: { x: 1 } } as LoopState)
    expect(serializeLoop(s).endsWith('\n')).toBe(true)
  })

  test('tolerant: absent, broken, bad fields', async () => {
    expect(parseLoop(null)).toEqual(defaultLoop())
    expect(parseLoop('{')).toEqual(defaultLoop())
    expect(parseLoop('[1]')).toEqual(defaultLoop())
    const s = parseLoop('{"state":"flying","holds":["talk","nap",3],"task":{"title":"no id"},"resumeAt":"x","queuedEdits":[{"command":"PY tools/plan_edit.py show"},{}]}')
    expect([s.state, s.holds, s.task, s.resumeAt]).toEqual(['off', ['talk'], null, 0])
    expect(s.queuedEdits).toEqual([{ command: 'PY tools/plan_edit.py show', why: '', at: 0, caller: '' }])
    expect(parseLoop('{"task":{"id":"T2"}}').task?.attempt).toBe(1)
  })
})

describe('holds', () => {
  test('talk overlays; others go beneath it; once each', async () => {
    let s = pushHold(defaultLoop(), 'review')
    s = pushHold(s, 'talk')
    s = pushHold(s, 'window')
    s = pushHold(s, 'window')
    expect(s.holds).toEqual(['review', 'window', 'talk'])
    expect(topHold(s)).toBe('talk')
    s = popHold(s, 'talk')
    expect(topHold(s)).toBe('window')
    expect(popHold(s, 'plan')).toBe(s)
    expect(topHold(defaultLoop())).toBe(null)
  })

  test('release: names its hold; review refused while the task is open', async () => {
    const s = with_({ holds: ['review', 'talk'], task: TASK })
    expect(releaseHold(s, { hold: 'review', note: '' }, true)).toEqual({ ok: false, refused: 'mark T4 done or reopen it first' })
    const r = releaseHold(s, { hold: 'review', note: 'ok' }, false)
    expect(r.ok && r.state.holds).toEqual(['talk'])
    expect(releaseHold(s, { hold: 'question', note: '' }, false)).toEqual({ ok: false, refused: 'not held: question' })
    const t = releaseHold(s, { hold: 'talk', note: 'go' }, true)
    expect(t).toEqual({ ok: true, state: with_({ holds: ['review'], task: TASK }), note: 'go' })
  })

  test('a plan_edit is a decision in review or question', async () => {
    expect(editIsDecision(with_({ holds: ['review'] }))).toBe(true)
    expect(editIsDecision(with_({ holds: ['question', 'talk'] }))).toBe(true)
    expect(editIsDecision(with_({ holds: ['talk'] }))).toBe(false)
    expect(editIsDecision(defaultLoop())).toBe(false)
    expect(editIsDecision(with_({ holds: ['stopped', 'talk'] }))).toBe(true) // 3.30.1: the developer's stop
    expect(editIsDecision(with_({ holds: ['session'] }))).toBe(false)
  })

  test('silence ends talk only, after 15 min, unless Claude asked', async () => {
    const s = with_({ holds: ['talk'], lastDevAt: 0 })
    expect(silenceReleases(s, 15 * 60_000 - 1)).toBe(false)
    expect(silenceReleases(s, 15 * 60_000)).toBe(true)
    expect(silenceReleases({ ...s, lastAnswerAsked: true }, 99 * 60_000)).toBe(false)
    expect(silenceReleases({ ...s, talkAnswerAt: 60_000 }, 15 * 60_000)).toBe(false)
    expect(silenceReleases({ ...s, talkAnswerAt: 60_000 }, 16 * 60_000)).toBe(true)
    expect(silenceReleases({ ...s, lastAnswerAt: 60_000 }, 15 * 60_000)).toBe(true) // 3.28.1 T9b: an answer after a notice
    expect(silenceReleases(with_({ holds: ['talk', 'review'] }), 99 * 60_000)).toBe(false)
  })

  test('window resumes at resume_at', async () => {
    const s = with_({ holds: ['window'], resumeAt: 10_000 })
    expect(windowResumes(s, 9_999)).toBe(false)
    expect(windowResumes(s, 10_000)).toBe(true)
    expect(windowResumes(with_({ holds: ['window'] }), 1e12)).toBe(false)
    expect(windowResumes(with_({ resumeAt: 1 }), 2)).toBe(false)
  })
})

describe('decisions', () => {
  test('owner, nobody, or a heartbeat older than 45 s (T5d1)', async () => {
    expect(OWNER_STALE_MS).toBe(45_000)
    const s = with_({ ownerSid: 'S1', heartbeatAt: 100_000 })
    expect(ownsLoop(s, 'S1', 100_000)).toBe(true)
    expect(ownsLoop(s, 'S2', 145_000)).toBe(false)
    expect(ownsLoop(s, 'S2', 145_001)).toBe(true)
    expect(ownsLoop(defaultLoop(), 'S2', 0)).toBe(true)
  })

  test('3.33.2: by the process when both are known: a /clear keeps it, the same session in a second process is not it', async () => {
    const s = with_({ ownerSid: 'S1', heartbeatAt: 100_000, ownerProc: 'A' } as Partial<LoopState>)
    expect(ownerProcOf(s)).toBe('A')
    expect(ownerProcOf(with_({ ownerSid: 'S1' }))).toBe('')
    expect(ownsLoop(s, 'S2', 100_001, '', 'A')).toBe(true) // this process after a /clear
    expect(ownsLoop(s, 'S1', 100_001, '', 'B')).toBe(false) // the same session resumed in a second terminal
    expect(ownsLoop(s, 'S1', 145_001, '', 'B')).toBe(true) // the other gone: stale
    expect(ownsLoop(s, 'S1', 100_001, '', '')).toBe(true) // no token here: by the session, as before
    expect(ownsLoop(with_({ ownerSid: 'S1', heartbeatAt: 100_000 }), 'S2', 100_001, '', 'B')).toBe(false) // an older mod's owner
    // an older mod's owner in a desktop-app session owns nothing; taking it over runs recovery
    expect(ownsLoop(with_({ ownerSid: 'S1', heartbeatAt: 100_000 }), 'S2', 100_001, '', 'B', true)).toBe(true)
    expect(takesOver(with_({ ownerSid: 'S1', heartbeatAt: 100_000 }), 'S1', 100_001, '', 'B', true)).toBe(true)
    expect(takesOver(s, 'S1', 100_001, '', 'A')).toBe(false)
    expect(ownerLive(s, 145_000)).toBe(true)
    expect(ownerLive(s, 145_001)).toBe(false)
    expect(ownerLive(defaultLoop(), 0)).toBe(false)
  })

  test('3.33.2: the refusals: the desktop app (open in a terminal, or the two commands) and a second window', async () => {
    expect(desktopText('Z:/p', false)).toBe('**Project Architect runs in a terminal only. The Claude desktop app is not supported.**\n\n' +
      'Close this session, open a terminal and run:\n\n```\ncd "Z:/p"\nclaude\n```')
    expect(desktopText('Z:/p', true)).toContain('already open in a terminal: close this session and continue there.')
    expect(SECOND_WINDOW_TEXT).toContain('one window per project')
    expect(SECOND_WINDOW_TEXT).toContain('Close this window and continue working in that one.')
  })

  test('after a /clear: the owner is this process\'s previous session, owned at once (T13b.c4)', async () => {
    const s = with_({ ownerSid: 'S1', heartbeatAt: 100_000 })
    expect(ownsLoop(s, 'S2', 100_001, 'S1')).toBe(true)
    expect(takesOver(s, 'S2', 100_001, 'S1')).toBe(true)
    expect(ownsLoop(s, 'S2', 100_001, 'S3')).toBe(false)
    expect(ownsLoop(s, 'S2', 100_001, '')).toBe(false)
  })

  test('takeover: another owner, or a stale heartbeat under the same id; never a live one', async () => {
    const s = with_({ ownerSid: 'S1', heartbeatAt: 100_000 })
    expect(takesOver(s, 'S1', 140_000)).toBe(false)
    expect(takesOver(s, 'S1', 145_001)).toBe(true)
    expect(takesOver(s, 'S2', 140_000)).toBe(false)
    expect(takesOver(s, 'S2', 145_001)).toBe(true)
    expect(takesOver(defaultLoop(), 'S2', 0)).toBe(true)
  })

  test('a run ends: no busy child, nothing queued, 15 s quiet (T5d1)', async () => {
    expect(RUN_QUIET_MS).toBe(15_000)
    const t = { ...TASK, lastCompleteAt: 10_000, pendingContract: 'STATUS: done' }
    expect(runEnded(t, 0, 0, 25_000)).toBe(true)
    expect(runEnded(t, 0, 0, 24_999)).toBe(false)
    expect(runEnded(t, 1, 0, 1e9)).toBe(false)
    expect(runEnded(t, 0, 1, 1e9)).toBe(false)
    expect(runEnded(TASK, 0, 0, 1e9)).toBe(false)
  })

  test('done in all but name: handed back, no tool call since (a second of slack) (3.32.1)', async () => {
    expect(STALL_NOTICE_MS).toBe(30 * 60_000)
    expect([doneInName(0, 0), doneInName(1_000, 0), doneInName(1_000, 2_000), doneInName(1_000, 2_001)]).toEqual([false, true, true, false])
  })

  test('3.24 T13A: a hand-back in: no 15 s quiet; children idle after it still wait; no hand-back keeps the wait', async () => {
    const t = { ...TASK, lastCompleteAt: 10_000, pendingContract: 'STATUS: done' }
    expect(runEnded(t, 0, 0, 10_001, 0, 10_000)).toBe(true)
    expect(runEnded(t, 0, 0, 10_001)).toBe(false)
    expect(runEnded(t, 1, 0, 1e9, 0, 10_000)).toBe(false)
    expect(runEnded(t, 0, 1, 1e9, 0, 10_000)).toBe(false)
    expect(runEnded({ ...t, childIdleAt: 9_000 }, 0, 0, 10_001, 0, 10_000)).toBe(true)
    expect(runEnded({ ...t, childIdleAt: 12_000 }, 0, 0, 26_999, 0, 10_000)).toBe(false)
    expect(runEnded({ ...t, childIdleAt: 12_000 }, 0, 0, 27_000, 0, 10_000)).toBe(true)
  })

  test('a steer or a forward after the last turn.complete is queued until the next (T5d2a)', async () => {
    const t = { ...TASK, lastCompleteAt: 10_000 }
    expect(queuedTo({ ...t, forwardAt: 9_000 }, 20_000)).toBe(0)
    expect(queuedTo({ ...t, forwardAt: 11_000 }, 20_000)).toBe(1)
    expect(queuedTo({ ...t, forwardAt: 11_000, steerAt: 12_000 }, 20_000)).toBe(2)
  })

  test('a forward expires after FORWARD_TTL_MS; runEnded waits RUN_QUIET_MS after the children went idle (T5d2a.c2)', async () => {
    const t = { ...TASK, lastCompleteAt: 10_000, forwardAt: 11_000, pendingContract: 'STATUS: done' }
    expect(FORWARD_TTL_MS).toBe(300_000)
    expect(queuedTo(t, 310_999)).toBe(1)
    expect(queuedTo(t, 311_000)).toBe(0)
    expect(runEnded({ ...t, childIdleAt: 30_000 }, 0, 0, 44_999)).toBe(false)
    expect(runEnded({ ...t, childIdleAt: 30_000 }, 0, 0, 45_000)).toBe(true)
  })

  test('no STATUS yet: ended only after NO_CONTRACT_QUIET_MS since the last activity, facts updatedAt included (T11-fix)', async () => {
    expect(NO_CONTRACT_QUIET_MS).toBe(600_000)
    const t = { ...TASK, lastCompleteAt: 10_000 }
    expect(runEnded(t, 0, 0, 25_000)).toBe(false)
    expect(runEnded(t, 0, 0, 609_999)).toBe(false)
    expect(runEnded(t, 0, 0, 610_000)).toBe(true)
    expect(runEnded({ ...t, childIdleAt: 20_000 }, 0, 0, 610_000)).toBe(false)
    expect(runEnded(t, 0, 0, 610_000, 300_000)).toBe(false)
    expect(runEnded(t, 0, 0, 900_000, 300_000)).toBe(true)
  })

  test('waitSpec: <file> contains <literal>', async () => {
    expect(waitSpec('.run/ready.txt contains READY')).toEqual({ file: '.run/ready.txt', literal: 'READY' })
    expect(waitSpec('`out/a.csv` contains "rows: 9"')).toEqual({ file: 'out/a.csv', literal: 'rows: 9' })
    expect(waitSpec('REVIEW.md')).toBe(null)
  })

  test('route by STATUS; missing or unparseable is a block', async () => {
    expect(routeStatus('STATUS: done\nCOMMIT: abc1234')).toBe('done')
    expect(routeStatus('```\nSTATUS: handoff\n```')).toBe('handoff')
    expect(routeStatus('STATUS: review')).toBe('review')
    expect(routeStatus('STATUS: question\nQUESTION: which?')).toBe('question')
    expect(routeStatus('STATUS: blocked')).toBe('block')
    expect(routeStatus('STATUS: error')).toBe('block')
    expect(routeStatus('all good')).toBe('block')
    expect(routeStatus(null)).toBe('block')
  })

  test('agent for a column (3.25 T6b): none or an old expert type is pa-expert; another passes through, -5m to 1h', async () => {
    expect(agentFor('expert-opus55-5m')).toBe('pa-expert')
    expect(agentFor('expert-fable-5m')).toBe('pa-expert')
    expect(agentFor('expert-fable')).toBe('pa-expert')
    expect(agentFor(null)).toBe('pa-expert')
    expect(agentFor('-')).toBe('pa-expert')
    expect(agentFor('my-agent-5m')).toBe('my-agent')
  })

})

describe("the band's loop line (3.23 T13)", () => {
  test('the task and done/total (3.34: the statusline count), kept in loop.json; any hold; nothing when off or idle', () => {
    const s = parseLoop(serializeLoop({ ...with_({ state: 'running', task: TASK, holds: ['review', 'talk'] }), taskCount: [15, 28] } as LoopState))
    expect(taskCountIn(s)).toEqual([15, 28])
    expect(bandLine(s, '3.23')).toBe('Phase 3.23 · T4 · 15/28 · held: review, talk')
    // an older mod's loop.json: its taskPos (the row among all rows) is never shown
    const old = parseLoop(serializeLoop({ ...with_({ state: 'running', task: TASK }), taskPos: [20, 31] } as LoopState))
    expect(taskCountIn(old)).toBeNull()
    expect(bandLine(old, '3.23')).toBe('Phase 3.23 · T4')
    expect(bandLine(with_({ state: 'running', task: TASK }), '3.23')).toBe('Phase 3.23 · T4')
    expect(bandLine(with_({ state: 'off', task: TASK }), '3.23')).toBe('')
    expect(bandLine(with_({ state: 'boundary' }), '3.23')).toBe('')
  })

  test('the close step in place of the task while the chain runs, under the kept phase', () => {
    const s = { ...with_({ state: 'closing', chainStep: 'assemble' }), chainPhase: '3.23' } as LoopState
    expect(bandLine(s, '')).toBe('Phase 3.23 · close: assemble')
    expect(bandLine({ ...s, chainStep: 'archived', holds: ['question'] }, '')).toBe('Phase 3.23 · close: archived · held: question')
  })
})

describe('plan-end summaries (3.23 T13b)', () => {
  test('keepSummary keeps the contract SUMMARY by task id (a later capture replaces it); none keeps nothing', () => {
    const s0 = defaultLoop()
    expect(keepSummary(s0, TASK, 'STATUS: done\nCOMMIT: abc')).toBe(s0)
    const s1 = keepSummary(s0, TASK, 'STATUS: review\nSUMMARY: The modules are pure now.\nCOMMIT: abc')
    expect(summariesOf(s1)).toEqual({ T4: { title: 'pure modules', summary: 'The modules are pure now.' } })
    const s2 = keepSummary(s1, TASK, 'STATUS: done\nSUMMARY: The modules are pure and tested.\nCOMMIT: def')
    expect(summariesOf(s2)).toEqual({ T4: { title: 'pure modules', summary: 'The modules are pure and tested.' } })
    expect(summariesOf(parseLoop(serializeLoop(s2)))).toEqual(summariesOf(s2))
    expect(summariesOf({ ...s0, summaries: { T1: { title: 'x', summary: ' ' } } } as LoopState)).toEqual({})
  })

  test('closeNotice: one line per task, the report and the close question, release(close)', () => {
    const text = closeNotice('3.23', { T1: { title: 'add function', summary: 'The tool adds.\nIt is tested.' }, T2: { title: 'docs', summary: 'Docs say how.' } })
    expect(text).toBe('‹pa› Plan end: phase 3.23 has no task left. Each task\'s summary:\n' +
      'T1 add function: The tool adds. It is tested.\nT2 docs: Docs say how.\n' +
      ' Report the phase to the developer, then ask "Phase 3.23: every task is done. Is the milestone met: does what' +
      ' the phase built run?" with the answers "Yes, close the phase (recommended)" and "Not yet: <what is missing>",' +
      ' and wait. What is missing goes through plan_edit; on yes, call release({hold: "close", note: "<your report>"}).')
    expect(closeNotice('3.23')).toContain('No task left a summary.')
    // 3.25 T2: a generation end adds one sentence
    expect(closeNotice('3.23', {}, '3').endsWith('note: "<your report>"}). This close also ends Generation 3, so the report covers the whole generation.')).toBe(true)
    // 3.30: external coder runs since the last review add the auditor's external review; none adds nothing
    expect(closeNotice('3.40', {}, '', 4).endsWith(' 4 external coder runs finished since the last external review: once the' +
      ' close is released, start the auditor in the background with `EXTERNAL REVIEW · PHASE 3.40` and bring its proposals' +
      ' to the developer (the pa-external-agents skill, "Learning from each run").')).toBe(true)
    expect(closeNotice('3.40', {}, '', 1)).toContain(' 1 external coder run finished')
    expect(closeNotice('3.40', {}, '', 0)).toBe(closeNotice('3.40'))
  })
})

describe('the session title (3.23 T13d.c2)', () => {
  const PLAN = [
    '# Phase 3.23 — Autopilot (implements 3.2)', '', '## Tasks',
    '- T1 | done | title: a |', '- T2 | done | title: b |', '- T3 | next | title: c |', '- T4 | superseded | title: d |', '- Tx | done |', 'T5 | done |',
  ].join('\n')
  test('done/total as the status line counts them (superseded not in the total)', async () => {
    expect(planCounts(PLAN)).toEqual({ rows: 4, done: 2, total: 3 })
    expect(sessionTitle('calc', PLAN)).toBe('calc · 3.23 Autopilot · 2/3')
  })
  test('3.34: the short name, cut before its first colon, without the (implements …) tail; none: Phase <id>', async () => {
    const rows = '\n\n## Tasks\n- T1 | done | title: a |\n- T2 | next | title: b |'
    expect(sessionTitle('bfm-decomp', '# Phase 3.45 — Struct consolidation: one struct per type, merged (implements 3.4)' + rows))
      .toBe('bfm-decomp · 3.45 Struct consolidation · 1/2')
    expect(sessionTitle('calc', '# Phase 3.45 — : no short name' + rows)).toBe('calc · Phase 3.45 · 1/2')
    expect(sessionTitle('calc', '# Phase 3.45 — (implements 3.4)' + rows)).toBe('calc · Phase 3.45 · 1/2')
    const gen = ['## Phases', '- 1.1 Core | status: closed |', '- 1.2 Shell rows: the statusline shows progress | milestone: m | status: planned |'].join('\n')
    expect(sessionTitle('calc', '', gen)).toBe('calc · 1.2 Shell rows')
  })
  test('a ## Context bullet is not a task row (plan_edit TASK_RE; 3.24 T13f: the specimen showed 4/6)', async () => {
    const ctx = ['# Phase 5.2 — Keep going (implements 5)', '', '## Context',
      "- T2 transcripts (the review's evidence): `printf 'a' | calc` |", '- T3 release docs (`coder: opus55`) | anchors', '- T1x | done |',
      '## Tasks', '- T1 | done | title: a |', '- T2 | done | title: b |', '- T3 | done | title: c |', '- T4 | done | title: d |'].join('\n')
    expect(planCounts(ctx)).toEqual({ rows: 4, done: 4, total: 4 })
    expect(sessionTitle('pa3-calc', ctx)).toBe('pa3-calc · 5.2 Keep going · 4/4')
  })
  test('no open phase or no tasks: the project alone', async () => {
    expect(sessionTitle('calc', '')).toBe('calc')
    expect(sessionTitle('calc', '# Phase 3.24 — Next\n\n## Tasks\n')).toBe('calc')
  })
  test('between phases (3.23 T13d.c6a): the next phase GENERATION_PLAN.md names; at a generation end, <gen + 1>.1', async () => {
    const gen = (rows: string[]): string => ['# Generation 1', '', '## Phases', '', ...rows, '', '## Changes', '- 2.1 x | status: open |'].join('\n')
    const closed = '- 1.1 Core | milestone: m | depends: — | status: closed | phase-end: phase-ends/PhaseEnd_Phase1.1.md'
    expect(nextPhaseOf(gen([closed, '- 1.2 More | milestone: m | status: planned |']))).toBe('1.2')
    expect(sessionTitle('pa3-loop', '', gen([closed, '- 1.2 More | milestone: m | status: planned |']))).toBe('pa3-loop · 1.2 More')
    expect(sessionTitle('calc', '# Phase 1.2 — More\n\n## Tasks\n', gen([closed, '- 1.2 More: adds more | status: open |']))).toBe('calc · 1.2 More')
    expect(sessionTitle('pa3-loop', '', gen([closed]))).toBe('pa3-loop · Phase 2.1')
    expect(nextPhaseOf(gen([closed, '- 1.2 More | status: closed |']))).toBe('2.1')
    expect(sessionTitle('calc', PLAN, gen([closed]))).toBe('calc · 3.23 Autopilot · 2/3')
    expect(sessionTitle('calc', '', '')).toBe('calc')
  })
  test('the close\'s recalc sessions (3.24 T10b): phaseSids, else the loop owner, then router_session, then the router\'s own', async () => {
    expect(recalcSessions(['A', 'B'], 'O1', 'RS1', 'S1')).toEqual(['A', 'B'])
    expect(recalcSessions(undefined, 'O1', 'RS1', 'S1')).toEqual(['O1'])
    expect(recalcSessions([], '', 'RS1', 'S1')).toEqual(['RS1'])
    expect(recalcSessions('junk', '', '', 'S1')).toEqual(['S1'])
    expect(recalcSessions(null, '', '', '')).toEqual([])
    // appended once per new owner, in order; a bad list starts over
    expect(withPhaseSid(['A'], 'B')).toEqual(['A', 'B'])
    expect(withPhaseSid(['A', 'B'], 'A')).toEqual(['A', 'B'])
    expect(withPhaseSid([1, '', 'A'], '')).toEqual(['A'])
    expect(withPhaseSid(undefined, 'S1')).toEqual(['S1'])
  })
  test('the project: pa.json\'s project, else the folder\'s name', async () => {
    expect(projectName('{"mod":"on","project":"Calc"}', 'C:/w/calc')).toBe('Calc')
    expect(projectName('{"mod":"on"}', 'C:/w/calc/')).toBe('calc')
    expect(projectName(null, 'C:\\w\\calc')).toBe('calc')
  })
})

describe('quiet confirmations (3.23 T13d.c3)', () => {
  test('a confirmation that only says done is silent; a refusal or a changed outcome is sent', () => {
    for (const l of ['released: review', 'released: stopped (resumed)', 'released: generation', 'released: question',
      'released: close', 'released: talk', // 3.24 T13A: Claude's own releases, nothing refused or changed
      'queued: tools/plan_edit.py append-change "x" (it lands at the next task boundary)', 'applied: added T4 after T3', 'steered: T1']) {
      expect([l, quietReply(l)]).toEqual([l, true])
    }
    for (const l of ['refused: mark T1 done or reopen it first', 'applied: added T4 (not committed: nothing to commit)',
      'released: stopped (restarted, attempt 2)', 'released: question\n<REPLAN>', 'released: talk (the developer moved on)']) {
      expect([l, quietReply(l)]).toEqual([l, false])
    }
  })
})

describe('the update run (3.24 T6)', () => {
  const NOW = 1_800_000_000_000
  const mk = (o: Record<string, unknown>): string => JSON.stringify({ state: 'done', mode: 'update', rc: 0, at: NOW / 1000, from: { phase: '3.23', git: 'aaaaaaaaaa11' }, to: { phase: '3.24', git: 'bbbbbbbbbb22' }, ...o })
  test('markerOf: at in seconds to ms; absent, broken, unknown state or no at is null', async () => {
    const m = markerOf(mk({ at: 1_800_000_000.5 }))
    expect(m).toEqual({ state: 'done', mode: 'update', rc: 0, atMs: 1_800_000_000_500, from: { phase: '3.23', git: 'aaaaaaaaaa11' }, to: { phase: '3.24', git: 'bbbbbbbbbb22' } })
    expect(markerOf('{"state":"running","at":5}')).toEqual({ state: 'running', mode: 'update', rc: 0, atMs: 5000, from: { phase: '', git: '' }, to: { phase: '', git: '' } })
    for (const t of [null, '', '{', '[1]', '{"state":"flying","at":5}', '{"state":"done"}']) {
      expect([t, markerOf(t)]).toEqual([t, null])
    }
  })
  test('runRunning: a running marker younger than RUN_STALE_MS', async () => {
    const r = markerOf(mk({ state: 'running' }))
    expect(runRunning(r, NOW + 1000)).toBe(true)
    expect(runRunning(r, NOW + RUN_STALE_MS)).toBe(false)
    expect(runRunning(markerOf(mk({})), NOW)).toBe(false)
    expect(runRunning(null, NOW)).toBe(false)
  })
  test('runToReport: a done marker newer than updateSeenAt and recent', async () => {
    const d = markerOf(mk({}))
    expect(runToReport(d, 0, NOW + 1000)).toBe(true)
    expect(runToReport(d, NOW, NOW + 1000)).toBe(false)
    expect(runToReport(d, 0, NOW + RUN_REPORT_MS)).toBe(false)
    expect(runToReport(markerOf(mk({ state: 'running' })), 0, NOW)).toBe(false)
    expect(runToReport(null, 0, NOW)).toBe(false)
  })
  test('3.32.11 T2: shellsOf keeps the end time of a failed shell; a record without one has none', async () => {
    const got = shellsOf(JSON.stringify({ C1: [{ id: 'b1', name: 'make', at: 1, type: 'pa-coder', exit: 2, ended: 5 }, { id: 'b2', name: 'grep', at: 1, type: 'pa-coder', exit: 1 }] }))
    expect((got['C1'] as { ended?: number }[]).map(s => s.ended)).toEqual([5, undefined])
  })
  test('updateOutcome: the conflict and restart note lines only', async () => {
    expect(updateOutcome('  ! .claude/agents/x.md kept yours; upstream staged\n  restart: needed (settings)\n')).toEqual({ conflicts: true, restart: true })
    expect(updateOutcome('install ok\n  restart: not needed\n')).toEqual({ conflicts: false, restart: false })
    expect(updateOutcome('note: ! x kept yours; upstream staged later\n')).toEqual({ conflicts: false, restart: false })
    expect(updateOutcome('')).toEqual({ conflicts: false, restart: false })
  })
  test('3.35.2: updateKind: the first two numbers differ, a feature update; else a hotfix', async () => {
    expect([updateKind('3.35.1', '3.35.2'), updateKind('3.35.2', '3.36.0'), updateKind('', '3.36.0')]).toEqual(['hotfix', 'feature update', 'hotfix'])
  })

  test('updateDoneNotice: update from X to Y, unchanged, repair, failure, restart, conflicts', async () => {
    const no = { conflicts: false, restart: false }
    const up = updateDoneNotice(markerOf(mk({}))!, no, '/h/.claude/pa3', '')
    expect(up).toContain('PA3 updated from 3.23 (aaaaaaaa) to 3.24 (bbbbbbbb)')
    expect(up).toContain('/h/.claude/pa3/CHANGES.md for the entries after 3.23 up to 3.24')
    expect(up).not.toContain('restart')
    expect(up).toContain('"Project Architect 3.24, a feature update (<the titles of the feature releases\' CHANGES.md headings>), is installed.", a blank line, ' +
      'then on its own line:\n\n**To load it: /exit, then claude --continue (not /clear)**\n\n') // 3.28.2 T16
    // 3.32.11 T11: the label follows the jump: 3.30.9 to 3.32.1 crosses two feature releases; 3.32.9 to 3.32.10 is a hotfix
    const jump = updateDoneNotice(markerOf(mk({ from: { phase: '3.30.9', git: 'a' }, to: { phase: '3.32.1', git: 'b' } }))!, no, '/p', '')
    expect(jump).toContain('"Project Architect 3.32.1, a feature update (<the titles of the feature releases\' CHANGES.md headings>), is installed."')
    const fix = updateDoneNotice(markerOf(mk({ from: { phase: '3.32.9', git: 'a' }, to: { phase: '3.32.10', git: 'b' } }))!, no, '/p', '')
    expect(fix).toContain('"Project Architect 3.32.10, a hotfix (<the title of its CHANGES.md heading>), is installed."')
    const unknown = updateDoneNotice(markerOf(mk({ from: { phase: '', git: 'a' }, to: { phase: '3.32.1', git: 'b' } }))!, no, '/p', '')
    expect(unknown).toContain('"Project Architect 3.32.1, a hotfix (<the title of its CHANGES.md heading>), is installed."')
    const same = updateDoneNotice(markerOf(mk({ to: { phase: '3.23', git: 'aaaaaaaaaa11' } }))!, no, '/p', '')
    expect(same).toContain('the project stays at 3.23 (aaaaaaaa)')
    const rep = updateDoneNotice(markerOf(mk({ mode: 'repair' }))!, no, '/p', '')
    expect(rep).toContain('PA3 reinstall finished')
    expect(rep).toContain('3.24 (bbbbbbbb)')
    const bad = updateDoneNotice(markerOf(mk({ rc: 2, mode: 'repair' }))!, no, '/p', 'boom')
    expect(bad).toContain('PA3 reinstall failed (exit 2)')
    expect(bad).toContain(UPDATE_LOG)
    expect(bad).toContain('\nboom\n')
    const both = updateDoneNotice(markerOf(mk({}))!, { conflicts: true, restart: true }, '/p', '')
    expect(both).not.toContain('restart: needed') // 3.35.1: no restart asked for it (settings reload by themselves)
    expect(both).toContain(UPGRADE_MD)
    // 3.28.2 T17: a restart already loaded the new mod: the loaded line, no restart line; 3.35.1: restart: needed asks nothing
    const loaded = updateDoneNotice(markerOf(mk({}))!, { conflicts: false, restart: true, loaded: true }, '/p', '')
    expect(loaded).toContain('\n\n**PA3 updated to 3.24** (feature update): <what changed, in one plain sentence>. No action needed; work goes on.\n\n') // 3.35.2
    expect(loaded).not.toContain('To load it')
    expect(loaded).not.toContain('restart: needed')
  })
  test('modFilesKey: the sorted mod/ entries; another file or unreadable does not count', async () => {
    const a = modFilesKey('{"files":{"mod/pa/b.ts":"2","tools/x.py":"9","mod/pa/a.ts":"1"}}')
    expect(a).toBe('[["mod/pa/a.ts","1"],["mod/pa/b.ts","2"]]')
    expect(modFilesKey('{"files":{"mod/pa/a.ts":"1","tools/x.py":"8","mod/pa/b.ts":"2"}}')).toBe(a)
    expect(modFilesKey('{"files":{"mod/pa/a.ts":"1","mod/pa/b.ts":"3"}}')).not.toBe(a)
    for (const t of [null, '{', '{}', '{"files":null}']) {
      expect([t, modFilesKey(t)]).toEqual([t, ''])
    }
  })
})

describe('the first run in 3.2 (3.24 T7b)', () => {
  test('firstRunLine: pending while first_run is present and migrated is not "3.2"', async () => {
    const pa = (o: Record<string, unknown>): string => JSON.stringify({ python: 'py', ...o })
    expect(firstRunLine(pa({ first_run: { from: 'vanilla', at: '3.24' } }), '.claude-state/memory')).toBe(
      'curate: migration 3.2 -> gen 3.2 · FROM: vanilla · MEMORY: .claude-state/memory')
    expect(firstRunLine(pa({ first_run: {} }), 'm')).toBe('curate: migration 3.2 -> gen 3.2 · FROM: unknown · MEMORY: m')
    for (const t of [pa({ first_run: { from: 'pa2' }, migrated: '3.2' }), pa({ migrated: '3.2' }), pa({}), pa({ first_run: 'x' }), '{', null]) {
      expect([t, firstRunLine(t, 'm')]).toEqual([t, ''])
    }
  })

  test('the archive is gen3.2.md; the generation start and legacy lines unchanged', async () => {
    const fr = 'curate: migration 3.2 -> gen 3.2 · FROM: gen3 · MEMORY: .claude-state/memory'
    expect(curateQuestion('curate: closing gen 3 -> opening gen 4')).toBe(
      'The memory curator runs at every generation start (curate: closing gen 3 -> opening gen 4). Run it now?')
    expect(archiveOf(fr)).toBe('.claude-state/memory/gen3.2.md')
    expect(archiveOf('curate: migration -> gen legacy')).toBe('.claude-state/memory/genlegacy.md')
    expect(archiveOf('curate: closing gen 3 -> opening gen 4')).toBe('.claude-state/memory/gen3.md')
  })
})

describe('the PA3 intake (3.32 B9)', () => {
  const pa = (o: Record<string, unknown>): string => JSON.stringify(o)
  const FIRST = { first_run: { from: 'pa2', at: '3.24' } }
  test('intakeDue: from pa.json alone', async () => {
    const rows: [string | null, boolean][] = [
      [pa({ intake: 'pending' }), true], [pa({ intake: 'done' }), false], [pa({ intake: 'incomplete' }), false], [pa({}), false],
      [pa({ ...FIRST }), true], [pa({ ...FIRST, intake: 'pending' }), true], [pa({ ...FIRST, intake: 'done' }), true],
      [pa({ ...FIRST, intake: 'incomplete' }), false], [pa({ ...FIRST, migrated: '3.2' }), false],
      [pa({ ...FIRST, migrated: '3.2', intake: 'pending' }), true], ['{', false], [null, false],
    ]
    for (const [t, want] of rows) {
      expect([t, intakeDue(t)]).toEqual([t, want])
    }
  })

  test('intakeOwed: in order, from the files', async () => {
    const yes = '## Living docs <!-- x -->\n- `a.md`: a; with a\n\n## Next\n- other\n'
    const crlf = '## Living docs\r\n- `a.md`: a\r\n'
    const none = '## Living docs <!-- x -->\n- (none yet: `doc`: what it answers; when to update it)\n\n## Next\n- other\n'
    const rows: [string, string | null, boolean, string[]][] = [
      [pa(FIRST), null, false, ['memories', 'living docs', 'state page']],
      [pa({ ...FIRST, migrated: '3.2' }), none, false, ['living docs', 'state page']],
      [pa({}), '# no section\n- x\n', true, ['living docs']],
      [pa({}), yes, false, ['state page']],
      [pa({}), crlf, true, []],
      [pa(FIRST), yes, true, ['memories']],
    ]
    for (const [paText, card, page, want] of rows) {
      expect(intakeOwed({ paText, card, page })).toEqual(want as never)
    }
  })

  test('the count and the job survive loop.json; a lost one is harmless', async () => {
    expect(intakeTriesOf({} as never)).toBe(0)
    expect(intakeTriesOf({ intakeTries: 2 } as never)).toBe(2)
    expect(bgJobOf({} as never)).toBe(null)
    expect(bgJobOf({ bgJob: { steps: ['state page', 'nope'], agentId: 'A', sid: 'S', spawnedAt: 1, lastCompleteAt: 0 } } as never))
      .toEqual({ steps: ['state page'], agentId: 'A', sid: 'S', spawnedAt: 1, lastCompleteAt: 0 })
    expect(intakeCapNotice(['living docs', 'state page'])).toBe(
      '‹pa› The PA3 intake stopped after 3 tries; planning goes ahead without: living docs, state page. Tell the developer that in one line.')
  })
})

describe('the planner an approval records (3.24 T17b)', () => {
  test('the latest pa-planner the caller spawned, else the caller', async () => {
    const list = [{ id: 'L1', type: 'pa-planner', parentId: 'P1' }, { id: 'C1', type: 'coder-opus55', parentId: 'P1' }, { id: 'L2', type: 'pa-planner', parentId: 'P1' }, { id: 'L3', type: 'pa-planner', parentId: 'X' }]
    expect(plannerIdOf(list, 'P1')).toBe('L2')
    expect(plannerIdOf(list, 'Q1')).toBe('Q1')
    expect(plannerIdOf([], 'P1')).toBe('P1')
  })
})

describe('external coders (3.3 T7)', () => {
  test('externalReminder: absent, the line; coder set, remind: false, use: false or bad JSON, none', async () => {
    const line = externalReminder('{"mod":"on"}')
    expect(line.startsWith('PA3: external coders are available (OpenRouter or local models do the coding;')).toBe(true)
    expect(line.endsWith('shown once per project and not again; to have it back, run PY tools/pa_ext.py set --remind on.')).toBe(true)
    expect(externalReminder('{"mod":"on","external":{"use":true}}')).toBe(line)
    expect(externalReminder('{"external":{"coder":"deepseek"}}')).toBe('')
    expect(externalReminder('{"external":{"remind":false}}')).toBe('')
    expect(externalReminder('{"external":{"use":false}}')).toBe('')
    expect(externalReminder('{not json')).toBe('')
    expect(externalReminder(null)).toBe('')
  })

  test('setupNotice: a new status under 24 h, the line; old, already seen or bad JSON, null', async () => {
    const st = (at: number, text = 'saved: OpenRouter, deepseek.'): string => JSON.stringify({ at, ok: true, text })
    const now = 1_000_000
    expect(setupNotice(st(now - 60), null, now)).toBe('PA3: the developer ran the external-coder setup: saved: OpenRouter, ' +
      'deepseek. If it failed, explain why and the fix from the pa-external-agents skill\'s troubleshooting table. If it ' +
      'saved, load that skill, lay out the config, run PY tools/pa_ext.py check, and ask how and when they want external ' +
      'coders used in this project.')
    expect(setupNotice(st(now - 25 * 3_600), null, now)).toBe(null)
    expect(setupNotice(st(now - 60), JSON.stringify({ at: now - 60 }), now)).toBe(null)
    expect(setupNotice(st(now - 60), JSON.stringify({ at: now - 600 }), now)).not.toBe(null)
    expect(setupNotice('{bad', null, now)).toBe(null)
    expect(setupNotice(null, null, now)).toBe(null)
    expect(setupNotice(st(now - 60), '{bad', now)).not.toBe(null)
  })
})

describe('the start check (3.30.2)', () => {
  test('startCheckOffline: the start note says its fetch got no answer; still an answer for the gate', () => {
    const t = (o: Record<string, unknown>): string => JSON.stringify({ session: 'S1', at: 100, update: false, ...o })
    expect(startCheckOffline(t({ state: 'offline' }), 'S1', 100_000)).toBe(true)
    expect(startCheckOffline(t({ state: 'done' }), 'S1', 100_000)).toBe(false)
    expect(startCheckOffline(t({ state: 'offline', session: 'S0' }), 'S1', 100_000)).toBe(false)
    expect(startCheckOffline(null, 'S1', 100_000)).toBe(false)
    expect(startCheckState(t({ state: 'offline' }), 'S1', 100_000, 100_000)).toBe('done')
  })

  test('3.37.1: the check answered before an update run still counts when the mod reloads itself after it', () => {
    const t = JSON.stringify({ session: 'S1', at: 100, update: true, state: 'done' }) // answered at 100 s, the run ended at 196 s
    expect(startCheckState(t, 'S1', 197_000, 198_000)).toBe('pending') // too old by itself
    expect(startCheckState(t, 'S1', 197_000, 198_000, 196_000)).toBe('update')
    expect(startCheckState(t, 'S1', 900_000, 901_000, 196_000)).toBe('pending') // a later start of the session: its own check
    expect(startCheckState(t, 'S2', 197_000, 198_000, 196_000)).toBe('pending')
  })

  test('withoutStartNotices (3.36.15): an earlier start\'s own notice goes, every other message stays', () => {
    const start = offlineNotice('py tools/pa3_update.py')
    const check = offlineNotice('py tools/pa3_update.py', 'check')
    expect(start).toBe('‹pa› The update check at this start could not reach PA3\'s source, so no update was looked for. ' +
      'PA3 checks again every 15 minutes. Tell the developer in one line, with the command that updates PA3 by hand, to ' +
      'type in the prompt: `! py tools/pa3_update.py`.')
    expect(start.includes(START_NOTICE_MARK)).toBe(true)
    expect(check.startsWith('‹pa› The update check PA3 runs every 15 minutes could not reach')).toBe(true)
    const outbox = [
      { kind: 'other', text: `A loop prompt arrived: ${start}`, child: '', at: 1 },
      { kind: 'other', text: `A loop prompt arrived: ${check}`, child: '', at: 2 },
      { kind: 'dev', text: 'The update check at this start is what I asked about', child: '', at: 3 },
    ]
    expect(withoutStartNotices(outbox).map(m => m.at)).toEqual([2, 3])
    expect(withoutStartNotices([])).toEqual([])
  })
})

describe('the drive (3.32 B8)', () => {
  test('driveOf: only `coop` is coop; a missing key or a bad file is autopilot', () => {
    expect(driveOf('{"drive": "coop"}')).toBe('coop')
    for (const t of ['{"drive": "autopilot"}', '{"drive": "x"}', '{}', 'null', 'bad', '', null]) {
      expect(driveOf(t)).toBe('autopilot')
    }
  })
  test('withDrive: the one line changes, the rest of the file stays; a new key parses; a bad file is null', () => {
    expect(withDrive('{ "a": [1,  2],\n  "drive": "autopilot" }\n', 'coop')).toBe('{ "a": [1,  2],\n  "drive": "coop" }\n')
    expect(JSON.parse(withDrive('{"a": 1}', 'coop') ?? '')).toEqual({ a: 1, drive: 'coop' })
    expect(withDrive('bad', 'coop')).toBe(null)
    expect(withDrive('[]', 'coop')).toBe(null)
  })
  test('batchOf and the batch\'s end: its tasks and their reopened ids', () => {
    expect(batchOf(defaultLoop())).toEqual([])
    expect(batchOf({ ...defaultLoop(), batch: ['T1', 3, ''] } as never)).toEqual(['T1'])
    expect(batchDoneNotice(['T3'], { 'T3.2': { title: 'a', summary: 'b\nc' }, T4: { title: 'x', summary: 'y' } }))
      .toBe("‹pa› The batch is done (T3). Each task's summary:\nT3.2 a: b c\n Bring the results to the developer, and end with what you recommend doing next and why.")
  })
  test('3.39.3: the order a plan runs in (order.vectors.ts, shared with plan_edit.py and the status line)', () => {
    for (const [name, rows, running, want] of ORDERS) {
      expect([name, ...runOrder(rows.join('\n'), running)]).toEqual([name, ...want])
    }
  })
  test('3.39.3: ordersPlan: a task added, moved or marked, never the running one or its reopened ids', () => {
    for (const [args, want] of [
      ['add-task --title x --after T4', true], ['move T9 --after T4', true], ['move --by partner --why w T9 --before T5', true],
      ['set-status --by=partner T9 next', true], ['set-status T4 queued', false], ['move T4 --after T9', false], ['set-status T4.1 next', false],
      ['set-status T41 next', true], ['append-change x', false], ['reopen T3 --title x', false], ['move', false], ['', false],
    ] as [string, boolean][]) {
      expect([args, ordersPlan(args.split(' '), 'T4')]).toEqual([args, want])
    }
  })
  test('talkLine: coop has no line, session or talk; autopilot keeps both', () => {
    const on = { ...defaultLoop(), state: 'running' } as LoopState
    expect(talkLine(on, true)).toBe(null)
    expect(talkLine({ ...on, holds: ['session'] }, true)).toBe(null)
    expect(talkLine(on)).toContain('the queue is held')
    expect(talkLine(on, false, 'T42')).toContain('next: T42)')
    expect(talkLine({ ...on, holds: ['session'] })).toContain('the loop is waiting for you')
  })
  test('the batch release and the drive confirmation are quiet; a refusal is not', () => {
    expect(quietReply('released: batch')).toBe(true)
    expect(quietReply('drive: coop')).toBe(true)
    expect(quietReply('drive: coop (not committed: x)')).toBe(false)
  })
})

describe('3.33', () => {
  const NOW = 1_795_422_543_000
  test('stopNotice: only killed is a Ctrl+C; absent says it was not one and carries the unread report', () => {
    const killed = stopNotice('T21', 'E1', 'killed', null, NOW)
    expect(killed).toContain("T21's expert was stopped (Ctrl+C); its coder too if it had one. The task is paused until")
    const gone = stopNotice('T21', 'E1', 'absent', null, NOW)
    expect(gone).toContain("T21's expert went away without a report: E1 left Claude Code's agent list, and it was not a Ctrl+C")
    expect(gone).toContain('never as a Ctrl+C.')
    expect(gone).not.toContain('was stopped (Ctrl+C)')
    const report = { id: 'C1', at: NOW - 5 * 60_000, text: 'blocked: the disk is full', type: 'pa-coder' }
    const withReport = stopNotice('T21', 'E1', 'absent', report, NOW)
    expect(withReport).toContain('Its pa-coder C1 handed back 5 min ago, and that report never reached the expert:\nblocked: the disk is full\n')
    expect(withReport).toContain('and what the report says')
    expect(withReport).toContain('a full disk needs space first')
    expect(stopNotice('T21', 'E1', 'failed', null, NOW)).toBe("T21's expert failed: reason unknown (an error, not the developer). The task is paused; you may resume it yourself.")
    const long = stopNotice('T21', 'E1', 'absent', { ...report, text: 'x'.repeat(UNREAD_CHARS + 50) }, NOW)
    expect(long).toContain(`${'x'.repeat(UNREAD_CHARS)} …`)
    expect(stopNotice('T21', 'E1', 'absent', { ...report, at: NOW - 10_000 }, NOW)).toContain('handed back moments ago')
  })
  test('cardMergeOf: the lines to merge; none once handed or unreadable', () => {
    expect(cardMergeOf(JSON.stringify({ version: '3.33.0', card: ['- Scratch: x', ' '], claude_md: ['Drive: y'], at: 1 })))
      .toEqual({ card: ['- Scratch: x'], claudeMd: ['Drive: y'] })
    expect(cardMergeOf(JSON.stringify({ card: ['a'], handed: 2 }))).toEqual({ card: [], claudeMd: [] })
    expect(cardMergeOf(null)).toEqual({ card: [], claudeMd: [] })
    expect(cardMergeOf('{bad')).toEqual({ card: [], claudeMd: [] })
  })
  test("openPhaseOf and finishedTaskDirs: done tasks' folders only, never the running one", () => {
    const plan = '# Phase 3.45 — waves\n\n- T19 | done | title: a\n- T20 | done | title: b\n- T21 | next | title: c\n- T2 | done | title: d\n'
    expect(openPhaseOf(plan)).toBe('3.45')
    expect(openPhaseOf('no plan')).toBe('')
    expect(finishedTaskDirs(['t19', 't20', 't21', 't14_prevc2', 't2b', 'shape', 'T20x'], plan, 'T20')).toEqual(['t19', 't2b'])
    expect(finishedTaskDirs(['t19'], null, '')).toEqual([])
  })
  test("catchUpNotice and mergeNotice: the catch-up's steps, the card lines either way, the continue ask", () => {
    const none = { card: [], claudeMd: [] }
    const go = catchUpNotice(true, none)
    expect(go).toContain('run_cleanup.py --cites')
    for (const job of [go, runReviewNotice(true)]) { // 3.37.2: the steps are packaged, in no agent file
      expect(job).toContain('by the steps in templates/RUN_CLEANUP.md')
      expect(job).not.toContain('your instructions')
    }
    expect(go).toContain('cleanup({summary})')
    expect(go).toContain('call release({hold: "session"})') // 3.35: the chosen catch-up holds the loop until it ends
    expect(go).not.toContain('Merge each')
    const merge = { card: ["- Tool data: no tool reads a phase's scratch"], claudeMd: [] }
    expect(catchUpNotice(true, merge)).toContain("HOW_WE_WORK.md:\n  - Tool data: no tool reads a phase's scratch")
    const later = catchUpNotice(false, merge)
    expect(later).toContain('offered again at the next session start')
    expect(later).toContain('work goes on by itself') // 3.35: put off, nothing holds
    expect(catchUpNotice(false, none)).toContain('start. Tell them in one line; work goes on by itself.')
    expect(mergeNotice(merge)).toContain('Merge each into its file')
    expect(mergeText(none)).toBe('')
    expect(CATCH_UP_QUESTION).toContain('Catch up now?')
  })
  test('unseenMerge and mergeSeenText: a line handed once is not handed again, whatever its spacing', () => {
    const merge = { card: ['- Scratch:  a', '- Tool data: b'], claudeMd: ['Drive: c'] }
    const seen = mergeSeenOf(mergeSeenText([], { card: ['- Scratch: a'], claudeMd: [] }))
    expect(seen).toEqual(['- Scratch: a'])
    expect(unseenMerge(merge, seen)).toEqual({ card: ['- Tool data: b'], claudeMd: ['Drive: c'] })
    expect(mergeSeenOf(mergeSeenText(seen, merge))).toEqual(['- Scratch: a', '- Tool data: b', 'Drive: c'])
    expect(mergeSeenOf('{bad')).toEqual([])
  })
})

// 3.33.3 (bfm T22): coder c15 ran on after its cold expert gave the task to a fresh one, and was nobody's.
describe("a task's earlier experts", () => {
  const T22: LoopTask = { ...TASK, id: 'T22', agentId: 'E5', attempt: 5, kind: 'relaunch', formerIds: ['E3', 'E4'] }
  test('the experts: the current one, then those a respawn replaced', async () => {
    expect(expertsOf(T22)).toEqual(['E5', 'E3', 'E4'])
    expect(expertsOf({ ...T22, agentId: '' })).toEqual(['E3', 'E4'])
    expect(expertsOf(TASK)).toEqual(['a1'])
    expect(expertsOf({ ...TASK, formerIds: 'E1' as unknown as string[] })).toEqual(['a1'])
    expect(expertsOf(null)).toEqual([])
  })
  test("a child of any of them is the task's; others and no parent are not", async () => {
    expect(taskChild(T22, { parentId: 'E5' })).toBe(true)
    expect(taskChild(T22, { parentId: 'E3' })).toBe(true)
    expect(taskChild(T22, { parentId: 'P' })).toBe(false)
    expect(taskChild(T22, { parentId: '' })).toBe(false)
    expect(taskChild(T22, {})).toBe(false)
    expect(taskChild(null, { parentId: 'E5' })).toBe(false)
  })
  test('a respawn of the same task carries them, oldest first; a new task starts empty', async () => {
    expect(formerIdsOf(T22, 'T22')).toEqual(['E3', 'E4', 'E5'])
    expect(formerIdsOf(TASK, 'T4')).toEqual(['a1'])
    expect(formerIdsOf({ ...TASK, agentId: '' }, 'T4')).toEqual([])
    expect(formerIdsOf(T22, 'T23')).toEqual([])
    expect(formerIdsOf(null, 'T22')).toEqual([])
    const many = { ...T22, formerIds: Array.from({ length: MAX_FORMER + 3 }, (_, i) => `E${String(i)}x`) }
    const kept = formerIdsOf(many, 'T22')
    expect(kept.length).toBe(MAX_FORMER)
    expect(kept[kept.length - 1]).toBe('E5')
  })
  test('a hand-back to an earlier expert goes to the current one, with a line; any other as addressed', async () => {
    expect(redirectOf(T22, 'E3', 'c15')).toEqual({ to: 'E5', line:
      "‹pa› c15 was started by an earlier T22 expert (E3). You are T22's expert now, so its report comes to you:" })
    expect(redirectOf(T22, 'E5', 'c15')).toBeNull()
    expect(redirectOf(T22, 'P', 'c15')).toBeNull()
    expect(redirectOf(T22, '', 'c15')).toBeNull()
    expect(redirectOf({ ...T22, agentId: '' }, 'E3', 'c15')).toBeNull()
    expect(redirectOf(null, 'E3', 'c15')).toBeNull()
  })
  test('loop.json keeps them', async () => {
    expect(parseLoop(serializeLoop(with_({ state: 'running', task: T22 }))).task?.formerIds).toEqual(['E3', 'E4'])
  })
})

describe('the manual update command (3.33.4, GitHub #23)', () => {
  test('an interpreter path with a space is one quoted word; any other reads as before; the run is in UTF-8 mode', async () => {
    expect(manualUpdate('C:/Users/Jéan Dupont/py/python.exe')).toBe('"C:/Users/Jéan Dupont/py/python.exe" tools/pa3_update.py')
    expect(manualUpdate('C:/Py/python.exe')).toBe('C:/Py/python.exe tools/pa3_update.py')
    expect(manualUpdate('')).toBe('python tools/pa3_update.py')
    expect(UPDATE_ENV).toEqual({ PYTHONUTF8: '1' })
  })
})

describe('an expert whose run ended without a report (3.36.7, bfm T22)', () => {
  test('endedWords: the note first, then its last words; one alone; neither is empty; a repeat is said once', () => {
    expect(endedWords('Land the patch, then message me.', 'Waiting for Claude.')).toBe('Land the patch, then message me.\n\nIts last words: Waiting for Claude.')
    expect(endedWords('', ' Waiting for Claude. ')).toBe('Waiting for Claude.')
    expect(endedWords(' Land it. ', '')).toBe('Land it.')
    expect(endedWords('', '.')).toBe('')
    expect(endedWords('', '')).toBe('')
    expect(endedWords('Proof green. Land it.', 'Land it.')).toBe('Proof green. Land it.')
  })

  test('runEndedNotice: completed is an end; completed while its own background work runs is not', () => {
    expect(runEndedNotice('<task-notification>\n<task-id>E1</task-id>\n<status>completed</status>\n</task-notification>')).toBe(true)
    expect(runEndedNotice('<task-notification>\n<status>completed</status>\n<summary>Agent "x" is waiting on its own background work</summary>')).toBe(false)
    expect(runEndedNotice('<task-notification>\n<status>killed</status>\n</task-notification>')).toBe(false)
    expect(runEndedNotice('<agent-message from="E1">\ndone\n</agent-message>')).toBe(false)
  })

  test('a stop notice carries up to BLOCK_CHARS of the text (the T22 report was 1,736 characters)', () => {
    expect(BLOCK_CHARS).toBeGreaterThanOrEqual(1_736)
  })
})

describe('the usage limits (3.38.0, GitHub #33)', () => {
  const NOW = 1_800_000_000_000
  const read = (kind: string, percentUsed: number, inMs = 3_600_000): { kind: string; percentUsed: number; resetsAt: string } =>
    ({ kind, percentUsed, resetsAt: new Date(NOW + inMs).toISOString() })
  const TWO = { five: 2, week: 2, credits: false, gateway: false }

  test('usageRules: the defaults, one number for both, one limit alone, and nothing unusable', () => {
    for (const text of [null, '{', '[]', 'null', '{}', '{"usage_buffer":"9","anthropic_usage_credits":"yes"}', '{"usage_buffer":{"5h":80,"7d":-1}}']) {
      expect(usageRules(text)).toEqual(TWO)
    }
    expect(usageRules('{"usage_buffer":5}')).toEqual({ five: 5, week: 5, credits: false, gateway: false })
    expect(usageRules('{"usage_buffer":{"5h":0},"anthropic_usage_credits":true}')).toEqual({ five: 0, week: 2, credits: true, gateway: false })
  })

  test('3.39.0 (GitHub #32): gateway_limits on means no buffer and no room check; only a plain true turns it on', () => {
    expect(usageRules('{"gateway_limits":true}')).toEqual({ ...TWO, gateway: true })
    for (const v of ['"yes"', '1', 'null', 'false', '"true"']) {
      expect(usageRules(`{"gateway_limits":${v}}`).gateway).toBe(false)
    }
    const GW = usageRules('{"gateway_limits":true,"usage_buffer":10}')
    expect(limitHit([read('five_hour', 100), read('seven_day', 100, 9 * 3_600_000)], GW, { reserve: 10, paying: false }, NOW)).toBe(null)
    expect(limitHit([read('five_hour', 99)], { ...GW, gateway: false }, { reserve: 0, paying: false }, NOW)?.kind).toBe('five_hour') // off: as before
  })

  test('limitHit: each tier starts a task until 88, 93 and 96%; a running one stops at 98%; the later reset wins', () => {
    for (const [reserve, line] of [[10, 88], [5, 93], [2, 96], [0, 98]] as [number, number][]) {
      expect(limitHit([read('five_hour', line - 0.1)], TWO, { reserve, paying: false }, NOW)).toBe(null)
      expect(limitHit([read('five_hour', line)], TWO, { reserve, paying: false }, NOW)?.pct).toBe(line)
    }
    expect(limitHit([read('seven_day', 97.9)], TWO, { reserve: 10, paying: false }, NOW)).toBe(null) // the week has the buffer only
    expect(limitHit([read('five_hour', 99), read('seven_day', 98, 9 * 3_600_000)], TWO, { reserve: 0, paying: false }, NOW)?.kind).toBe('seven_day')
    expect(limitHit([read('five_hour', 99), read('seven_day', 100, 9 * 3_600_000)], TWO, { reserve: 0, paying: true }, NOW)?.kind).toBe('five_hour')
    expect(limitHit([read('seven_day', 100)], TWO, { reserve: 5, paying: true }, NOW)).toBe(null)
    expect(limitHit([read('five_hour', 100, -1), read('spend_limit', 100)], TWO, { reserve: 5, paying: false }, NOW)).toBe(null) // past its reset; not ours
    expect(limitHit([], TWO, { reserve: 5, paying: false }, NOW)).toBe(null) // an account without a 5-hour limit
  })

  test("limitDocOf: the resolver's answer; an unreadable one is Max's room and no credits", () => {
    expect(limitDocOf('{"reserve": 2.0, "can_pay": true, "read_at": 5, "limits": [{"kind": "five_hour", "pct": 9, "resets_at": 60}, {"kind": "x"}]}')).toEqual(
      { reserve: 2, canPay: true, readAt: 5_000, limits: [{ kind: 'five_hour', percentUsed: 9, resetsAt: '1970-01-01T00:01:00.000Z' }] })
    for (const text of ['', 'Traceback', '[]', 'null']) {
      expect(limitDocOf(text)).toEqual({ reserve: 5, canPay: false, readAt: 0, limits: [] })
    }
  })

  test('refusalOf: the last answer decides; a later answer that got through clears it', () => {
    const row = (o: object, text = 'x'): string => JSON.stringify({ type: 'assistant', ...o, message: { content: [{ type: 'text', text }] } })
    const quota = row({ isApiErrorMessage: true, error: 'rate_limit', quotaLimits: { rateLimitType: 'five_hour', resetsAt: 77 } })
    expect(refusalOf(`${row({})}\n${quota}\n${JSON.stringify({ type: 'user' })}\n`)).toEqual({ kind: 'five_hour', resetsAt: 77_000 })
    expect(refusalOf(`${quota}\n${row({})}`)).toBe(null)
    expect(refusalOf(row({ isApiErrorMessage: true, error: 'rate_limit' }, "You've reached your Fable limit. Run /usage-credits"))?.kind).toBe('fable')
    expect(refusalOf(row({ isApiErrorMessage: true, error: 'server_error' }, 'You reached your Fable limit'))?.kind).toBe('other')
    expect([refusalOf(null), refusalOf(''), refusalOf('{"type":"assistant"')]).toEqual([null, null, null])
  })

  test('3.39.0 (GitHub #32): a refused model and any other error are named, with whether a resume can help', () => {
    const said = "There's an issue with the selected model (claude-opus-5-6). It may not exist or you may not have access to it. Run --model to pick a different model."
    const refused = JSON.stringify({ type: 'assistant', isApiErrorMessage: true, error: 'model_not_found', message: { content: [{ type: 'text', text: said }] } })
    const ref = refusalOf(refused)
    expect(ref).toEqual({ kind: 'other', resetsAt: 0, error: 'model_not_found', text: said })
    expect(stopNotice('T3', 'E1', 'failed', null, 0, ref)).toBe(
      `T3's expert couldn't start: the API refused its model, claude-opus-5-6 ("${said}"). The task is paused; resuming won't help until the model is changed: tell the developer.`)
    expect(failedText('T3', { error: 'authentication_failed', text: 'Invalid API key' })).toContain("resuming won't help until that is fixed")
    expect(failedText('T3', { error: 'overloaded', text: 'Overloaded' })).toBe(
      'T3\'s expert stopped on an error: "Overloaded". The task is paused; you may resume it yourself once that has passed.')
    expect(failedText('T3', { error: 'server_error', text: 'x'.repeat(300) })).toContain(`${'x'.repeat(240)} …`)
    expect(failedText('T3', { error: '', text: '' })).toBe('')
    expect(stopNotice('T3', 'E1', 'failed', null, 0, null)).toContain('reason unknown')     // nothing read: as before
  })

  test('the note while paused, and what the expert is told', () => {
    const held = parseLoop(JSON.stringify({ holds: ['window'], state: 'running', resumeAt: NOW, limitHold: { kind: 'seven_day', by: 'buffer', reserve: 0 },
      task: { id: 'T7', stopped: { at: 1, status: 'limit:seven_day' } } }))
    expect(limitNote(held)).toContain('no task · T7 is paused at the weekly limit and goes on by itself Jan ')
    expect(limitNote({ ...held, task: null })).toContain('the next task waits at the weekly limit')
    expect(limitNote({ ...held, holds: [] })).toBe('')
    const text = bufferText({ kind: 'five_hour', pct: 98.44, resetsAt: NOW }, NOW)
    expect(text).toContain('98.4% of the 5-hour limit is used')
    expect(text).toContain('return `handoff`')
  })
})

describe('a finished task\'s closing report (3.40.0)', () => {
  const r = newReading('T28', 'Typing wave D', 'done\n\nT30 is too small.', 'S1', 1_000)
  test('the notice names its task through the frame, asks autopilot to decide and coop to ask; another text names none', async () => {
    const text = reportNotice(r, false)
    expect(reportTaskOf(`A loop prompt arrived: ${text}`)).toBe('T28')
    expect(reportMark(text, 5)).toEqual({ reportSent: { task: 'T28', at: 5 } })
    expect(reportMark('‹pa› T28 finished while paused', 5)).toEqual({})
    expect(text).toContain('You decide; do not ask the developer.')
    expect(text.endsWith('The closing report:\ndone\n\nT30 is too small.')).toBe(true)
    expect(text).not.toContain('Sent again')
    expect(reportNotice({ ...r, asks: 2 }, true)).toContain('Sent again')
    expect(reportNotice(r, true)).toContain('with your recommendation, and wait for their answer')
    expect(newReading('T1', '', 'x'.repeat(20_000), 'S1', 0).text.length < 12_200).toBe(true)
  })

  test('asked again: after a turn that ended without the release, a lost message, or in a new session; never given up', async () => {
    const x = { sid: 'S1', sent: { task: 'T28', at: 2_000 }, lastTurnAt: 0, running: false, helpers: false, coop: false }
    expect(reviewDue(r, { ...x, lastTurnAt: 1_500 }, 20_000)).toBe(false) // its turn has not ended
    expect(reviewDue(r, { ...x, lastTurnAt: 9_000 }, 9_000 + 4_999)).toBe(false)
    expect(reviewDue(r, { ...x, lastTurnAt: 9_000 }, 9_000 + 5_000)).toBe(true)
    expect(reviewDue({ ...r, asks: 2 }, { ...x, lastTurnAt: 9_000 }, 9_000 + 5_000)).toBe(false) // slower each time
    expect(reviewDue({ ...r, asks: 99 }, { ...x, lastTurnAt: 9_000 }, 9_000 + 1_800_000)).toBe(true)
    expect(reviewDue(r, { ...x, lastTurnAt: 9_000, helpers: true }, 9_000 + 5_000)).toBe(false) // its own helper still reads
    expect(reviewDue(r, { ...x, sent: null }, 1_000 + REVIEW_LOST_MS - 1)).toBe(false)
    expect(reviewDue(r, { ...x, sent: null }, 1_000 + REVIEW_LOST_MS)).toBe(true)
    expect(reviewDue(r, { ...x, running: true }, 1_000 + REVIEW_LOST_MS)).toBe(false) // a long review goes on
    expect(reviewDue(r, { ...x, sid: 'S2' }, 1_001)).toBe(true)
    expect(reviewDue({ ...r, asked: true }, { ...x, lastTurnAt: 9_000, coop: true }, 9_000_000)).toBe(false) // the developer has the question
    expect(reviewDue({ ...r, asked: true }, { ...x, lastTurnAt: 9_000 }, 9_000_000)).toBe(true) // autopilot asks nobody
  })

  test('the developer\'s line, and what the reviews put off or turned down', async () => {
    expect(reviewedLine('T28', 'T30 split into three\ndone: split, T48 and T49')).toBe('T28 reviewed: T30 split into three')
    const off = putOff({ T27: 'no change\n- no: resize T30, T28 decides\n', T28: 'T30 split\ndone: split\nLater: 55 sites, INBOX 3.47' })
    expect(off).toEqual(['T27 no: resize T30, T28 decides', 'T28 Later: 55 sites, INBOX 3.47'])
    expect(putOff(undefined)).toEqual([])
    expect(closeNotice('3.45', {}, '', 0, off)).toContain('T28 Later: 55 sites, INBOX 3.47')
    expect(closeNotice('3.45', {})).not.toContain('put these off')
  })
})
