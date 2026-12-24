import { describe, expect, test } from 'claude-code/testing'

import {
  addReply, ATTACH_NOTICE, applyReply, classify, clearTurn, dueMarkers, HANDBACK_WAIT_MS, handbackChild, handbackReport, hideAssistant,
  hideSpinner, hideUser, isSeedName, localAnswer, markerText, newestPartner, newPartner, nextMarker, outboxHeld, parentOf, parseMarker, partnerReport, registerTurn,
  replyKey, stepFactsOf, isPingNotice, OLD_STUB, PING_STUB, STUB, takeHandback, takeReply, drawReply, usageCtx, isPointer, lateReport, markerFacts, workingIds, handbackKey, newHandback,
  bareMessage, seedEntries, noReportHandback, loopPending, yourTurnStep, YOUR_TURN_MS, bangOf, bangText,
  nothingToFile, recordBody, filingRequest, startFiling, dropFiling, filingTurnEnded, endFiling, markOwed, todoBlock, enqueue, withImageSources,
  withSourceLines, imagesPending, IMAGE_WAIT_MS, resumeCheck, RESUME_CHECK_MS, heldBy, keptSwitch, partnerTurnEnded, switchPending,
} from './route'
import type { Entry } from './journal'
import { defaultState } from './state'
import { defaultLoop } from './loop'

describe('classify', () => {
  test('every origin kind', async () => {
    const T = 'hello'
    expect(classify({ kind: 'composer' }, T, false)).toBe('developer')
    // the router's marker is its own under any origin (submitted asUser since the T11 recheck)
    expect(classify({ kind: 'composer' }, '‹pa reply 3›', false)).toBe('own')
    expect(classify({ kind: 'plugin', name: 'pa', asUser: true } as never, '‹pa reply 3›', false)).toBe('own')
    expect(classify({ kind: 'composer' }, 'what is ‹pa reply 3› for?', false)).toBe('developer')
    expect(classify({ kind: 'bridge' }, T, false)).toBe('developer')
    expect(classify({ kind: 'sdk' }, T, true)).toBe('developer')
    expect(classify({ kind: 'sdk' }, T, false)).toBe('other')
    expect(classify({ kind: 'plugin', name: 'pa' }, markerText(1), false)).toBe('own')
    expect(classify({ kind: 'plugin', name: 'other' }, T, false)).toBe('other')
    expect(classify({ kind: 'task-notification' }, '<task-id>c1</task-id>', false)).toBe('handback')
    // 3.23 T13: an agent-message without "The report follows:" is a note (a SendMessage to main), else a hand-back.
    expect(classify({ kind: 'peer' }, '<agent-message from="c1">done</agent-message>', false)).toBe('note')
    expect(classify({ kind: 'peer-send-message' }, '<agent-message from="c1">x', false)).toBe('note')
    expect(classify({ kind: 'peer' }, '<agent-message from="c1">\nThe report follows:\n  STATUS: done\n</agent-message>', false)).toBe('handback')
    expect(classify({ kind: 'peer' }, 'no id here', false)).toBe('other')
    for (const k of ['scheduled-trigger', 'projects-relay', 'channel', 'coordinator', 'observer', 'observer-activity',
      'auto-continuation', 'unclassified', 'slack-ping']) {
      expect(classify({ kind: k }, T, true)).toBe('other')
    }
  })

  test('hand-back child ids', async () => {
    expect(handbackChild('<task-notification><task-id> a7 </task-id></task-notification>')).toBe('a7')
    expect(handbackChild('  <agent-message from="b2">x</agent-message>')).toBe('b2')
    expect(handbackChild('<task-id></task-id>')).toBe(null)
  })
})

describe('turns', () => {
  test('marker, attachment and stub kinds; answers carry text', async () => {
    expect(parseMarker(`x ${markerText(12)} y`)).toBe(12)
    let r = registerTurn(undefined, 'T1', markerText(3))
    expect(r.kinds['T1']).toEqual({ kind: 'marker', n: 3 })
    r = registerTurn({ kinds: r.kinds, attach: ['look at this'] }, 'T2', 'look at this')
    expect(r.kinds['T2']).toEqual({ kind: 'attach' })
    expect(r.attach).toEqual([])
    r = registerTurn(r, 'T3', 'look at this')
    expect(r.kinds['T3']).toEqual({ kind: 'stub' })
    expect(clearTurn(r, 'T1').kinds['T1']).toBeUndefined()
    expect(localAnswer({ kind: 'marker', n: 1 }, 'reply')).toBe('reply')
    expect(localAnswer({ kind: 'marker', n: 1 }, null)).toBe(STUB)
    expect(localAnswer({ kind: 'attach' }, null)).toBe(ATTACH_NOTICE)
    expect(localAnswer({ kind: 'stub' }, null)).toBe(STUB)
    expect([localAnswer({ kind: 'ping' }, null), PING_STUB, hideAssistant(PING_STUB)]).toEqual(['‹warmer ping›', '‹warmer ping›', true]) // 3.37.3
  })

  test('the registry stays bounded', async () => {
    let r = registerTurn(undefined, 'T0', 'x')
    for (let i = 1; i < 100; i += 1) {
      r = registerTurn(r, `T${String(i)}`, 'x')
    }
    expect(Object.keys(r.kinds).length).toBe(64)
    expect(r.kinds['T99']).toEqual({ kind: 'stub' })
  })
})

// 3.32.10 (GitHub #13): the 30 s check repeated an answered partner's message to a fresh one.
describe('resumeCheck', () => {
  const wait = { agentId: 'P', text: 'what does rule T2 do?', at: 100 }
  const base = { ...defaultState('S', 1), partner: newPartner('P', 'opus', 1), awaiting: wait }
  const late = 100 + RESUME_CHECK_MS

  test('the wait cleared or replaced while the list was read: gone, never lost', async () => {
    expect(resumeCheck(wait, null, 'completed', late)).toBe('gone')
    expect(resumeCheck(wait, { ...base, awaiting: { ...wait, at: 150 } }, 'completed', late)).toBe('gone')
    // the race: the tick read the wait, then the partner's answer cleared it while the list was read
    expect(resumeCheck(wait, applyReply(base, 1, '/r/1.md', 'P:k', late - 10, null), 'completed', late)).toBe('gone')
  })

  test('running is seen; a turn end or a reply of the partner since the send is an answer', async () => {
    expect(resumeCheck(wait, base, 'running', late)).toBe('seen')
    expect(resumeCheck(wait, { ...base, partner: { ...newPartner('P', 'opus', 1), lastTurnAt: 100 } }, 'completed', late)).toBe('answered')
    expect(resumeCheck(wait, drawReply(base, replyKey('P', 'T2 needs your decision.'), 120).state, 'completed', late)).toBe('answered')
    // another agent's reply, or the partner's from before the send, is not one
    expect(resumeCheck(wait, drawReply(base, replyKey('Q', 'done'), 120).state, 'completed', late)).toBe('lost')
    expect(resumeCheck(wait, drawReply(base, replyKey('P', 'done'), 99).state, 'completed', late)).toBe('lost')
  })

  test('no sign of the partner: wait, then lost at 30 s (after --resume the old one is gone)', async () => {
    expect(resumeCheck(wait, base, 'completed', late - 1)).toBe('wait')
    expect(resumeCheck(wait, base, undefined, late)).toBe('lost')
  })
})

describe('state transitions', () => {
  test('a reply records its marker, the usage, and lifts the hold', async () => {
    const s0 = { ...defaultState('S', 1), partner: { ...newPartner('P', 'opus', 1), pingInFlight: true }, markers: { '2': 'a' } }
    expect(nextMarker(s0)).toBe(3)
    const s = applyReply(s0, 3, '/r/3.md', 'P:k', 9, usageCtx({ input_tokens: 1, cache_read_input_tokens: 10, cache_creation_input_tokens: 100 }))
    expect(s.markers['3']).toBe('/r/3.md')
    // T8d: the marker waits for the hand-back; queued once HANDBACK_WAIT_MS passed without one
    expect(s.pendingMarkers).toEqual([])
    expect(dueMarkers(s, 9 + HANDBACK_WAIT_MS - 1)).toBe(s)
    expect(dueMarkers(s, 9 + HANDBACK_WAIT_MS).pendingMarkers).toEqual([3])
    expect([s.partner?.lastTurnAt, s.partner?.ctx, s.partner?.pingInFlight]).toEqual([9, 111, false])
    expect(outboxHeld(s0)).toBe(true)
    expect(outboxHeld(s)).toBe(false)
  })

  test('a hand-back is marked and queued; the parent comes from the record, else the list', async () => {
    const s = takeHandback(defaultState('S', 1), 'C', 'done', 5)
    expect(s.forwarded).toEqual({ C: 5 })
    expect(s.outbox).toEqual([{ kind: 'forward', text: 'Hand-back from your background agent C:\ndone', child: 'C', at: 5 }])
    expect(parentOf({ C: { parent: 'X', type: '', startedAt: 0, status: '' } }, 'C', [])).toBe('X')
    expect(parentOf({}, 'C', [{ id: 'C', parentId: 'P' }])).toBe('P')
    expect(parentOf({}, 'C', [{ id: 'C' }])).toBe(null)
  })

  test('3.32.3: a hand-back after one taken is new unless it only points or repeats the report; a child with no key takes none', async () => {
    const waiting = '<task-notification>\n<task-id>C</task-id>\n<status>completed</status>\n<result>This agent has not reported '
      + 'yet: it is waiting on its own background work and will deliver its report through SubagentHandback when that finishes.\n'
      + '</result>\n</task-notification>'
    const points = '<task-notification>\n<task-id>C</task-id>\n<result>This agent\'s report was delivered to you as a message '
      + 'from "C" (its SubagentHandback call).</result>\n</task-notification>'
    const report = '<agent-message from="C">\n[Subagent hand-back] The report follows:\n  STATUS: done\n  COMMIT: b0b9d78\n</agent-message>'
    const s = takeHandback(defaultState('S', 1), 'C', waiting, 5)
    expect(s.forwardedKey).toEqual({ C: handbackKey('C', waiting) })
    expect([newHandback(s, 'C', waiting), newHandback(s, 'C', report), newHandback(s, 'C', points)]).toEqual([false, true, false])
    const s2 = takeHandback(s, 'C', report, 9)
    expect(s2.forwarded).toEqual({ C: 9 })
    expect([newHandback(s2, 'C', report), newHandback(s2, 'C', `${report}\n`), newHandback(s2, 'C', points)]).toEqual([false, false, false])
    expect(newHandback({ ...s2, forwardedKey: {} }, 'C', waiting)).toBe(false) // taken before 3.32.3, or by a lookup: no key
    expect([handbackKey('C', points), handbackKey('C', 'done')]).toEqual(['', replyKey('C', 'done')])
  })
})

// T8d: the partner's reply rides its hand-back; the marker is the fallback.
const FRAME = '<agent-message from="P">\n[Subagent hand-back] The text below is the final report of a subagent this session '
  + 'delegated to. … The report follows:\n'
const handback = (report: string): string => `${FRAME}${report.split('\n').map(l => `  ${l}`).join('\n')}\n  \n</agent-message>`

describe('hand-back replies (T8d)', () => {
  test('handbackReport: an agent-message de-indented, a task-notification result, neither', async () => {
    const report = 'Line one.\n\n  indented code\n</agent-message> lookalike\nLast.'
    expect(handbackReport(handback(report))).toBe(report)
    const tn = '<task-notification>\n<task-id>P</task-id>\n<status>completed</status>\n<result>A <b>fact</b>.\n</result>\n</task-notification>'
    expect(handbackReport(tn)).toBe('A <b>fact</b>.')
    // 3.24 T13r: Claude Code escapes `&`, `<`, `>` in a result; undone once (a literal `&amp;` comes back as written).
    const esc = '<task-notification>\n<task-id>P</task-id>\n<result>Run `x 2&gt;&amp;1`, keep &lt;y&gt; "q", a literal &amp;amp;.</result>\n</task-notification>'
    expect(handbackReport(esc)).toBe('Run `x 2>&1`, keep <y> "q", a literal &amp;.')
    expect(handbackReport(handback('Raw 2>&1 &amp; <x>.'))).toBe('Raw 2>&1 &amp; <x>.')
    expect(handbackReport('<agent-message from="P">hi</agent-message>')).toBe(null)
    expect(handbackReport('<task-notification><task-id>P</task-id></task-notification>')).toBe(null)
    expect(handbackReport('plain')).toBe(null)
    const pointer = '<task-notification><task-id>P</task-id><result>This agent\'s report was delivered to you as a message from "P"</result></task-notification>'
    expect(handbackReport(pointer)).not.toBe(null)
    expect(partnerReport(pointer)).toBe(null)
    expect(replyKey('P', 'a  b\n')).toBe(replyKey('P', 'a b'))
    expect(replyKey('P', 'a b')).not.toBe(replyKey('Q', 'a b'))
  })

  test('the turn of a shown hand-back answers with the report; the key matches its answer', async () => {
    const report = 'A fun fact.'
    const text = handback(report)
    const key = replyKey('P', report)
    const r = registerTurn(addReply(undefined, key, 'not the text', report), 'T1', `wrapped: ${text}`)
    expect(r.kinds['T1']).toEqual({ kind: 'reply', text: report })
    expect(r.replies).toEqual([])
    expect(localAnswer({ kind: 'reply', text: report }, null)).toBe(report)
    expect(registerTurn(r, 'T2', text).kinds['T2']).toEqual({ kind: 'stub' })
  })

  test('hand-back first: shown, the answer then queues no marker; after a fallback marker: the stub', async () => {
    const s0 = { ...defaultState('S', 1), partner: newPartner('P', 'opus', 1) }
    const t = takeReply(s0, 'P:k', 10)
    expect(t.show).toBe(true)
    expect(t.state).toBe(s0) // 3.34 C6: taken, not marked; the draw marks it
    const d = drawReply(t.state, 'P:k', 10)
    expect([d.show, d.state.replies['P:k']?.via]).toEqual([true, 'handback'])
    const s1 = applyReply(d.state, 1, '/r/1.md', 'P:k', 11, null)
    expect(s1.markers).toEqual({})
    expect(dueMarkers(s1, 11 + HANDBACK_WAIT_MS).pendingMarkers).toEqual([])
    // a second delivery of the same report: the stub
    expect(takeReply(s1, 'P:k', 12).show).toBe(false)
    expect(drawReply(s1, 'P:k', 12).show).toBe(false)
    // answer first, hand-back within the wait: shown, no marker
    const w = applyReply(s0, 1, '/r/1.md', 'P:j', 20, null)
    const t2 = takeReply(w, 'P:j', 21)
    expect([t2.show, t2.state.replies['P:j']?.via]).toEqual([true, 'wait'])
    const d2 = drawReply(t2.state, 'P:j', 21)
    expect([d2.show, d2.state.replies['P:j']?.via]).toEqual([true, 'done'])
    expect(dueMarkers(d2.state, 20 + HANDBACK_WAIT_MS).pendingMarkers).toEqual([])
    // answer first, no hand-back in the wait: the marker; a late hand-back gets the stub
    const m = dueMarkers(w, 20 + HANDBACK_WAIT_MS)
    expect(m.pendingMarkers).toEqual([1])
    expect(takeReply(m, 'P:j', 20 + HANDBACK_WAIT_MS + 1).show).toBe(false)
  })

  test('3.34 C6: a turn answered before its hand-back was taken leaves the reply to the marker; a draw before it fires shows once', async () => {
    const s0 = { ...defaultState('S', 1), partner: newPartner('P', 'opus', 1) }
    // the turn ran (the stub) before turn.start's work; the late take marks nothing; Claude's turn end leaves it waiting
    const late = takeReply(s0, 'P:k', 10)
    expect(late.state).toBe(s0)
    const w = applyReply(late.state, 1, '/r/1.md', 'P:k', 11, null)
    expect(w.replies['P:k']?.via).toBe('wait')
    const m = dueMarkers(w, 11 + HANDBACK_WAIT_MS)
    expect([m.pendingMarkers, m.replies['P:k']?.via]).toEqual([[1], 'marker'])
    // drawn just after the marker was queued, before it was sent: shown once, the marker leaves the queue
    const d = drawReply(m, 'P:k', 12 + HANDBACK_WAIT_MS)
    expect([d.show, d.state.pendingMarkers, d.state.replies['P:k']?.via]).toEqual([true, [], 'done'])
    // the marker sent already (off the queue): the draw is the stub
    expect(drawReply({ ...m, pendingMarkers: [] }, 'P:k', 12 + HANDBACK_WAIT_MS).show).toBe(false)
    // a true duplicate past DUP_MS shows again
    expect(drawReply(d.state, 'P:k', 12 + HANDBACK_WAIT_MS + 60_000).show).toBe(true)
  })
})

describe('render predicates', () => {
  test('marker and hand-back rows, the stub, the waiting line', async () => {
    expect(hideUser({ kind: 'plugin', name: 'pa' })).toBe(true)
    expect(hideUser({ kind: 'task-notification' })).toBe(true)
    expect(hideUser({ kind: 'peer' })).toBe(true)
    expect(hideUser({ kind: 'composer' })).toBe(false)
    expect(hideUser({ kind: 'plugin', name: 'pa-watch' })).toBe(false)
    // 3.22 T11: the row's origin may not say plugin `pa`; its text does
    const framed = 'The pa plugin sent a message:\n‹pa reply 1›\n\nThis is how Claude Code surfaces a prompt a plugin submits'
    expect(hideUser({ kind: 'unclassified' }, framed)).toBe(true)
    expect(hideUser(undefined, framed)).toBe(true)
    expect(hideUser({ kind: 'composer' }, '<task-notification><task-id>a1</task-id></task-notification>')).toBe(true)
    expect(hideUser({ kind: 'composer' }, '<agent-message from="a1">\n[Subagent hand-back] …')).toBe(true)
    expect(hideUser({ kind: 'composer' }, 'please explain ‹pa reply› markers')).toBe(false)
    expect(hideUser({ kind: 'composer' }, 'Hello Claude')).toBe(false)
    expect(hideAssistant(` ${STUB}\n`)).toBe(true)
    expect([STUB, OLD_STUB, hideAssistant(` ${OLD_STUB}\n`)]).toEqual(['‹sent›', '[//]: #', true]) // 3.37.3: 3.37.2's rows stay hidden
    expect(hideAssistant('a reply')).toBe(false)
    expect(hideSpinner('Waiting on 1 background agent')).toBe(true)
    expect(hideSpinner(null)).toBe(false)
  })
})

// 3.22 T8g: the partner's type is `pa-claude` (`claude` at T8f); its answers carry the watcher's last-step model and effort.
describe('pa-claude', () => {
  test('the newest live pa-claude, the seed names, the step facts', async () => {
    const list = [{ id: 'A', type: 'pa-claude', status: 'running' }, { id: 'B', type: 'partner', status: 'running' },
      { id: 'C', type: 'claude-code-guide', status: 'running' }, { id: 'D', type: 'claude', status: 'running' }]
    expect(newestPartner(list, '')).toBe('A')
    expect(newestPartner(list, 'A')).toBe(undefined)
    expect(isSeedName('090010-002r-claude-answer.md')).toBe(true)
    expect(isSeedName('090010-002r-partner-answer.md')).toBe(true)
    expect(isSeedName('090010-002w-claude-thinking.md')).toBe(false)
    expect(stepFactsOf('{"model":"claude-opus-5-5","effort":"high","ctx":5,"at":1}')).toEqual({ model: 'claude-opus-5-5', effort: 'high', ctx: 5 })
    expect(stepFactsOf(null)).toEqual({ model: '', effort: '', ctx: 0 })
    expect(stepFactsOf('{"effort":3}')).toEqual({ model: '', effort: '', ctx: 0 })
  })
})

// 3.23 T8: the second-reply carrier and the seed's dedupe of a prefixed message.
describe('seed dedupe (3.23 T8)', () => {
  test('the message less its ‹pa› blocks; the seed drops its journal entry', async () => {
    const talk = '‹pa› the queue is held while you talk (T1 running; next: T2). Call release({hold: "talk"}) when done.'
    const running = '‹pa› running now: T1 Add plus\n- expert e1 (opus)\n  note: reading\n  steps: Read a.py'
    expect(bareMessage(`${talk}\n\n${running}\n\nWhat runs now?`)).toBe('What runs now?')
    expect(bareMessage('What runs now?')).toBe('What runs now?')
    expect(bareMessage(`${running}\n\nfirst\n\n‹pa› quoted later`)).toBe('first\n\n‹pa› quoted later')
    const e = (path: string, ts: string, body: string): Entry => ({ path, meta: { ts }, body } as Entry)
    const mine = e('.claude-state/journal/2026-10-08/101500-003r-dev-msg.md', '2026-10-08T10:15:00Z', 'What runs now?')
    const older = e('.claude-state/journal/2026-10-08/101000-001r-dev-msg.md', '2026-10-08T10:10:00Z', 'Hello')
    expect(seedEntries([older, mine], `${talk}\n\n${running}\n\nWhat runs now?`)).toEqual([older])
    expect(seedEntries([older, mine], 'Something else')).toEqual([mine, older])
  })
})

describe('3.24 T17h: a hand-back with no report', () => {
  test('`.` or blank is refused unless the agent answers a ping; a report never is', async () => {
    expect(noReportHandback({ message: '.' }, false)).toBe(true)
    expect(noReportHandback({ message: ' .\n' }, false)).toBe(true)
    expect(noReportHandback({ message: '' }, false)).toBe(true)
    expect(noReportHandback({}, false)).toBe(true)
    expect(noReportHandback({ message: '.' }, true)).toBe(false)
    expect(noReportHandback({ message: '1. The closer will block.' }, false)).toBe(false)
  })
})

describe('3.24 T17g: a late report, a marker\'s model and effort, the agents still at work', () => {
  test('a pointer result; the last text after a spent hand-back is the report', async () => {
    expect(isPointer('This agent\'s report was delivered to you as a message from "E1" (its SubagentHandback call).')).toBe(true)
    expect(isPointer('STATUS: done')).toBe(false)
    expect(lateReport([{ role: 'user', text: 'go' }, { role: 'assistant', text: 'STATUS: done\nSUMMARY: x', toolUses: [] }])).toBe('STATUS: done\nSUMMARY: x')
    expect(lateReport([{ role: 'assistant', text: '', toolUses: [{ name: 'SubagentHandback' }] }])).toBe(null)
    expect(lateReport([{ role: 'assistant', text: 'Handing back.', toolUses: [{ name: 'SubagentHandback' }] }, { role: 'user', text: '' }])).toBe(null)
    expect(lateReport({ deny: 'no' })).toBe(null)
    expect(lateReport([])).toBe(null)
  })

  test('a marker\'s journal entry gives the answer\'s model and effort', async () => {
    expect(markerFacts('---\nts: 2026-10-12T06:26:57Z\nmodel: claude-opus-5-5[1m]\neffort: medium\n---\n\nThe answer.')).toEqual({ model: 'claude-opus-5-5[1m]', effort: 'medium' })
    expect(markerFacts('no entry')).toEqual({ model: '', effort: '' })
  })

  test('an agent waiting on its own Agent call still works: no your-turn toast while it plans', async () => {
    const list = [{ id: 'P', status: 'idle' }, { id: 'L', status: 'waiting' }, { id: 'K', status: 'running' }, { id: 'R', status: 'completed' }]
    expect(workingIds(list)).toEqual(['L', 'K'])
    expect(workingIds(list, 'K')).toEqual(['L'])
  })

  test('3.24 T17j: a hand-back the loop has yet to act on holds the your-turn toast; its reason is named', async () => {
    const task = { id: 'T2', title: 't', agent: 'expert-opus55', coder: '', attempt: 1, kind: 'task', agentId: 'E1', startSha: '', spawnedAt: 0, lastCompleteAt: 0, contract: null }
    const l = defaultLoop()
    expect(loopPending(l)).toBe('')
    // 3.36.7: a task still running, nothing held: its expert may have just ended, unrouted (bfm T22's early toast)
    expect(loopPending({ ...l, state: 'running', task })).toBe('loop:running')
    expect(loopPending({ ...l, state: 'running', task, holds: ['stopped'] })).toBe('')
    expect(loopPending({ ...l, state: 'running', task, holds: ['talk'] })).toBe('')
    expect(loopPending({ ...l, state: 'running', task: { ...task, pendingContract: 'STATUS: review' } })).toBe('loop:handback')
    expect(loopPending({ ...l, state: 'routing', task: { ...task, contract: 'STATUS: review' } })).toBe('loop:routing')
    expect(loopPending({ ...l, state: 'routing', task: { ...task, contract: 'STATUS: review', routed: 'review' } as typeof task })).toBe('')
    expect(loopPending({ ...l, state: 'closing', chainStep: 'lint' })).toBe('loop:closing')
    expect(loopPending({ ...l, state: 'closing', chainStep: 'lint', holds: ['question'] })).toBe('')
    const y = { turnId: 'A1', at: 0, body: 'b', known: [], fired: false }
    expect(yourTurnStep(y, YOUR_TURN_MS + 1, [], 'P', '', 'loop:routing')).toEqual({ do: 'wait', why: 'loop:routing' })
    expect(yourTurnStep(y, YOUR_TURN_MS + 1, [], 'P', '', 'loop:running')).toEqual({ do: 'wait', why: 'loop:running' })
    expect(yourTurnStep(y, YOUR_TURN_MS + 1, [], 'P', 'stop', 'loop:closing')).toEqual({ do: 'drop', why: 'stop', agents: [] })
    expect(yourTurnStep(y, YOUR_TURN_MS + 1, [], 'P', '')).toEqual({ do: 'fire' })
  })
})

describe('a `!` command at the prompt (3.29.8)', () => {
  test('bangOf reads the input row and the output row; bangText gives Claude the command and the tail', () => {
    expect(bangOf('<bash-input>bash /tmp/run_cleanup.sh</bash-input>')).toEqual({ input: 'bash /tmp/run_cleanup.sh', output: null })
    expect(bangOf('<bash-stdout>done</bash-stdout><bash-stderr></bash-stderr>')).toEqual({ input: null, output: 'done' })
    expect(bangOf('<bash-stdout></bash-stdout><bash-stderr>rm: no such file</bash-stderr>')).toEqual({ input: null, output: 'rm: no such file' })
    expect(bangOf('hello')).toEqual({ input: null, output: null })
    const t = bangText('bash x.sh', 'a\nb')
    expect(t).toContain('`bash x.sh`')
    expect(t).toContain('a\nb')
    expect(t).toContain('tell them now whether it worked')
    const long = Array.from({ length: 50 }, (_, i) => String(i)).join('\n')
    expect(bangText('c', long)).toContain('(the last 40 lines)')
    expect(bangText('c', long)).not.toContain('\n9\n')
  })
})

describe('3.31 T2: the filing turn', () => {
  const iso = (h: number, m: number): string => new Date(2026, 9, 30, h, m).toISOString()

  test('nothingToFile and the record body', () => {
    for (const t of ['nothing to file', 'Nothing to file.', '  NOTHING TO FILE \n']) {
      expect(nothingToFile(t)).toBe(true)
    }
    expect(nothingToFile('nothing to file yet')).toBe(false)
    expect(nothingToFile('topic: x\nheadline: y')).toBe(false)
    expect(recordBody('nothing to file.')).toBe('(nothing to file)')
    expect(recordBody('topic: x')).toBe('topic: x')
  })

  test('the request text: the span in local time, the topic clause, the in-force ids or (none)', () => {
    const after = iso(9, 5)
    const through = iso(10, 40)
    expect(filingRequest({ after, through, topic: false, summary: '', inforce: '' })).toBe(
      '‹pa› file: the exchanges from 09:05 to 10:40 on 2026-10-30 are not filed yet.\n' +
      'Reply in the filing format, or exactly `nothing to file`. If they are not in your context, read them in ' +
      `.claude-state/journal/ (the entries after ${after}).\nIn force now (supersede or retire by id):\n(none)`)
    const r = filingRequest({ after, through, topic: true, summary: 'the alpha plan', inforce: 'R1 decision: x.\nR2 open: y.\n' })
    expect(r.split('\n')[0]).toBe('‹pa› file: the exchanges from 09:05 to 10:40 on 2026-10-30 are not filed yet; you called topic: "the alpha plan".')
    expect(r.endsWith('In force now (supersede or retire by id):\nR1 decision: x.\nR2 open: y.')).toBe(true)
    expect(filingRequest({ after, through, topic: true, summary: '', inforce: '' }).split('\n')[0]).toContain('not filed yet; you called topic.')
  })

  test('start, drop: the hold and the outbox; a stale agent id changes nothing', () => {
    const s0 = { ...defaultState('S', 1), partner: newPartner('P', 'opus', 1) }
    const s = startFiling(s0, 'P', iso(10, 40))
    expect([s.partner?.filingInFlight, s.filingThrough, outboxHeld(s)]).toEqual([true, iso(10, 40), true])
    expect(startFiling(s0, 'Q', iso(10, 40))).toBe(s0)
    const d = dropFiling(s)
    expect([d.partner?.filingInFlight, d.filingThrough, outboxHeld(d)]).toEqual([false, '', false])
  })

  test('the turn end: the hold lifted, no reply mark, the warm counts kept; a pending /model switch stays pending', () => {
    const p = { ...newPartner('P', 'opus', 1), lastTurnAt: 50, modelSwitchAt: 80 }
    const s0 = startFiling({ ...defaultState('S', 1), partner: p, warm: { ...defaultState('S', 1).warm, waitStart: 7, waitPings: 2 } }, 'P', iso(10, 40))
    const e = filingTurnEnded(s0, 100, 5000)
    expect([e.partner?.filingInFlight, e.partner?.lastTurnAt, e.partner?.ctx, e.partner?.modelSwitchAt]).toEqual([false, 100, 5000, 101])
    expect([e.warm.waitStart, e.warm.waitPings]).toEqual([7, 2])
    expect(e.replies).toEqual({})
    expect(e.filingThrough).toBe(iso(10, 40))
    const n = filingTurnEnded(startFiling({ ...defaultState('S', 1), partner: { ...p, modelSwitchAt: 0 } }, 'P', 'x'), 100, null)
    expect([n.partner?.modelSwitchAt, n.partner?.ctx]).toEqual([0, 0])
  })

  // 3.32.20: a resumed partner never takes a /model switch (Claude Code 2.1.327; a cold re-read), so every turn's end keeps
  // it pending until a fresh partner: a reply, a ping's turn; none when nothing was pending; a fresh partner has none.
  test('3.32.20: a pending /model switch outlives a reply and a ping\'s turn; only a fresh partner clears it', () => {
    const p = { ...newPartner('P', 'claude-opus-5-5', 1), lastTurnAt: 50, modelSwitchAt: 80, switchTo: 'claude-fable-5-2' }
    const r = applyReply({ ...defaultState('S', 1), partner: p }, 1, 'm.md', 'P:k', 100, 5000)
    expect([r.partner?.lastTurnAt, r.partner?.modelSwitchAt, switchPending(r.partner!)]).toEqual([100, 101, true])
    const t = partnerTurnEnded(r, 200, null)
    expect([t.partner?.modelSwitchAt, switchPending(t.partner!)]).toEqual([201, true])
    expect(keptSwitch({ ...p, modelSwitchAt: 0 }, 300)).toBe(0)
    expect(switchPending(newPartner('Q', 'claude-fable-5-2', 400))).toBe(false)
  })

  test('3.32.20: heldBy names the partner\'s busy helper from the list, else the router\'s record; \'\' when none', () => {
    const list = [{ id: 'P', status: 'idle' }, { id: 'R', status: 'completed', parentId: 'P', type: 'retriever-code' }, { id: 'L', status: 'running', parentId: 'P', type: 'pa-planner' }]
    expect(heldBy('P', {}, list)).toBe('pa-planner')
    expect(heldBy('P', { T: { parent: 'P', type: 'pa-thinker', startedAt: 1, status: 'running' } }, list.slice(0, 2))).toBe('pa-thinker')
    expect(heldBy('P', { T: { parent: 'P', type: 'pa-thinker', startedAt: 1, status: 'completed' } }, list.slice(0, 2))).toBe('')
    expect(heldBy('', {}, list)).toBe('')
  })

  test('endFiling: filed through the span, the summary dropped, the to-do kept, the hand-back key marked', () => {
    const p = { ...newPartner('P', 'opus', 1), summary: 'the alpha plan', topic: true }
    const s0 = { ...startFiling({ ...defaultState('S', 1), partner: p, filedThrough: iso(9, 5), todo: ['old'] }, 'P', iso(10, 40)) }
    const e = endFiling(s0, 100, null, 'P:k', ['land R3', 'R4 open: y'])
    expect([e.partner?.filingInFlight, e.partner?.summary, e.partner?.lastTurnAt, e.partner?.topic]).toEqual([false, '', 100, true])
    expect([e.filedThrough, e.filingThrough]).toEqual([iso(10, 40), ''])
    expect(e.todo).toEqual(['old', 'land R3', 'R4 open: y'])
    expect(e.replies['P:k']?.via).toBe('handback')
    expect(takeReply(e, 'P:k', 101).show).toBe(false)
    expect(outboxHeld(e)).toBe(false)
    // a late hand-back's filing: the turn end was taken already
    const late = endFiling({ ...s0, partner: { ...s0.partner!, filingInFlight: false, lastTurnAt: 60 } }, 200, null, '', [], false)
    expect([late.partner?.lastTurnAt, late.filedThrough, late.replies]).toEqual([60, iso(10, 40), {}])
    // no span in flight: filedThrough kept
    expect(endFiling({ ...s0, filingThrough: '' }, 100, null, '', []).filedThrough).toBe(iso(9, 5))
  })

  // 3.32.22 (#17 case 3b): no filing while a sent message waits for its visible reply; the refusal is startFiling's own.
  test('3.32.22: an owed reply refuses the filing; only a reply whose turn started after the send answers it', () => {
    const s0 = { ...defaultState('S', 1), partner: { ...newPartner('P', 'opus', 1), lastTurnAt: 50 } }
    const o = markOwed(s0, 'P', 100)
    expect(o.partner?.owedAt).toBe(100)
    expect(markOwed(o, 'Q', 200)).toBe(o)
    expect(markOwed(markOwed(o, 'P', 300), 'P', 200).partner?.owedAt).toBe(300)
    expect(startFiling(o, 'P', iso(10, 40))).toBe(o)
    // a busy turn that began before the send ends: still owed
    const early = applyReply(o, 1, 'm.md', 'P:a', 150, null, '', 90)
    expect([early.partner?.owedAt, startFiling(early, 'P', 'x')]).toEqual([100, early])
    // the reply's own turn (started at the send or later) answers it; the filing may go
    const r = applyReply(early, 2, 'n.md', 'P:b', 200, null, '', 100)
    expect(r.partner?.owedAt).toBe(0)
    expect(startFiling(r, 'P', 'x').partner?.filingInFlight).toBe(true)
    // a filing in flight refuses a second; a fresh partner owes nothing
    const f = startFiling(r, 'P', 'x')
    expect(startFiling(f, 'P', 'y')).toBe(f)
    expect([newPartner('Q', 'opus', 1).owedAt, newPartner('Q', 'opus', 1).filingStalled]).toEqual([0, false])
  })

  // 3.32.22 (#17 case 3c): a filing turn with no text is not re-sent until a text reply, filed or shown.
  test('3.32.22: a filing that ended with no text stalls the next until a text reply, filed or shown', () => {
    const s0 = startFiling({ ...defaultState('S', 1), partner: newPartner('P', 'opus', 1) }, 'P', iso(10, 40))
    const e = filingTurnEnded(s0, 100, null)
    expect([e.partner?.filingStalled, e.partner?.filingInFlight]).toEqual([true, false])
    expect(startFiling(e, 'P', 'x')).toBe(e)
    expect(partnerTurnEnded(e, 150, null).partner?.filingStalled).toBe(true) // a `.` or an empty answer
    const shown = applyReply(e, 1, 'm.md', 'P:k', 200, null)
    expect(shown.partner?.filingStalled).toBe(false)
    expect(startFiling(shown, 'P', 'x').partner?.filingInFlight).toBe(true)
    // its late hand-back filed: the stall lifts too
    expect(endFiling(e, 300, null, '', [], false).partner?.filingStalled).toBe(false)
    expect(endFiling(s0, 300, null, 'P:k', []).partner?.filingStalled).toBe(false)
  })

  test('the to-do block', () => {
    expect(todoBlock([])).toBe('')
    expect(todoBlock(['land R3', 'R4 open: y'])).toBe('‹pa› to-do (from the last filing):\n- land R3\n- R4 open: y')
  })
})

describe('3.32.4: image source lines', () => {
  const LINE = '[Image: source: C:\\pics\\a.png]'
  const WITH = (text: string): string => `${text}\n\n${LINE}`

  test('withSourceLines adds each line once', () => {
    expect(withSourceLines('look', [])).toBe('look')
    expect(withSourceLines('look', [LINE])).toBe(WITH('look'))
    expect(withSourceLines(WITH('look'), [LINE])).toBe(WITH('look'))
  })

  test('imagesPending: only a message with attachments listed waits, until its lines come or the wait ends', () => {
    expect(imagesPending(null, 1_000)).toBe(false)
    expect(imagesPending({ at: 1_000, count: 0, lines: [] }, 1_000)).toBe(false)
    expect(imagesPending({ at: 1_000, count: 1, lines: [] }, 1_000)).toBe(true)
    expect(imagesPending({ at: 1_000, count: 1, lines: [LINE] }, 1_000)).toBe(false)
    expect(imagesPending({ at: 1_000, count: 1, lines: [] }, 1_000 + IMAGE_WAIT_MS)).toBe(false)
  })

  test('withImageSources: the newest message queued at the prompt\'s time or later, never an older one', () => {
    const s = enqueue(defaultState('S1', 1), 'dev', 'one', '', 1_000)
    expect(withImageSources(s, [LINE], 1_500)).toBe(s)
    const t = enqueue(s, 'dev', 'two', '', 1_500)
    expect(withImageSources(t, [LINE], 1_500).outbox.map(m => m.text)).toEqual(['one', WITH('two')])
    expect(withImageSources(withImageSources(t, [LINE], 1_500), [LINE], 1_500).outbox.map(m => m.text)).toEqual(['one', WITH('two')])
  })
})

describe('a warmer ping\'s notice (3.37.3)', () => {
  const note = (result: string): string => `<task-notification>\n<task-id>C1</task-id>\n<result>${result}</result>\n</task-notification>`
  test('only a notice with nothing in it, moments after its agent\'s ping', () => {
    const at = 1_000_000
    for (const said of ['.', '', 'This agent has not reported yet: it is waiting on its own background work and will deliver its report']) {
      expect([isPingNotice(note(said), at, at + 5_000), isPingNotice(note(said), at, at + 300_000), isPingNotice(note(said), 0, at)]).toEqual([true, false, false])
    }
    expect(isPingNotice(note('done: the bake is green'), at, at + 5_000)).toBe(false)
    expect(isPingNotice('hello', at, at + 5_000)).toBe(false)
  })
})
