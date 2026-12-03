import { describe, expect, test } from 'claude-code/testing'

import type { RunningAgent, Shell } from '../types'
import { DIGEST_CAP, idleNow, recoveryDigest, runningNow, shellsLine, taskAgents } from './digest'

const at = 1_000
const expert: RunningAgent = {
  id: 'a1', role: 'expert', model: 'Opus 5.5', effort: 'medium', ctx: 40_000, at,
  note: 'Brief one coder for loop.ts and its tests.\nThen contract.ts.\nThen brief.ts.', steps: ['Read plan', 'Agent coder', 'Bash git log', 'Read T3.md'],
}
const coder: RunningAgent = { id: 'c1', role: 'coder', model: '', effort: '', ctx: 0, at, steps: ['Edit loop.ts'] }

describe('running now', () => {
  test('task, expert first, note ≤ 2 lines, no tool steps (3.23 T13d.c2)', async () => {
    expect(runningNow({ id: 'T4', title: 'pure modules' }, [coder, expert])).toBe([
      '‹pa› running now: T4 pure modules',
      '- expert a1 (Opus 5.5)',
      '  note: Brief one coder for loop.ts and its tests.',
      '  note: Then contract.ts.',
      '- coder c1',
    ].join('\n'))
  })

  test('no agents yet; capped near 800 chars', async () => {
    expect(runningNow({ id: 'T4', title: 'x' }, [])).toBe('‹pa› running now: T4 x')
    const many = Array.from({ length: 12 }, (_, i): RunningAgent => ({ ...expert, id: `c${String(i)}`, role: 'coder', steps: ['y'.repeat(300)] }))
    const text = runningNow({ id: 'T4', title: 'x' }, many)
    expect(text.length).toBe(DIGEST_CAP)
    expect(text.endsWith('…')).toBe(true)
  })

  test('no task runs: the last done, the next, the holds (3.24 T17p)', async () => {
    expect(idleNow({ id: 'T1', hm: '18:37' }, 'T2', ['talk'])).toBe('‹pa› running now: no task · T1 done at 18:37 · next: T2 · waiting on: talk')
    expect(idleNow(null, '', [])).toBe('‹pa› running now: no task · next: none listed')
  })

  describe('3.34.1: the shells: line', () => {
    const now = 100 * 60_000
    const sh = (id: string, minsAgo: number, o: Partial<Shell> = {}): Shell => ({ id, name: 'make', at: now - minsAgo * 60_000, type: 'pa-coder', ...o })
    test('every agent\'s running shells, oldest first: desc less "in background", else name; id and elapsed', async () => {
      expect(shellsLine({ C1: [sh('bo6gtz80d', 13, { desc: 'Run pass-1 batch md_01 via loop in background' })], C2: [sh('b2k9x1', 2)] }, now))
        .toBe('shells: Run pass-1 batch md_01 via loop (bo6gtz80d, 13m) · make (b2k9x1, 2m)')
      expect(shellsLine({ C1: [sh('b1', 5, { desc: 'bake in the background' })] }, now)).toBe('shells: bake (b1, 5m)')
    })
    test('an ended shell is left out; none running, no line', async () => {
      expect(shellsLine({ C1: [sh('b1', 5, { exit: 2 }), sh('b2', 1)] }, now)).toBe('shells: make (b2, 1m)')
      expect(shellsLine({ C1: [sh('b1', 5, { exit: 1 })] }, now)).toBe('')
      expect(shellsLine({}, now)).toBe('')
    })
    test('more than 6: +N more', async () => {
      const line = shellsLine({ C1: Array.from({ length: 9 }, (_, i) => sh(`b${String(i)}`, 20 - i)) }, now)
      expect(line.split(' · ')).toHaveLength(7)
      expect(line.endsWith('make (b5, 15m) · +3 more')).toBe(true)
    })
  })
})

describe('the running task\'s agents (T5c)', () => {
  test('the expert, then its descendants by parentId; others and bad files left out', async () => {
    const f = (o: Record<string, unknown>): string => JSON.stringify({ model: 'm', effort: '', ctx: 0, at: 0, ...o })
    const got = taskAgents('E1', [['C2', f({ parentId: 'C1' })], ['C1', f({ parentId: 'E1' })], ['X', f({ parentId: 'P' })], ['B', '{'], ['E1', f({ note: 'n' })]])
    expect(got.map(a => [a.id, a.role])).toEqual([['E1', 'expert'], ['C1', 'coder'], ['C2', 'coder']])
    expect(got[0]?.note).toBe('n')
    expect(taskAgents('E9', []).map(a => [a.id, a.role, a.model])).toEqual([['E9', 'expert', '']])
  })

  test("3.33.3: an earlier expert's descendants still at work, not its finished ones nor itself", async () => {
    const f = (o: Record<string, unknown>): string => JSON.stringify({ model: 'm', effort: '', ctx: 0, at: 0, ...o })
    const files: [string, string][] = [['E5', f({})], ['E3', f({})], ['C14', f({ parentId: 'E3' })], ['C15', f({})],
      ['R1', f({ parentId: 'C15' })], ['C16', f({ parentId: 'E5' })]]
    const parents = new Map([['C15', 'E3']])
    const live = (id: string): boolean => ['C15', 'R1'].includes(id)
    expect(taskAgents('E5', files, parents, ['E3'], live).map(a => [a.id, a.role]))
      .toEqual([['E5', 'expert'], ['C15', 'coder'], ['C16', 'coder'], ['R1', 'coder']])
    expect(taskAgents('E5', files, parents).map(a => a.id)).toEqual(['E5', 'C16'])
  })
})

describe('recovery digest (T5d1)', () => {
  const entry = (ts: string, body: string): string => `---\nts: ${ts}\nsession: S0\nagentId: E1\n---\n${body}\n`
  test('git state, then the task agents\' notes and thinking since the start, oldest first', async () => {
    const text = recoveryDigest({
      id: 'T1', attempt: 1, startSha: 'abc', since: Date.parse('2026-10-07T10:00:00Z'), status: ' M calc/add.py', log: 'd8504d0 T1.c1 add',
      entries: [
        ['2026-10-07/100502-003w-coder-note.md', entry('2026-10-07T10:05:02Z', 'Editing add.py.')],
        ['2026-10-07/100101-001w-T1-note.md', entry('2026-10-07T10:01:01Z', 'Brief one coder.')],
        ['2026-10-07/095900-000w-T1-note.md', entry('2026-10-07T09:59:00Z', 'Before the start.')],
        ['2026-10-07/100200-002w-claude-thinking.md', entry('2026-10-07T10:02:00Z', 'Claude thinks.')],
        ['2026-10-07/100300-501r-mod-hold.md', entry('2026-10-07T10:03:00Z', 'A hold.')],
      ],
    })
    expect(text.startsWith('# TASK_PROGRESS: recovery digest for T1 (attempt 1)\n')).toBe(true)
    expect(text).toContain('## git status --short\n```\n M calc/add.py\n```')
    expect(text).toContain('## git log --oneline abc..HEAD\n```\nd8504d0 T1.c1 add\n```')
    expect(text.indexOf('Brief one coder.')).toBeLessThan(text.indexOf('Editing add.py.'))
    for (const gone of ['Before the start.', 'Claude thinks.', 'A hold.']) {
      expect(text).not.toContain(gone)
    }
  })
  test('3.28.1 T12: the expert\'s reports and what it waits on; thinking kept apart, the last 10, never crowding out the notes', async () => {
    const think = Array.from({ length: 40 }, (_, i): [string, string] =>
      [`2026-10-07/11${String(i).padStart(2, '0')}00-0${String(i).padStart(2, '0')}w-coder-thinking.md`, entry('2026-10-07T11:00:00Z', `think ${String(i)}.`)])
    const text = recoveryDigest({
      id: 'T1', attempt: 2, startSha: 'abc', since: Date.parse('2026-10-07T10:00:00Z'), status: '', log: '',
      entries: [['2026-10-07/100101-001w-T1-note.md', entry('2026-10-07T10:01:01Z', 'Brief one coder.')],
        ['2026-10-07/100201-501r-T1-interim.md', entry('2026-10-07T10:02:01Z', 'question\n\nShore rule done; three targets open.')], ...think],
      waiting: ['job J1 (C1)'],
    })
    expect(text).toContain('## Waiting on\n- job J1 (C1)\n')
    expect(text).toContain('Brief one coder.')
    expect(text).toContain('Shore rule done; three targets open.')
    expect(text).toContain('think 39.')
    expect(text).toContain('think 30.')
    expect(text).not.toContain('think 29.')
  })
  test('nothing to say: (none)', async () => {
    const text = recoveryDigest({ id: 'T1', attempt: 2, startSha: '', since: 0, status: '', log: '', entries: [] })
    expect(text).toContain('## git status --short\n```\n(none)\n```')
    expect(text.trimEnd().endsWith('(none)')).toBe(true)
  })
})
