// 3.39.4: the running task's steps, pure parts: the plan row, the coders, the commits, the prompt and Haiku's answer.
import { describe, expect, test } from 'claude-code/testing'

import { type BandAgent } from './card'
import { type LoopTask } from './loop'
import { codersOf, NOTE_WHOLE, noSteps, parseAnswer, planRow, stepsOf, stepsPrompt, taskCommits, TEXT_MAX } from './steps'

const T = { id: 'T4', agentId: 'E2', formerIds: ['E1'] } as unknown as LoopTask
const agent = (o: Partial<BandAgent>): BandAgent => ({ id: 'C1', type: 'pa-coder', status: 'running', parentId: 'E2', description: '', since: 0, ...o })
const BUSY = new Set(['running'])

describe('the steps of the running task (3.39.4)', () => {
  test('the plan row, with the lines indented under it; T4 is not T40; no row is empty', async () => {
    const plan = '# Phase 1\n- T40 | next | title: b\n- T4 | next | title: a\n  verify: make\n- T5 | queued | title: c\n'
    expect(planRow(plan, 'T4')).toBe('- T4 | next | title: a\n  verify: make')
    expect(planRow(plan.replace(/\n/g, '\r\n'), 'T5')).toBe('- T5 | queued | title: c')
    expect(planRow(plan, 'PHASE-END')).toBe('')
  })

  test("the task's coders under any of its experts, titles without their id, external ones; no one else's helpers", async () => {
    const got = codersOf(T, [
      agent({ id: 'C1', description: 'T4.c1 land batch 1', status: 'completed', parentId: 'E1' }),
      agent({ id: 'C2', description: 'T4.c2: menu group' }),
      agent({ id: 'R1', type: 'retriever-code', description: 'find callers' }),
      agent({ id: 'X1', parentId: 'P1', description: 'small fix' }),
    ], ['c3'], BUSY)
    expect(got).toEqual([
      { id: 'C1', title: 'land batch 1', working: false }, { id: 'C2', title: 'menu group', working: true },
      { id: 'ext:c3', title: 'external coder c3', working: true },
    ])
  })

  test("the task's own commits, oldest first", async () => {
    expect(taskCommits('T4: banked\nT40.c1: other\nT4.c2: menu group in\nchore: x\n', 'T4')).toEqual(['T4.c2: menu group in', 'T4: banked'])
  })

  test('the first look says so; the next one carries the last answer; a long note sends its new lines only', async () => {
    const base = { goal: '- T4 | next | title: a', coders: ['menu group'], note: '', before: '', commits: [] }
    const first = stepsPrompt({ ...base, last: noSteps('T4') })
    expect(first).toContain('none, this is the first look')
    expect(first).toContain('(no note yet, the task has just started)')
    expect(first).toContain('# CODERS WORKING NOW\n- menu group')
    expect(first).toContain('when an older NOTE says the task is paused, waiting or not started, that is over') // 3.39.5
    const last = { ...noSteps('T4'), done: ['Measure'], left: ['Merge', 'Final checks'], text: 'Merging', at: 5 }
    const old = `${'an old line of the note\n'.repeat(NOTE_WHOLE / 20)}`
    const next = stepsPrompt({ ...base, last, note: `${old}a new line\n`, before: old, commits: ['T4.c2: in'] })
    expect(next).toContain('{"done":["Measure"],"left":["Merge","Final checks"],"text":"Merging"}')
    expect(next).toContain('# NOTE (only the lines that are new since your last look)\na new line')
    expect(next).not.toContain('an old line of the note')
    expect(next).toContain('- T4.c2: in')
    expect(stepsPrompt({ ...base, last, note: 'short note', before: 'short note' })).toContain('# NOTE\nshort note')
  })

  test("Haiku's answer: fenced or bare; a long line is cut between words; anything else keeps the last one (null)", async () => {
    const a = { done: ['Measure', ' '], left: ['Merge', 'Final checks'], text: 'Merging  the\nmenu code' }
    expect(parseAnswer(`\`\`\`json\n${JSON.stringify(a)}\n\`\`\``)).toEqual({ done: ['Measure'], left: ['Merge', 'Final checks'], text: 'Merging the menu code' })
    const long = parseAnswer(JSON.stringify({ ...a, text: 'several words '.repeat(20) }))?.text ?? ''
    expect(long.length <= TEXT_MAX && long.endsWith('…') && !long.includes(' …')).toBe(true)
    for (const bad of ['', 'sorry', '{"done": [], "left": [], "text": "x"}', '{"done": [], "left": ["a"], "text": ""}', '{"done": 3, "left": ["a"], "text": "x"}']) {
      expect(parseAnswer(bad)).toBe(null)
    }
  })

  test('steps.json reads back; a broken or foreign file is none', async () => {
    const s = { v: 1 as const, task: 'T4', coders: ['C1'], done: ['Measure'], left: ['Merge'], text: 'Merging', at: 7 }
    expect(stepsOf(JSON.stringify(s))).toEqual(s)
    expect([stepsOf(null), stepsOf('{'), stepsOf('{"task": "T4"}')]).toEqual([null, null, null])
  })
})
