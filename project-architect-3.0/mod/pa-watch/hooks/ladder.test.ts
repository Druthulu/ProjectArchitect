// 3.24 T17b: the ladder's pure helpers (ladder.ts).
import { describe, expect, test } from 'claude-code/testing'

import { asksOther, EFFORT_PAGE, effortLine, fallbackLine, hintOf, keepRow, ladderArgv, ownChoiceLine, retrieverCap, rowKey, rowOf, spawnFields, spawnModel, stepEffort } from './ladder'
import type { LadderRow } from './ladder'

const ROW: LadderRow = { agent: 'pa-planner', managed: true, model: 'claude-opus-5-5', effort: 'max', tier: 'max20', source: 'credentials', set: false }
const SPAWN = { subagentType: 'pa-planner', fork: false }

describe('the ladder (3.24 T17b)', () => {
  test('the resolver argv, none without an interpreter or a ledger', async () => {
    expect(ladderArgv('py', 'L/pa_ledger.py', 'pa-planner', '/r')).toEqual(['py', 'L/pa_ledger.py', 'ladder-row', '--agent', 'pa-planner', '--project', '/r', '--json'])
    expect(ladderArgv('', 'L', 'a', '/r')).toBe(null)
    expect(ladderArgv('py', '', 'a', '/r')).toBe(null)
  })
  test('3.25 T6b: the `[effort <level>]` hint: its level, the description without it, the row key, the argv', async () => {
    expect(hintOf('T1 add function [effort high]')).toEqual({ level: 'high', desc: 'T1 add function' })
    expect(hintOf('Review the plan [effort deep]')).toEqual({ level: 'deep', desc: 'Review the plan' })
    expect(hintOf('T1 add function')).toEqual({ level: '', desc: 'T1 add function' })
    expect(hintOf('T1 [effort huge]')).toEqual({ level: '', desc: 'T1 [effort huge]' })
    expect([rowKey('pa-expert', 'high'), rowKey('pa-expert', '')]).toEqual(['pa-expert@high', 'pa-expert'])
    expect(ladderArgv('py', 'L', 'pa-expert', '/r', 'high')).toEqual(['py', 'L', 'ladder-row', '--agent', 'pa-expert', '--effort', 'high', '--project', '/r', '--json'])
    expect(rowOf(JSON.stringify({ ...ROW, agent: 'pa-expert@high' }), 'pa-expert@high')?.agent).toBe('pa-expert@high')
  })
  test('3.38.0: a row off Fable: read from the resolver, said once with the way back, never called their choice', async () => {
    const row = rowOf(JSON.stringify({ ...ROW, agent: 'pa-expert', model: 'claude-opus-5-6[1m]', effort: 'high', set: true, fallback: { from: 'claude-fable-5-2[1m]', until: 1_800_000_000 } }), 'pa-expert')
    expect(row?.fallback).toEqual({ from: 'claude-fable-5-2[1m]', until: 1_800_000_000 })
    const line = fallbackLine('pa-expert', row) ?? ''
    expect(line).toContain('‹pa› The Fable limit is used up, so this pa-expert runs on Opus 5.6 at high. Agents on Fable 5.2 go back to it after Jan 1')
    expect(ownChoiceLine('pa-expert', row)).toBe(null)
    expect([fallbackLine('pa-planner', ROW), fallbackLine('pa-planner', null)]).toEqual([null, null])
    expect(rowOf(JSON.stringify({ ...ROW, fallback: { from: 1 } }), 'pa-planner')).toEqual(ROW)
  })
  test('3.37.0: a level other than medium asked for an agent whose level is fixed; its line; the retrievers\' cap', async () => {
    expect([asksOther('pa-coder', 'high', 'x'), asksOther('retriever-code', 'max', 'x'), asksOther('Explore', 'low', ''), asksOther('pa-coder', undefined, 'fix it [effort high]')]).toEqual([true, true, true, true])
    expect([asksOther('pa-planner', 'xhigh', ''), asksOther('pa-thinker', undefined, 'think [effort max]'), asksOther('pa-thinker', undefined, 'think [effort deep]')]).toEqual([false, false, false])
    expect([asksOther('pa-coder', 'medium', ''), asksOther('pa-coder', undefined, 'x'), asksOther('fork', 'high', '')]).toEqual([false, false, false])
    expect(effortLine('pa-coder')).toContain("Medium effort is the appropriate effort level for Project Architect's small, well-scoped tasks, so this pa-coder runs at medium.")
    expect(effortLine('pa-coder').endsWith(EFFORT_PAGE)).toBe(true)
    expect([retrieverCap('retriever-code', 'xhigh'), retrieverCap('retriever-web', 'medium'), retrieverCap('retriever-web', undefined), retrieverCap('my-agent', 'high')]).toEqual(['medium', null, null, null])
  })
  test('a row is the last line, for the agent asked, well formed; an unknown effort is none', async () => {
    expect(rowOf(`warning\n${JSON.stringify(ROW)}\n`, 'pa-planner')).toEqual(ROW)
    expect(rowOf(JSON.stringify(ROW), 'pa-coder')).toBe(null)
    expect(rowOf(JSON.stringify({ ...ROW, managed: 'yes' }), 'pa-planner')).toBe(null)
    expect(rowOf('not json', 'pa-planner')).toBe(null)
    expect(rowOf(JSON.stringify({ ...ROW, effort: 'huge' }), 'pa-planner')?.effort).toBe('')
  })
  test('a row of another tier drops the rows kept', async () => {
    const coder = { ...ROW, agent: 'pa-coder' }
    expect(Object.keys(keepRow({ 'pa-coder': coder }, ROW))).toEqual(['pa-coder', 'pa-planner'])
    expect(keepRow({ 'pa-coder': coder }, { ...ROW, tier: 'pro' })).toEqual({ 'pa-planner': { ...ROW, tier: 'pro' } })
  })
  test('the model is set only for a managed row, never for Claude, a fork or a workflow agent', async () => {
    expect(spawnModel(ROW, SPAWN)).toBe('claude-opus-5-5')
    expect(spawnModel(null, SPAWN)).toBe(null)
    expect(spawnModel({ ...ROW, managed: false }, SPAWN)).toBe(null)
    expect(spawnModel(ROW, { ...SPAWN, fork: true })).toBe(null)
    expect(spawnModel(ROW, { ...SPAWN, workflow: { runId: 'wf_1', agentIndex: 1 } })).toBe(null)
    expect(spawnModel({ ...ROW, agent: 'pa-claude' }, { ...SPAWN, subagentType: 'pa-claude' })).toBe(null)
  })
  test('the effort is set only for a managed row, never for Claude or an unknown type', async () => {
    expect(stepEffort(ROW, 'pa-planner')).toBe('max')
    expect(stepEffort(undefined, 'pa-planner')).toBe(null)
    expect(stepEffort({ ...ROW, managed: false }, 'pa-planner')).toBe(null)
    expect(stepEffort({ ...ROW, effort: '' }, 'pa-planner')).toBe(null)
    expect(stepEffort(ROW, 'pa-claude')).toBe(null)
    expect(stepEffort(ROW, '')).toBe(null)
  })
  test('the spawn entry fields', async () => {
    const f = spawnFields({ ts: 't', session: 'S', agentId: 'P1', type: 'pa-planner', model: 'claude-opus-5-5', effort: 'max', row: ROW })
    expect(f).toEqual({ ts: 't', session: 'S', agentId: 'P1', agentType: 'pa-planner', model: 'claude-opus-5-5', effort: 'max', managed: 'yes', row_model: 'claude-opus-5-5', row_effort: 'max', tier: 'max20', source: 'credentials' })
    expect(spawnFields({ ts: 't', session: 'S', agentId: 'P1', type: 'x', model: 'm', effort: '', row: null })['managed']).toBe('unknown')
  })

  test('3.37.5: the line for a coder or expert of the project\'s own choice; none for what is recommended', () => {
    const row = (model: string, effort: LadderRow['effort'], set = true): LadderRow => ({ ...ROW, agent: 'pa-coder', model, effort, set })
    expect(ownChoiceLine('pa-coder', row('claude-fable-5-2[1m]', 'xhigh'))).toBe('‹pa› This pa-coder runs on Fable 5.2 at xhigh, as you set it. ' +
      'We recommend a 5.6 model at medium: in our tests, higher effort cost more and didn\'t write better code. Why: ' + EFFORT_PAGE)
    expect(ownChoiceLine('pa-expert', row('claude-opus-5-6[1m]', 'high'))).toContain('This pa-expert runs on Opus 5.6 at high, as you set it.')
    expect(ownChoiceLine('pa-coder', row('claude-opus-5-5', 'medium'))).toContain('Opus 5.5 at medium')
    expect(ownChoiceLine('pa-coder', row('group/astra', ''))).toContain('runs on group/astra, as you set it')
    for (const [model, effort] of [['claude-opus-5-6[1m]', 'medium'], ['claude-sonnet-5-6', 'low'], ['opus', 'medium'], ['sonnet[1m]', 'medium']] as const) {
      expect(ownChoiceLine('pa-coder', row(model, effort))).toBe(null) // Opus 5.6 at medium on Pro is what we recommend
    }
    expect([ownChoiceLine('pa-coder', row('claude-fable-5-2', 'max', false)), ownChoiceLine('pa-planner', row('claude-fable-5-2', 'max')), ownChoiceLine('pa-coder', null)])
      .toEqual([null, null, null])
  })

  test('3.37.5: `inherit` is left to the agent\'s file; `set` is read from the resolver', () => {
    const e = { subagentType: 'pa-coder', fork: false }
    expect([spawnModel({ ...ROW, model: 'inherit' }, e), spawnModel(ROW, e)]).toEqual([null, ROW.model])
    expect([rowOf(JSON.stringify({ ...ROW, set: true }), ROW.agent)?.set, rowOf(JSON.stringify({ ...ROW, set: undefined }), ROW.agent)?.set]).toEqual([true, false])
  })
})
