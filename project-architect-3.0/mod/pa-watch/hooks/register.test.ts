// Hook tests of the watcher's activation through the kit's engine `$`. Tests have no fs: the test answers fs.* from a
// map with its own hooks. The kit hands hooks resolved host paths (`Z:\r\...` on Windows); the map keys are `/r/...`.
// The router plugin `pa` is not loaded here: pa-watch depends on it only through files.
import { describe, expect, mock, test } from 'claude-code/testing'
import type { Engine, On } from 'claude-code'

import { tailOf, trimCut } from './trim'

const ROOT = '/r'
const ON = '{"mod":"on","warmer":"off","upgrade":"ask"}'
const norm = (p: string): string => p.replace(/\\/g, '/').replace(/^[A-Za-z]:/, '')

type Row = { id: string; description: string; type: string; status: 'running'; parentId?: string }
const PARTNER: Row[] = [{ id: 'A1', description: 'p', type: 'pa-claude', status: 'running' }]
// 3.33: a full disk for the test that needs one: a write whose path it matches is denied (ENOSPC)
let diskFull: ((path: string) => boolean) | null = null

function world(on: On, files: Record<string, string>, env: Record<string, string>, list: Row[] = PARTNER, denyRegister: boolean | string = false): Map<string, string> {
  const m = new Map(Object.entries(files))
  mock.env(on, env)
  on('session.root', async () => ({ value: ROOT }))
  on('session.id', async () => ({ value: 'S1' }))
  on('session.version', async () => ({ value: { version: '2.1.355', base: '2.1.355' } }))
  on('fs.read', async ($, e) => {
    const t = m.get(norm(e.path))
    return t === undefined ? { deny: `ENOENT ${norm(e.path)}` } : { value: t }
  })
  on('fs.write', async ($, e) => {
    if (diskFull !== null && diskFull(norm(e.path))) {
      m.set(norm(e.path), '') // created, then the write fails: left empty, as on a full disk
      return { deny: 'ENOSPC: no space left on device' }
    }
    m.set(norm(e.path), e.text)
    return { value: undefined }
  })
  on('session.start', async () => ({ cwd: ROOT }))
  on('tool.register', async ($, e) => (denyRegister !== false
    ? { deny: typeof denyRegister === 'string' ? denyRegister : 'EACCES tool.register' }
    : { value: { tool: `mcp__pa-watch__${e.name}` } }))
  on('agent.list', async () => ({ value: list }))
  return m
}

const START = { cwd: ROOT, surface: null, isInteractive: false } as const

function activation(m: Map<string, string>): { decision: { active: boolean } } | null {
  for (const [p, t] of m) {
    if (p.startsWith(`${ROOT}/.run/mod/S1/debug/`) && p.endsWith('-watch.activation.json')) {
      return JSON.parse(t) as { decision: { active: boolean } }
    }
  }
  return null
}

describe('watcher wiring', () => {
  test('inactive without pa.json: no debug file (3.24 T8: an inert session writes nothing)', async ($, on) => {
    mock.clock(on)
    const m = world(on, {}, { PA_MOD_DEBUG: '1' })
    await $.session.start(START)
    expect(activation(m)).toBe(null)
    expect([...m.keys()].some(p => p.startsWith(`${ROOT}/.run/`))).toBe(false)
  })

  test('active with mod: on', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, { PA_MOD_DEBUG: '1' })
    await $.session.start(START)
    expect(activation(m)).toEqual(expect.objectContaining({ decision: { active: true, reason: 'pa.json mod: on' } }))
  })

  test('no debug log without PA_MOD_DEBUG', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {})
    await $.session.start(START)
    expect(activation(m)).toBe(null)
  })
})

const inbox = (m: Map<string, string>): [string, string][] => [...m].filter(([p]) => p.startsWith(`${ROOT}/.run/mod/S1/inbox/`))

describe('watcher tools and thinking', () => {
  test('a plan call writes one request in the router\'s format and returns a string', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {})
    await $.session.start(START)
    const r = await $.tool.call({ tool: 'mcp__pa-watch__plan', path: 'plan.md', title: 'T', agentId: 'A1' } as never)
    const files = inbox(m)
    expect(files.length).toBe(1)
    const [path, text] = files[0] ?? ['', '']
    const name = path.slice(path.lastIndexOf('/') + 1)
    expect(name).toMatch(/^\d+-\d+-plan\.json$/)
    const id = name.slice(0, -'.json'.length)
    expect(JSON.parse(text)).toEqual({ id, kind: 'plan', caller: 'A1', input: { path: 'plan.md', title: 'T' }, at: expect.any(Number) })
    expect(r.result).toBe(`queued plan ${id}; the answer arrives later as a message — end your turn now`)
  })

  test('3.34.1: a release names the holds loop.json still lists after it (bfm: `talk` missed on a resume)', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON, [`${ROOT}/.run/mod/loop.json`]: '{"holds":["question","talk"]}' }, {})
    await $.session.start(START)
    const r = await $.tool.call({ tool: 'mcp__pa-watch__release', hold: 'question', note: 'go on', agentId: 'A1' } as never)
    expect(inbox(m).length).toBe(1)
    expect(String(r.result)).toContain('; holds left after it: talk; ')
    m.set(`${ROOT}/.run/mod/loop.json`, '{"holds":["talk"]}')
    const r2 = await $.tool.call({ tool: 'mcp__pa-watch__release', hold: 'talk', agentId: 'A1' } as never)
    expect(String(r2.result)).toContain('; no hold is left after it; ')
  })

  test('bad input writes nothing', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {})
    await $.session.start(START)
    const r = await $.tool.call({ tool: 'mcp__pa-watch__ask', question: 'q?', options: ['only'], agentId: 'A1' } as never)
    expect(r.result).toBe('error: options must be 2-4 strings')
    expect(inbox(m).length).toBe(0)
  })

  test('3.33: a thinking entry a full disk left empty is written again at the next step', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {})
    let n = 0
    on('turn.step', async function* ($, e) {
      n += 1
      yield { kind: 'thinking', index: 0, text: `Step ${String(n)}.` } as const
      return { turnId: e.turnId, index: e.index, answer: 'ok', toolUses: [], stopReason: 'end_turn', usage: null }
    })
    await $.session.start(START)
    const run = async (i: number): Promise<void> => {
      const s = $.turn.step({ turnId: 'U1', index: i, model: 'claude-opus-5-5', effort: 'medium', messageCount: 1, agentId: 'A1' })
      for await (const _ of s) { /* drain */ }
      await s.result
    }
    const journal = (): [string, string][] => [...m].filter(([p]) => p.includes('/.claude-state/journal/'))
    diskFull = p => p.includes('/.claude-state/journal/')
    try {
      await run(0)
    } finally {
      diskFull = null
    }
    expect(journal().map(([, t]) => t)).toEqual([''])
    await run(1)
    const texts = journal().map(([, t]) => t)
    expect(texts).toHaveLength(2)
    expect(texts.every(t => t.endsWith('---\nStep 1.\n') || t.endsWith('---\nStep 2.\n'))).toBe(true)
    expect(texts.some(t => t.endsWith('---\nStep 1.\n'))).toBe(true)
  })

  test('turn.step passes chunks through and writes one thinking entry', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {})
    const chunks = [
      { kind: 'thinking', index: 0, text: 'Weighing ' },
      { kind: 'thinking', index: 0, text: 'the plan.' },
      { kind: 'text', index: 1, text: 'ok' },
    ] as const
    on('turn.step', async function* ($, e) {
      for (const c of chunks) {
        yield c
      }
      return { turnId: e.turnId, index: e.index, answer: 'ok', toolUses: [], stopReason: 'end_turn', usage: null }
    })
    await $.session.start(START)
    const s = $.turn.step({ turnId: 'U1', index: 0, model: 'claude-opus-5-5', effort: 'medium', messageCount: 1, agentId: 'A1' })
    const seen: unknown[] = []
    for await (const c of s) {
      seen.push(c)
    }
    await s.result
    expect(seen).toEqual([...chunks])
    const entries = [...m].filter(([p]) => p.includes('/.claude-state/journal/'))
    expect(entries.length).toBe(1)
    const [path, text] = entries[0] ?? ['', '']
    expect(path).toMatch(/\/\.claude-state\/journal\/\d{4}-\d{2}-\d{2}\/\d{6}-\d{3}w-claude-thinking\.md$/)
    expect(text).toContain('agentId: A1')
    expect(text).toContain('turnId: U1')
    expect(text).toContain('effort: medium')
    expect(text.endsWith('---\nWeighing the plan.\n')).toBe(true)
    const f = JSON.parse(m.get(`${ROOT}/.run/mod/S1/agents/A1.json`) ?? '{}') as Record<string, unknown>
    expect([f['model'], f['effort']]).toEqual(['claude-opus-5-5', 'medium']) // 3.22 T8f: the router stamps these
  })
})

function screen(on: On): { logs: string[]; status: (string | undefined)[] } {
  const out = { logs: [] as string[], status: [] as (string | undefined)[] }
  on('ui.log', async ($, e) => {
    out.logs.push(e.text)
    return { value: undefined }
  })
  on('ui.status', async ($, e) => {
    out.status.push(e.text)
    return { value: undefined }
  })
  on('tool.call', { tool: 'Bash' }, async () => ({ result: 'clean' }))
  return out
}

const PA_PY = '{"mod":"on","python":"C:/py/python.exe"}'

/** Answers every step with `answer` (a turn's end) from beneath the plugins; registered before the first `$` call. */
function stepAnswers(on: On, answer: string): void {
  on('turn.step', async function* ($, e) {
    yield { kind: 'text', index: 0, text: answer } as const
    return {
      turnId: e.turnId, index: e.index, answer, toolUses: [], stopReason: 'end_turn',
      usage: { input_tokens: 10, output_tokens: 20, cache_read_input_tokens: 50_000, cache_creation_input_tokens: 1000, model: 'claude-opus-5-5' },
    }
  })
}

async function step($: Engine): Promise<void> {
  const s = $.turn.step({ turnId: 'U1', index: 0, model: 'claude-opus-5-5', effort: 'medium', messageCount: 1, agentId: 'A1' })
  for await (const c of s) {
    void c
  }
  await s.result
}

describe('no transcript lines (3.23 T13d.c3); no usage line (3.24 T13C)', () => {
  test('a tool call logs nothing', async ($, on) => {
    mock.clock(on)
    world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {})
    const out = screen(on)
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'git status', agentId: 'A1' } as never)
    expect(out.logs).toEqual([])
  })

  // 3.24 T13C: the usage line is gone: no status line, no prices run; the facts file still carries the step's ctx.
  test('a step ending the turn logs nothing and sets no status; the facts keep ctx', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: PA_PY }, { USERPROFILE: 'C:\\Users\\u' })
    const out = screen(on)
    const runs: (readonly string[])[] = []
    on('process.run', async ($, e) => {
      runs.push(e.argv)
      return { value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    })
    stepAnswers(on, 'Tree is clean.')
    await $.session.start(START)
    await step($)
    expect(runs).toEqual([])
    expect(out.logs).toEqual([])
    expect(out.status).toEqual([])
    const f = JSON.parse(m.get(`${ROOT}/.run/mod/S1/agents/A1.json`) ?? '{}') as Record<string, unknown>
    expect(f['ctx']).toBe(51_010)
  })

  test('a ping turn draws nothing', async ($, on) => {
    mock.clock(on)
    world(on, { [`${ROOT}/.claude/pa.json`]: PA_PY }, { HOME: '/home/u' })
    const out = screen(on)
    stepAnswers(on, '.')
    await $.session.start(START)
    await step($)
    expect(out.logs).toEqual([])
    expect(out.status).toEqual([])
  })
})

/**
 * Step 0 says `text` and hands back `message` (a SubagentHandback call); step 1 of the same turn ends with text. The
 * hand-back call itself is answered beneath the plugins.
 */
function stepHandsBack(on: On, text: string, message: string): void {
  const input = { message }
  on('turn.step', async function* ($, e) {
    if (e.index === 0) {
      yield { kind: 'text', index: 0, text } as const
      yield { kind: 'tool', index: 1, id: 'tu1', name: 'SubagentHandback' } as const
      return { turnId: e.turnId, index: 0, answer: text, toolUses: [{ name: 'SubagentHandback', input }], stopReason: 'tool_use', usage: null } as never
    }
    yield { kind: 'text', index: 0, text: 'Also this.' } as const
    return { turnId: e.turnId, index: e.index, answer: 'Also this.', toolUses: [], stopReason: 'end_turn', usage: null }
  })
  on('tool.call', { tool: 'SubagentHandback' }, async () => ({ result: 'handed back' }))
}

async function handBackTurn($: Engine, message: string): Promise<void> {
  await step($)
  await $.tool.call({ tool: 'SubagentHandback', message, agentId: 'A1' } as never)
  const s = $.turn.step({ turnId: 'U1', index: 1, model: 'claude-opus-5-5', effort: 'medium', messageCount: 3, agentId: 'A1' })
  for await (const c of s) {
    void c
  }
  await s.result
}

describe('the hand-back draws nothing (3.23 T13d.c3)', () => {
  const MSG = 'Tree is clean.\nNothing to commit.'

  test('a hand-back turn: no line', async ($, on) => {
    mock.clock(on)
    world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {})
    const out = screen(on)
    stepHandsBack(on, 'Tree is clean.', MSG)
    await $.session.start(START)
    await handBackTurn($, MSG)
    expect(out.logs).toEqual([])
  })
})

/** Step 0 of `agentId`'s turn `turnId`: `text`, then one Bash call. */
async function toolStep($: Engine, on: On, agentId: string, turnId: string, text: string, command: string): Promise<void> {
  const s = $.turn.step({ turnId, index: 0, model: 'claude-opus-5-5', effort: 'medium', messageCount: 1, agentId })
  for await (const c of s) {
    void c
  }
  await s.result
  await $.tool.call({ tool: 'Bash', command, agentId } as never)
}

describe('approach notes and the facts file (3.23 T5c)', () => {
  const LIST: Row[] = [
    ...PARTNER,
    { id: 'E1', description: 'T1 Add the function', type: 'pa-expert', status: 'running' },
    { id: 'C1', description: 'T1.c1 plus', type: 'pa-coder', status: 'running', parentId: 'E1' },
  ]
  const steps = (on: On, text: string): void => {
    on('turn.step', async function* ($, e) {
      yield { kind: 'text', index: 0, text } as const
      yield { kind: 'tool', index: 1, id: 'tu1', name: 'Bash' } as const
      return { turnId: e.turnId, index: e.index, answer: text, toolUses: [{ name: 'Bash', input: {} }], stopReason: 'tool_use', usage: null } as never
    })
    on('tool.call', { tool: 'Bash' }, async () => ({ result: 'ok' }))
  }
  const notes = (m: Map<string, string>): [string, string][] => [...m].filter(([p]) => /\/\.claude-state\/journal\/.*-note\.md$/.test(p))

  test('an expert\'s note is a T<n> entry; a coder\'s a coder entry; once per turn; the partner files none', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    steps(on, 'I will add plus to calc.py.\nThen run the tests.\nThird line.')
    await $.session.start(START)
    await toolStep($, on, 'E1', 'U1', '', 'git status')
    await toolStep($, on, 'C1', 'U2', '', 'pytest')
    const s2 = $.turn.step({ turnId: 'U1', index: 1, model: 'claude-opus-5-5', effort: 'medium', messageCount: 3, agentId: 'E1' })
    for await (const c of s2) {
      void c
    }
    await s2.result
    await toolStep($, on, 'A1', 'U3', '', 'ls')
    const n = notes(m)
    expect(n.map(([p]) => p.replace(/^.*\d{3}w-/, ''))).toEqual(['T1-note.md', 'coder-note.md'])
    expect(n[0]?.[1]).toContain('agentId: E1')
    expect(n[0]?.[1].endsWith('---\nI will add plus to calc.py.\nThen run the tests.\nThird line.\n')).toBe(true)
  })

  test('the facts file: type, description, parentId, a 2-line note, the last three steps, updatedAt', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    steps(on, 'I will add plus.\nThen test.\nThird.')
    await $.session.start(START)
    await toolStep($, on, 'C1', 'U2', '', 'git status')
    for (const c of ['pytest -q', 'git diff', 'git commit -m x']) {
      await $.tool.call({ tool: 'Bash', command: c, agentId: 'C1' } as never)
    }
    const f = JSON.parse(m.get(`${ROOT}/.run/mod/S1/agents/C1.json`) ?? '{}') as Record<string, unknown>
    expect(f).toEqual(expect.objectContaining({
      model: 'claude-opus-5-5', effort: 'medium', type: 'pa-coder', description: 'T1.c1 plus', parentId: 'E1',
      note: 'I will add plus.\nThen test.', steps: ['Bash pytest -q', 'Bash git diff', 'Bash git commit -m x'], updatedAt: expect.any(Number),
    }))
  })

  test('a steer call writes one steer request', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {})
    await $.session.start(START)
    const r = await $.tool.call({ tool: 'mcp__pa-watch__steer', task: 'T1', text: 'Call it plus.', agentId: 'A1' } as never)
    const files = inbox(m)
    expect(files.length).toBe(1)
    expect(JSON.parse(files[0]?.[1] ?? '{}')).toEqual(expect.objectContaining({ kind: 'steer', caller: 'A1', input: { task: 'T1', text: 'Call it plus.' } }))
    expect(r.result).toMatch(/^queued steer /)
  })
})

describe('the live feed records (3.23 T13d)', () => {
  const LIST: Row[] = [
    { id: 'E1', description: 'T1 Add the function', type: 'pa-expert', status: 'running' },
    { id: 'R1', description: 'find x', type: 'retriever-code', status: 'running' },
    { id: 'A1', description: 'Claude', type: '', status: 'running' },
  ]
  const STATE = `${ROOT}/.run/mod/S1/state.json`
  type Chunk = { kind: 'text'; index: number; text: string } | { kind: 'thinking'; index: number; text: string } | { kind: 'tool'; index: number; id: string; name: string }
  const T = (text: string): Chunk => ({ kind: 'text', index: 0, text })
  const TOOL = (name = 'Bash'): Chunk => ({ kind: 'tool', index: 1, id: 'tu', name })
  /** Every step yields `chunks` and ends as `answer` with `uses`. */
  const steps = (on: On, chunks: Chunk[], answer: string, uses: { name: string; input: unknown }[]): void => {
    on('turn.step', async function* ($, e) {
      for (const c of chunks) {
        yield c as never
      }
      return { turnId: e.turnId, index: e.index, answer, toolUses: uses, stopReason: uses.length > 0 ? 'tool_use' : 'end_turn', usage: null } as never
    })
  }
  const run = async ($: Engine, agentId: string, index = 1): Promise<void> => {
    const s = $.turn.step({ turnId: 'U1', index, model: 'claude-opus-5-5', effort: 'medium', messageCount: 1, agentId })
    for await (const c of s) {
      void c
    }
    await s.result
  }
  const records = (m: Map<string, string>, dir = `${ROOT}/.run/mod/S1/feed`): Record<string, unknown>[] =>
    [...m].filter(([p]) => p.startsWith(`${dir}/in/`)).sort(([a], [b]) => a.localeCompare(b)).map(([p, t]) => {
      expect(p.slice(p.lastIndexOf('/') + 1)).toMatch(/^\d{13}-\d{6}\.json$/)
      expect(t.endsWith('}\n')).toBe(true)
      return JSON.parse(t) as Record<string, unknown>
    })
  const BASH = [{ name: 'Bash', input: {} }]

  test('text then a tool call writes one record', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    steps(on, [T('  I will add plus.\n'), TOOL()], 'I will add plus.', BASH)
    await $.session.start(START)
    await run($, 'E1')
    expect(records(m)).toEqual([{ agent: 'E1', type: 'pa-expert', desc: 'T1 Add the function', planning: false, text: 'I will add plus.', at: expect.any(Number), kind: 'text' }])
  })

  // 3.23 T13d.c7: statements only; a step's summary (its `thinking` chunks) never feeds.
  test('3.23 T13d.c7: a step with summaries and text writes only the text records', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    const TH = (text: string): Chunk => ({ kind: 'thinking', index: 0, text })
    const chunks: Chunk[] = [TH('I need the plan, '), TH('so let me read it.'), T('Reading.'), TOOL(), TH('Now the tests.'), T('Testing.'), TOOL(), TH('All green.')]
      .map((c, index) => ({ ...c, index, ...(c.kind === 'tool' ? { id: `tu${index}` } : {}) }))
    steps(on, chunks, '', [...BASH, ...BASH])
    await $.session.start(START)
    await run($, 'E1')
    expect(records(m).map(r => [r['kind'], r['text']])).toEqual([['text', 'Reading.'], ['text', 'Testing.']])
  })

  test('two tool calls with text before each write two; text after the last tool call one more', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    const chunks: Chunk[] = [T('First.'), TOOL(), T('Second.'), TOOL(), T('After.')].map((c, index) => ({ ...c, index, ...(c.kind === 'tool' ? { id: `tu${index}` } : {}) }))
    steps(on, chunks, 'First.Second.After.', [...BASH, ...BASH])
    await $.session.start(START)
    await run($, 'E1')
    expect(records(m).map(r => r['text'])).toEqual(['First.', 'Second.', 'After.'])
  })

  // 3.23 T13d.c7: no summary feeds (a summary-only step, a ping, a hand-back, a final answer write nothing).
  test('a summary-only step, a ping step, the hand-back and the final answer write no record', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    let phase = 0
    on('turn.step', async function* ($, e) {
      phase += 1
      if (phase === 1) { // thinking, then a tool call with no text
        yield { kind: 'thinking', index: 0, text: 'Weighing.' } as const
        yield { kind: 'tool', index: 1, id: 'tu', name: 'Bash' } as const
        return { turnId: e.turnId, index: e.index, answer: '', toolUses: BASH, stopReason: 'tool_use', usage: null } as never
      }
      if (phase === 2) { // a ping
        yield { kind: 'thinking', index: 0, text: 'A ping.' } as const
        yield { kind: 'text', index: 0, text: '.' } as const
        return { turnId: e.turnId, index: e.index, answer: '.', toolUses: [], stopReason: 'end_turn', usage: null }
      }
      if (phase === 3) { // text before the hand-back, and the hand-back
        yield { kind: 'thinking', index: 0, text: 'Handing back.' } as const
        yield { kind: 'text', index: 0, text: 'All done.' } as const
        yield { kind: 'tool', index: 1, id: 'tu', name: 'SubagentHandback' } as const
        return { turnId: e.turnId, index: e.index, answer: 'All done.', toolUses: [{ name: 'SubagentHandback', input: { message: 'Report.' } }], stopReason: 'tool_use', usage: null } as never
      }
      yield { kind: 'thinking', index: 0, text: 'Answering.' } as const
      yield { kind: 'text', index: 0, text: 'The final answer.' } as const // an end_turn answer with no tool uses
      return { turnId: e.turnId, index: e.index, answer: 'The final answer.', toolUses: [], stopReason: 'end_turn', usage: null }
    })
    await $.session.start(START)
    await run($, 'E1', 1)
    await run($, 'E1', 0)
    await run($, 'E1', 1)
    await run($, 'E1', 2)
    expect(records(m)).toEqual([])
  })

  // 3.32.20: a turn's last line while the agent still has work out (its own shell on record, or a helper of its own at
  // work) is a waiting line and feeds (bfm c22b: "The final clean build passed 218 of 218 … I'm rebuilding that evidence"
  // never reached the main session); with nothing out it is the final answer and feeds nothing (the test above).
  const ending = (on: On, text: string): void => steps(on, [{ kind: 'text', index: 0, text }], text, [])
  const SHELLS = `${ROOT}/.run/mod/S1/shells.json`
  const shell = (exit?: number): string => JSON.stringify({ E1: [{ id: 'b1', name: 'gate.sh', at: 1, type: 'pa-expert', ...(exit === undefined ? {} : { exit, ended: 2 }) }] })

  test('3.32.20: a turn\'s last line while its own shell runs feeds; a failed shell left on record does not count', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON, [SHELLS]: shell() }, {}, LIST)
    ending(on, 'The gate suite is running now.')
    await $.session.start(START)
    await run($, 'E1')
    m.set(SHELLS, shell(1))
    await run($, 'E1')
    expect(records(m).map(r => [r['agent'], r['kind'], r['text']])).toEqual([['E1', 'text', 'The gate suite is running now.']])
  })

  for (const how of ['list', 'parents.json'] as const) {
    test(`3.32.20: an expert's last line while its coder works (known from the ${how}) feeds`, async ($, on) => {
      mock.clock(on)
      const coder: Row = { id: 'C1', description: 'T1.c1 apply', type: 'pa-coder', status: 'running', ...(how === 'list' ? { parentId: 'E1' } : {}) }
      const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON, ...(how === 'parents.json' ? { [`${ROOT}/.run/mod/S1/parents.json`]: '{"C1":"E1"}' } : {}) }, {}, [...LIST, coder])
      ending(on, 'c22b is still running; waiting for its report.')
      await $.session.start(START)
      await run($, 'E1')
      expect(records(m).map(r => [r['agent'], r['text']])).toEqual([['E1', 'c22b is still running; waiting for its report.']])
    })
  }

  test('3.32.20: a ping\'s "." with a shell out, and Claude\'s last line with a helper out, feed nothing', async ($, on) => {
    mock.clock(on)
    const list: Row[] = [...LIST, { id: 'P1', description: 'Claude', type: 'pa-claude', status: 'running' },
      { id: 'C2', description: 'a fix', type: 'pa-coder', status: 'running', parentId: 'P1' }]
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON, [SHELLS]: shell() }, {}, list)
    let text = '.'
    on('turn.step', async function* ($, e) {
      yield { kind: 'text', index: 0, text } as const
      return { turnId: e.turnId, index: e.index, answer: text, toolUses: [], stopReason: 'end_turn', usage: null }
    })
    await $.session.start(START)
    await run($, 'E1', 0)
    text = 'The coder is on it.'
    await run($, 'P1')
    expect(records(m)).toEqual([])
  })

  // 3.24 T13n: a narration block (told by its signature in the api messages at the step's end) feeds like text, in block
  // order; an ordinary thinking block, or a message that does not line up with the stream, feeds none.
  const NARR = 'Eg0KC0IJbmFycmF0aW9u' // field 2 > 1 > 8 = "narration"
  const PLAIN = 'EgwKCkIIdGhpbmtpbmc=' // the same layout, "thinking"
  const interleaved: Chunk[] = [
    { kind: 'thinking', index: 0, text: 'Weighing it.' }, { kind: 'text', index: 1, text: 'First.' },
    { kind: 'thinking', index: 2, text: "I'll write the script." }, { kind: 'tool', index: 3, id: 'tu3', name: 'Bash' },
    { kind: 'text', index: 4, text: 'Second.' }, { kind: 'tool', index: 5, id: 'tu5', name: 'Bash' },
    { kind: 'thinking', index: 6, text: 'Now the tests.' },
  ]
  const apiOf = (sigs: string[], toolId = 'tu5', after: unknown[] = []): unknown[] => [{ role: 'user', content: [{ type: 'text', text: 'go' }] }, {
    role: 'assistant', content: [
      { type: 'thinking', thinking: '', signature: PLAIN }, { type: 'text', text: 'First.' },
      { type: 'thinking', thinking: '', signature: sigs[0] }, { type: 'tool_use', id: 'tu3', name: 'Bash', input: {} },
      { type: 'text', text: 'Second.' }, { type: 'tool_use', id: toolId, name: 'Bash', input: {} },
      { type: 'thinking', thinking: '', signature: sigs[1] },
    ],
  }, ...after]

  test('3.24 T13n: text and narration interleave in block order; ordinary thinking feeds none', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    let call = 0 // the second time a quick tool's result already follows the step's message (seen live, T13n)
    on('session.messages', async () => ({ value: apiOf([NARR, NARR], 'tu5', (call += 1) === 1 ? [] : [{ role: 'user', content: [{ type: 'tool_result', tool_use_id: 'tu5', content: 'ok' }] }]) as never }))
    steps(on, interleaved, 'First.Second.', [...BASH, ...BASH])
    await $.session.start(START)
    await run($, 'E1')
    const one = [['text', 'First.'], ['text', "I'll write the script."], ['text', 'Second.'], ['text', 'Now the tests.']]
    expect(records(m).map(r => [r['kind'], r['text']])).toEqual(one)
    await run($, 'E1')
    expect(records(m).map(r => [r['kind'], r['text']])).toEqual([...one, ...one])
    const facts = JSON.parse(m.get(`${ROOT}/.run/mod/S1/agents/E1.json`) ?? '{}') as Record<string, unknown>
    expect(facts['line']).toBe('Now the tests.')
  })

  test('3.24 T13n: plain signatures, a message that does not line up, or no messages: the text records only', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    let call = 0
    on('session.messages', async () => {
      call += 1
      return call === 1 ? { value: apiOf([PLAIN, 'garbage']) as never } : call === 2 ? { value: apiOf([NARR, NARR], 'other') as never } : { deny: 'no' } as never
    })
    steps(on, interleaved, 'First.Second.', [...BASH, ...BASH])
    await $.session.start(START)
    await run($, 'E1')
    await run($, 'E1')
    await run($, 'E1')
    expect(records(m).map(r => r['text'])).toEqual(['First.', 'Second.', 'First.', 'Second.', 'First.', 'Second.'])
  })

  test('a retriever writes none', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    steps(on, [T('Searching.'), TOOL('Grep')], 'Searching.', [{ name: 'Grep', input: {} }])
    await $.session.start(START)
    await run($, 'R1')
    expect(records(m)).toEqual([])
  })

  test('3.24 T13C: the memory curator and the auditor feed, by their role', async ($, on) => {
    mock.clock(on)
    const list: Row[] = [...LIST, { id: 'M1', description: 'curate', type: 'memory-curator', status: 'running' }, { id: 'U1', description: 'audit', type: 'auditor', status: 'running' }]
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, list)
    steps(on, [T('Sorting memories.'), TOOL()], 'Sorting memories.', BASH)
    await $.session.start(START)
    await run($, 'M1')
    await run($, 'U1')
    expect(records(m).map(r => [r['type'], r['text']])).toEqual([['memory-curator', 'Sorting memories.'], ['auditor', 'Sorting memories.']])
  })

  test('the partner\'s record names it by id with type \'\'', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON, [STATE]: '{"partner":{"agentId":"A1"}}' }, {}, LIST)
    steps(on, [T('Looking.'), TOOL()], 'Looking.', BASH)
    await $.session.start(START)
    await run($, 'A1')
    expect(records(m)).toEqual([expect.objectContaining({ agent: 'A1', type: '', text: 'Looking.' })])
  })

  test('3.31 T2b: the partner\'s filing turn feeds nothing and sets no band line; its thinking entry stays', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON, [STATE]: '{"partner":{"agentId":"A1","filingInFlight":true}}' }, {}, LIST)
    steps(on, [{ kind: 'thinking', index: 0, text: 'Which span?' }, T('Reading the journal.'), TOOL('Read')], 'Reading the journal.', [{ name: 'Read', input: {} }])
    await $.session.start(START)
    await run($, 'A1')
    expect(records(m)).toEqual([])
    expect((JSON.parse(m.get(`${ROOT}/.run/mod/S1/agents/A1.json`) ?? '{}') as Record<string, unknown>)['line']).toBe('')
    expect([...m.keys()].filter(p => /\/\.claude-state\/journal\/.*-thinking\.md$/.test(p)).length).toBe(1)
    // another agent's step is fed as before
    await run($, 'E1')
    expect(records(m).map(r => r['agent'])).toEqual(['E1'])
  })

  test('the folder follows state.json\'s feed.dir', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON, [STATE]: '{"feed":{"dir":".run/mod/S0/feed"}}' }, {}, LIST)
    steps(on, [T('Carry on.'), TOOL()], 'Carry on.', BASH)
    await $.session.start(START)
    await run($, 'E1')
    expect(records(m)).toEqual([])
    expect(records(m, `${ROOT}/.run/mod/S0/feed`).map(r => r['text'])).toEqual(['Carry on.'])
  })

  test('3.23 T13d.c2: the facts file carries the latest segment\'s last line, whitespace collapsed', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    const chunks: Chunk[] = [T('Reading the plan.'), TOOL(), T('Two parts:\n  add   the operator\n\n'), TOOL()]
      .map((c, index) => ({ ...c, index, ...(c.kind === 'tool' ? { id: `tu${index}` } : {}) }))
    steps(on, chunks, '', [...BASH, ...BASH])
    await $.session.start(START)
    await run($, 'E1')
    const facts = JSON.parse(m.get(`${ROOT}/.run/mod/S1/agents/E1.json`) ?? '{}') as Record<string, unknown>
    expect(facts['line']).toBe('add the operator')
    expect(facts['type']).toBe('pa-expert')
  })

  // 3.24 T8b: a successful file edit by an expert, a coder or Claude is one `edit` record; failures and other tools none.
  const EDIT_IN = { tool: 'Edit', file_path: `${ROOT}/a.py`, old_string: 'return 1', new_string: 'return 2' }
  const EDIT_OUT = { filePath: `${ROOT}/a.py`, oldString: 'return 1', newString: 'return 2', originalFile: 'def f():\n    return 1\n', structuredPatch: [], userModified: false, replaceAll: false }
  test('3.24 T8b: an expert\'s Edit writes one edit record and the band\'s line', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    on('tool.call', { tool: 'Edit' }, async () => ({ result: EDIT_OUT }) as never)
    await $.session.start(START)
    await $.tool.call({ ...EDIT_IN, agentId: 'E1' } as never)
    expect(records(m)).toEqual([{
      agent: 'E1', type: 'pa-expert', desc: 'T1 Add the function', planning: false, text: 'Updated a.py (+1 -1)', at: expect.any(Number), kind: 'edit',
      edit: { path: 'a.py', created: false, add: 1, del: 1, hunks: ['@@ -1,2 +1,2 @@\n def f():\n-    return 1\n+    return 2'], more: 0 },
    }])
    expect((JSON.parse(m.get(`${ROOT}/.run/mod/S1/agents/E1.json`) ?? '{}') as Record<string, unknown>)['line']).toBe('Updated a.py (+1 -1)')
  })

  test('3.24 T8b: a failed or denied Edit, a retriever\'s Write and a Bash write no record', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    let answer: unknown = { isError: true, text: 'String to replace not found', result: undefined }
    on('tool.call', { tool: 'Edit' }, async () => answer as never)
    on('tool.call', { tool: 'Write' }, async () => ({ result: { type: 'create', filePath: `${ROOT}/r.md`, content: 'x\n', structuredPatch: [], originalFile: null } }) as never)
    on('tool.call', { tool: 'Bash' }, async () => ({ result: 'ok' }) as never)
    await $.session.start(START)
    await $.tool.call({ ...EDIT_IN, agentId: 'E1' } as never)
    answer = { deny: 'denied by the developer' }
    await $.tool.call({ ...EDIT_IN, agentId: 'E1' } as never)
    await $.tool.call({ tool: 'Write', file_path: `${ROOT}/r.md`, content: 'x\n', agentId: 'R1' } as never)
    await $.tool.call({ tool: 'Bash', command: 'sed -i s/1/2/ a.py', agentId: 'E1' } as never)
    expect(records(m)).toEqual([])
  })

  // 3.32.20: a command's file changes (Claude Code's `bashEditDiff`) are one edit record, for the same agents as an Edit.
  test('3.32.20: a coder\'s Bash that changed a file writes one edit record; a retriever\'s writes none', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, [...LIST, { id: 'C1', description: 'T1.c1 ratchet', type: 'pa-coder', status: 'running' }])
    const diff = { files: [{ filePath: `${ROOT}/config/ratchet.tsv`, hunks: [{ oldStart: 4, oldLines: 2, newStart: 4, newLines: 2, lines: [' metric', '-casts_P\t96721', '+casts_P\t95753'] }] }], moreFiles: 0 }
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, bashEditDiff: diff }, text: '' }) as never)
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'python3 tools/struct_twins.py --write-ratchet', agentId: 'C1' } as never)
    await $.tool.call({ tool: 'Bash', command: 'python3 tools/x.py', agentId: 'R1' } as never)
    expect(records(m).map(r => [r['agent'], r['kind'], r['text']])).toEqual([['C1', 'edit', 'Updated config/ratchet.tsv (+1 -1)']])
    expect((JSON.parse(m.get(`${ROOT}/.run/mod/S1/agents/C1.json`) ?? '{}') as Record<string, unknown>)['line']).toBe('Updated config/ratchet.tsv (+1 -1)')
  })

  // 3.32.21: a command that changed two files, each with its diff, writes a card for each (bfm: "Changed 2 files" hid them).
  test('3.32.21: a coder\'s Bash that changed two files writes two edit records, in order', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, [...LIST, { id: 'C1', description: 'T1.c1 ratchet', type: 'pa-coder', status: 'running' }])
    const H = (f: string): Record<string, unknown> => ({ filePath: `${ROOT}/src/${f}`, hunks: [{ oldStart: 1, oldLines: 1, newStart: 1, newLines: 1, lines: ['-x', '+y'] }] })
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, bashEditDiff: { files: [H('a.c'), H('b.c')], moreFiles: 0 } }, text: '' }) as never)
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'python3 tools/fold.py', agentId: 'C1' } as never)
    expect(records(m).map(r => r['text'])).toEqual(['Updated src/a.c (+1 -1)', 'Updated src/b.c (+1 -1)'])
  })
})

describe('health records (3.24 T6)', () => {
  type Rec = Record<string, unknown>
  const rec = (m: Map<string, string>, f: string): Rec | null => (m.has(`${ROOT}/.run/mod/${f}`) ? JSON.parse(m.get(`${ROOT}/.run/mod/${f}`) ?? '{}') as Rec : null)
  test('an active start writes the heartbeat; an inert one writes neither record', async ($, on) => {
    mock.clock(on, { now: 3_000 })
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {})
    await $.session.start(START)
    const hb = rec(m, 'heartbeat.json') ?? {}
    expect({ ...hb, version: typeof hb['version'] }).toEqual({ sid: 'S1', version: 'string', engine: '2.1.355', at: 3, plugin: 'pa-watch' })
    expect(rec(m, 'error.json')).toBe(null)
  })
  test('inert: no heartbeat', async ($, on) => {
    mock.clock(on)
    const m = world(on, {}, {})
    await $.session.start(START)
    expect([rec(m, 'heartbeat.json'), rec(m, 'error.json')]).toEqual([null, null])
  })
  test('a session.start that throws leaves error.json', async ($, on) => {
    mock.clock(on, { now: 4_000 })
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, PARTNER, true)
    await $.session.start(START).catch(() => undefined)
    const er = rec(m, 'error.json') ?? {}
    expect([er['sid'], er['plugin'], er['hook'], er['at']]).toEqual(['S1', 'pa-watch', 'session.start', 4])
    expect(String(er['error'])).toContain('EACCES')
  })
  test('3.32.19: a process with no session leaves its heartbeat and no error.json (bfm: a sign-out started a repair)', async ($, on) => {
    mock.clock(on, { now: 4_000 })
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, PARTNER,
      '$.tool.register is not available in this mode: no session is bound in this process (the REPL has not mounted ' +
      'and no headless session is built); catch it and carry on')
    await $.session.start(START)
    expect(rec(m, 'error.json')).toBe(null)
    expect(rec(m, 'heartbeat.json')?.['sid']).toBe('S1')
  })
})

describe('the ladder: model at spawn, effort per request (3.24 T17b)', () => {
  const ROW = '{"agent":"pa-planner","managed":true,"model":"claude-opus-5-5","effort":"max","tier":"max20","source":"credentials"}'
  /** The resolver answered by `out` (null: it fails), the engine's spawn beneath (it records the model it was given),
   * and its step beneath (it records the effort of each request by agent). */
  function ladder(on: On, out: string | null): { runs: (readonly string[])[]; models: (string | undefined)[]; efforts: Record<string, unknown> } {
    const got = { runs: [] as (readonly string[])[], models: [] as (string | undefined)[], efforts: {} as Record<string, unknown> }
    on('process.run', async ($, e) => {
      got.runs.push(e.argv)
      return out === null ? { deny: 'ENOENT python' } : { value: { exitCode: 0, stdout: `${out}\n`, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    })
    on('agent.spawn', async ($, e) => {
      got.models.push(e.model)
      return { model: e.model ?? 'claude-opus-5-5', agentId: 'P1' }
    })
    on('turn.step', async function* ($, e) {
      got.efforts[e.agentId ?? 'main'] = e.effort
      yield { kind: 'text', index: 0, text: 'ok' } as const
      return { turnId: e.turnId, index: e.index, answer: 'ok', toolUses: [], stopReason: 'end_turn', usage: null }
    })
    return got
  }
  async function stepOf($: Engine, agentId: string): Promise<void> {
    const s = $.turn.step({ turnId: `U-${agentId}`, index: 0, model: 'claude-opus-5-5', effort: 'medium', messageCount: 1, agentId })
    for await (const c of s) {
      void c
    }
    await s.result
  }

  test('a managed agent is spawned on its row model; its requests get its effort, Claude keeps its own', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: PA_PY }, { USERPROFILE: 'C:\\Users\\u' })
    const got = ladder(on, ROW)
    await $.session.start(START)
    await $.agent.spawn({ subagentType: 'pa-planner', prompt: 'Draft the phase plan.', description: 'plan' })
    expect(got.models).toEqual(['claude-opus-5-5'])
    expect(got.runs.length).toBe(1)
    expect((got.runs[0] ?? []).filter((_, i) => i !== 6)).toEqual(['C:/py/python.exe', 'C:/Users/u/.claude/pa3/pa_ledger.py', 'ladder-row', '--agent', 'pa-planner', '--project', '--json'])
    const f = JSON.parse(m.get(`${ROOT}/.run/mod/S1/agents/P1.json`) ?? '{}') as Record<string, unknown>
    expect([f['model'], f['effort'], f['type']]).toEqual(['claude-opus-5-5', 'max', 'pa-planner'])
    await stepOf($, 'P1')
    await stepOf($, 'A1')
    expect(got.efforts).toEqual({ P1: 'max', A1: 'medium' })
    const spawns = [...m].filter(([p]) => p.endsWith('-spawn.md'))
    expect(spawns.length).toBe(1)
    const [path, text] = spawns[0] ?? ['', '']
    expect(path).toMatch(/\d{6}-\d{3}w-planner-spawn\.md$/)
    for (const line of ['agentId: P1', 'agentType: pa-planner', 'model: claude-opus-5-5', 'effort: max', 'managed: yes', 'row_model: claude-opus-5-5', 'row_effort: max', 'tier: max20', 'source: credentials']) {
      expect(text).toContain(line)
    }
  })

  test('3.37.5: the row is asked for at every agent\'s start (was once per session), so another tier or ladder shows at the next one', async ($, on) => {
    mock.clock(on)
    world(on, { [`${ROOT}/.claude/pa.json`]: PA_PY }, { USERPROFILE: 'C:\\Users\\u' })
    const got = ladder(on, ROW.replace('pa-planner', 'pa-coder'))
    await $.session.start(START)
    await $.agent.spawn({ subagentType: 'pa-coder', prompt: 'x' })
    await $.agent.spawn({ subagentType: 'pa-coder', prompt: 'y' })
    expect(got.runs.length).toBe(2)
    await $.agent.spawn({ subagentType: 'pa-planner', prompt: 'z' })
    expect(got.runs.length).toBe(3)
  })

  test('a resolver failure or a Claude spawn leaves the spawn and its requests as they are', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: PA_PY }, { USERPROFILE: 'C:\\Users\\u' })
    const got = ladder(on, null)
    await $.session.start(START)
    await $.agent.spawn({ subagentType: 'pa-planner', prompt: 'x' })
    await stepOf($, 'P1')
    expect(got.models).toEqual([undefined])
    expect(got.efforts).toEqual({ P1: 'medium' })
    expect([...m].find(([p]) => p.endsWith('-spawn.md'))?.[1]).toContain('managed: unknown')
    await $.agent.spawn({ subagentType: 'pa-claude', prompt: 'x' })
    expect(got.runs.length).toBe(1) // Claude asks for no row
    expect(got.models).toEqual([undefined, undefined])
  })

  test('3.24 T17g: a thinker\'s first request writes its start line, its facts naming that request\'s model and effort', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: PA_PY }, { USERPROFILE: 'C:\\Users\\u' })
    ladder(on, '{"agent":"pa-thinker","managed":false,"model":"","effort":"","tier":"max20","source":"default"}')
    await $.session.start(START)
    await $.agent.spawn({ subagentType: 'pa-thinker', prompt: 'x', description: 'Review the plan' })
    await stepOf($, 'P1')
    const recs = [...m].filter(([p]) => p.startsWith(`${ROOT}/.run/mod/S1/feed/in/`)).map(([, t]) => JSON.parse(t) as Record<string, unknown>)
    expect(recs.map(r => [r['agent'], r['type'], r['text']])).toEqual([['P1', 'pa-thinker', 'Starting: Review the plan']])
    const f = JSON.parse(m.get(`${ROOT}/.run/mod/S1/agents/P1.json`) ?? '{}') as Record<string, unknown>
    expect([f['model'], f['effort']]).toEqual(['claude-opus-5-5', 'medium'])
  })

  test('3.29 T2: a warming ping resumes a finished agent under its id: no second start line, no second spawn entry', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: PA_PY }, { USERPROFILE: 'C:\\Users\\u' })
    ladder(on, '{"agent":"pa-coder","managed":false,"model":"","effort":"","tier":"max20","source":"default"}')
    await $.session.start(START)
    await $.agent.spawn({ subagentType: 'pa-coder', prompt: 'x', description: 'T3.c2 calibrate' })
    await stepOf($, 'P1')
    for (let i = 0; i < 2; i += 1) {
      await $.agent.spawn({ subagentType: 'pa-coder', prompt: '.', description: 'T3.c2 calibrate' }) // the engine's resume
      await stepOf($, 'P1')
    }
    const recs = [...m].filter(([p]) => p.startsWith(`${ROOT}/.run/mod/S1/feed/in/`)).map(([, t]) => JSON.parse(t) as Record<string, unknown>)
    expect(recs.map(r => r['text'])).toEqual(['Starting: T3.c2 calibrate'])
    expect([...m].filter(([p]) => p.endsWith('-spawn.md')).length).toBe(1)
  })

  test('3.25 T6b: a hinted spawn gets its own row (model, effort on every request); a second expert at medium keeps medium; the hint is not shown', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: PA_PY }, { USERPROFILE: 'C:\\Users\\u' })
    const runs: (readonly string[])[] = []
    const models: (string | undefined)[] = []
    const efforts: Record<string, unknown[]> = {}
    const BASE = { managed: true, tier: 'max20', source: 'credentials' }
    on('process.run', async ($, e) => {
      runs.push(e.argv)
      const hi = e.argv.includes('--effort')
      const row = hi ? { agent: 'pa-expert@high', model: 'claude-fable-5-1', effort: 'high' } : { agent: 'pa-expert', model: 'claude-opus-5-5', effort: 'medium' }
      return { value: { exitCode: 0, stdout: `${JSON.stringify({ ...row, ...BASE })}
`, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    })
    let n = 0
    on('agent.spawn', async ($, e) => {
      models.push(e.model)
      n += 1
      return { model: e.model ?? 'claude-opus-5-5', agentId: `E${String(n)}` }
    })
    on('turn.step', async function* ($, e) {
      ;(efforts[e.agentId ?? 'main'] ??= []).push(e.effort)
      yield { kind: 'text', index: 0, text: 'ok' } as const
      return { turnId: e.turnId, index: e.index, answer: 'ok', toolUses: [], stopReason: 'end_turn', usage: null }
    })
    await $.session.start(START)
    await $.agent.spawn({ subagentType: 'pa-expert', prompt: 'x', description: 'T1 add function [effort high]' })
    await $.agent.spawn({ subagentType: 'pa-expert', prompt: 'y', description: 'T2 sub function' })
    expect(models).toEqual(['claude-fable-5-1', 'claude-opus-5-5'])
    expect(runs.map(a => a.includes('--effort') ? a[a.indexOf('--effort') + 1] : '')).toEqual(['high', ''])
    const f = JSON.parse(m.get(`${ROOT}/.run/mod/S1/agents/E1.json`) ?? '{}') as Record<string, unknown>
    expect([f['model'], f['effort'], f['description']]).toEqual(['claude-fable-5-1', 'high', 'T1 add function'])
    for (let i = 0; i < 2; i += 1) {
      await stepOf($, 'E1')
      await stepOf($, 'E2')
    }
    expect(efforts).toEqual({ E1: ['high', 'high'], E2: ['medium', 'medium'] })
  })

  test('3.37.0: a retriever whose file says high still runs at medium; another agent of the project keeps its file\'s level', async ($, on) => {
    mock.clock(on)
    world(on, { [`${ROOT}/.claude/pa.json`]: PA_PY }, { USERPROFILE: 'C:\\Users\\u' }, [
      { id: 'R1', description: 'find it', type: 'retriever-code', status: 'running' } as Row, { id: 'X1', description: 'x', type: 'my-agent', status: 'running' } as Row])
    const got = ladder(on, null)
    await $.session.start(START)
    for (const agentId of ['R1', 'X1']) {
      const s = $.turn.step({ turnId: `U-${agentId}`, index: 0, model: 'claude-haiku-5-5', effort: 'high', messageCount: 1, agentId })
      for await (const c of s) {
        void c
      }
      await s.result
    }
    expect(got.efforts).toEqual({ R1: 'medium', X1: 'high' })
  })

  test('3.37.5: a new setting counts from the next agent on, with its line once; one at work keeps its effort, on a resume too', async ($, on) => {
    mock.clock(on)
    const LIST: Row[] = ['C1', 'C2'].map(id => ({ id, description: 'x', type: 'pa-coder', status: 'running' }) as Row)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: PA_PY }, { USERPROFILE: 'C:\\Users\\u' }, LIST)
    const out = screen(on)
    let runs = 0
    on('process.run', async () => {
      runs += 1
      const own = (JSON.parse(m.get(`${ROOT}/.claude/pa.json`) ?? '{}') as { ladder?: Record<string, object> }).ladder?.['pa-coder']
      const row = { agent: 'pa-coder', managed: true, model: 'claude-opus-5-6[1m]', effort: 'medium', tier: 'max20', source: 'credentials', set: own !== undefined, ...own }
      return { value: { exitCode: 0, stdout: `${JSON.stringify(row)}\n`, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    })
    const models: (string | undefined)[] = []
    const efforts: Record<string, unknown[]> = {}
    on('agent.spawn', async (_$, e) => { models.push(e.model); return { model: e.model ?? '', agentId: e.description.slice(0, 2) } })
    on('turn.step', async function* (_$, e) {
      ;(efforts[e.agentId ?? 'main'] ??= []).push(e.effort)
      yield { kind: 'text', index: 0, text: 'ok' } as const
      return { turnId: e.turnId, index: e.index, answer: 'ok', toolUses: [], stopReason: 'end_turn', usage: null }
    })
    const lines = (): number => out.logs.filter(l => l.includes('as you set it')).length
    await $.session.start(START)
    const spawn = async (id: string): Promise<void> => { await $.agent.spawn({ subagentType: 'pa-coder', prompt: 'x', description: `${id} work` }) }
    await spawn('C1')
    await stepOf($, 'C1')
    expect([runs, lines()]).toEqual([1, 0])
    m.set(`${ROOT}/.claude/pa.json`, JSON.stringify({ ...JSON.parse(PA_PY) as object, ladder: { 'pa-coder': { model: 'claude-fable-5-2[1m]', effort: 'xhigh' } } })) // the resolver reads it; here its stand-in
    await spawn('C2')
    expect([runs, lines()]).toEqual([2, 1])
    expect(out.logs.find(l => l.includes('as you set it'))).toContain('This pa-coder runs on Fable 5.2 at xhigh, as you set it.')
    await $.agent.spawn({ subagentType: 'pa-coder', prompt: '.', description: 'C1 work', resume: { agentId: 'C1' } } as never) // a warming ping comes through the same hook
    expect(runs).toBe(2)
    await stepOf($, 'C1')
    await stepOf($, 'C2')
    expect(lines()).toBe(1)
    expect(models.slice(0, 2)).toEqual(['claude-opus-5-6[1m]', 'claude-fable-5-2[1m]'])
    expect(efforts).toEqual({ C1: ['medium', 'medium'], C2: ['xhigh'] })
  })

  test('an unmanaged row sets nothing', async ($, on) => {
    mock.clock(on)
    world(on, { [`${ROOT}/.claude/pa.json`]: PA_PY }, { USERPROFILE: 'C:\\Users\\u' })
    const got = ladder(on, '{"agent":"general-purpose","managed":false,"model":"claude-sonnet-5-5","effort":"high","tier":"max20","source":"default"}')
    await $.session.start(START)
    await $.agent.spawn({ subagentType: 'general-purpose', prompt: 'x' })
    await stepOf($, 'P1')
    expect(got.models).toEqual([undefined])
    expect(got.efforts).toEqual({ P1: 'medium' })
  })
})

// 3.28.1 T15: background shells per agent in shells.json, from the Bash call to its completion notice.
describe('background shells (3.28.1 T15)', () => {
  const SHELLS = `${ROOT}/.run/mod/S1/shells.json`
  const LIST: Row[] = [{ id: 'C1', description: 'T1.c1', type: 'pa-coder', status: 'running', parentId: 'E1' } as Row]
  const notice = (id: string, status: string, summary: string): string =>
    `<task-notification>\n<task-id>${id}</task-id>\n<status>${status}</status>\n<summary>${summary}</summary>\n</task-notification>`
  const append = async ($: Engine, text: string): Promise<void> => {
    await $.session.append({ message: { type: 'user', role: 'user', content: [{ type: 'text', text }] },
      door: 'delivery', origin: { kind: 'task-notification' }, uuid: `u${String(text.length)}`, agentId: 'C1' } as never)
  }
  const shells = (m: Map<string, string>): Record<string, { id: string; name: string; type: string; exit?: number }[]> =>
    JSON.parse(m.get(SHELLS) ?? '{}') as Record<string, { id: string; name: string; type: string; exit?: number }[]>
  test('a background Bash call is recorded by its script name; a clean completion notice removes it', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: 'b1' } }) as never)
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'cd x && bash tools/bake_rest.sh --full', run_in_background: true, agentId: 'C1' } as never)
    expect(shells(m)['C1']?.map(s => [s.id, s.name, s.type])).toEqual([['b1', 'bake_rest.sh', 'pa-coder']])
    await append($, notice('b1', 'completed', 'Background command "bake" completed (exit code 0)'))
    expect(shells(m)).toEqual({})
  })

  test('3.32.1 T3: a foreground call Claude Code moved to the background is recorded as moved; its notice clears it', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    let res: unknown = { stdout: 'ok', stderr: '', interrupted: false }
    on('tool.call', { tool: 'Bash' }, async () => ({ result: res, text: typeof res === 'string' ? res : undefined }) as never)
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'make test', agentId: 'C1' } as never)
    expect(shells(m)).toEqual({})
    res = 'Command did not complete within its 120s timeout and was moved to the background (ID: m7)'
    await $.tool.call({ tool: 'Bash', command: 'python -', agentId: 'C1' } as never)
    res = { stdout: '', stderr: '', interrupted: false, backgroundTaskId: 'm8' }
    await $.tool.call({ tool: 'Bash', command: 'make gate', agentId: 'C1' } as never)
    const got = JSON.parse(m.get(SHELLS) ?? '{}') as Record<string, { id: string; name: string; moved?: boolean }[]>
    expect(got['C1']?.map(s => [s.id, s.name, s.moved])).toEqual([['m7', 'python', true], ['m8', 'make', true]])
    await append($, notice('m7', 'completed', 'Background command "python -" completed (exit code 0)'))
    expect(shells(m)['C1']?.map(s => s.id)).toEqual(['m8'])
  })

  test('3.40.0: a coder\'s foreground command ends its wait before the cache does; one moved to the background holds the next back', async ($, on) => {
    mock.clock(on)
    world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    const got: (number | undefined)[] = []
    let res: unknown = { stdout: 'ok', stderr: '', interrupted: false }
    on('tool.call', { tool: 'Bash' }, async ($, e) => {
      got.push((e as unknown as { timeout?: number }).timeout)
      return { result: res } as never
    })
    on('turn.step', async function* ($, e) {
      yield { kind: 'text', index: 0, text: 'ok' } as never
      return { turnId: e.turnId, index: e.index, answer: 'ok', toolUses: [], stopReason: 'tool_use', usage: null } as never
    })
    const step = async (agentId: string, index: number): Promise<void> => {
      const s = $.turn.step({ turnId: 'U1', index, model: 'claude-opus-5-5', effort: 'medium', messageCount: 1, agentId })
      for await (const c of s) void c
      await s.result
    }
    const bash = async (agentId: string, o: Record<string, unknown>): Promise<{ deny?: string }> =>
      await $.tool.call({ tool: 'Bash', command: 'make gate', agentId, ...o } as never) as { deny?: string }
    await $.session.start(START)
    await step('C1', 0)
    await bash('C1', { timeout: 1_200_000 })
    await bash('C1', {})
    await bash('C1', { timeout: 60_000 })
    await bash('C1', { timeout: 1_200_000, run_in_background: true })
    expect((got[0] ?? 0) > 200_000 && (got[0] ?? 0) <= 285_000).toBe(true)
    expect((got[1] ?? 0) > 200_000 && (got[1] ?? 0) <= 285_000).toBe(true)
    expect(got.slice(2)).toEqual([60_000, 1_200_000]) // short enough; a background run keeps its own
    await step('E1', 0)
    await bash('E1', { timeout: 1_200_000 })
    expect(got[4]).toBe(1_200_000) // an expert's cache lives an hour
    await step('C1', 1)
    res = { stdout: '', stderr: '', interrupted: false, backgroundTaskId: 'b7' }
    await bash('C1', {})
    const held = await bash('C1', {})
    expect([held.deny?.includes('still running (b7)'), got.length]).toEqual([true, 6])
    res = { stdout: 'ok', stderr: '', interrupted: false }
    await step('C1', 2)
    expect((await bash('C1', {})).deny).toBe(undefined) // the next reply runs its commands again
  })

  test('3.32.1 T5: an agent\'s Agent call records its new helper\'s parent; an empty parentId in the facts is filled', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    const PARENTS = `${ROOT}/.run/mod/S1/parents.json`
    on('agent.spawn', async () => ({ model: 'claude-opus-5-5', agentId: 'C9' })) // no parentAgentId, as Claude Code leaves it out
    let res: unknown = 'Async agent launched successfully.\nagentId: C9 (internal ID - do not mention to user.)'
    on('tool.call', { tool: 'Agent' }, async () => ({ result: res, text: typeof res === 'string' ? res : undefined }) as never)
    await $.session.start(START)
    await $.agent.spawn({ subagentType: 'pa-coder', prompt: 'x', description: 'T1.c2' })
    const parentOfC9 = (): unknown => (JSON.parse(m.get(`${ROOT}/.run/mod/S1/agents/C9.json`) ?? '{}') as { parentId?: unknown }).parentId
    expect(parentOfC9()).toBe('')
    await $.tool.call({ tool: 'Agent', subagent_type: 'pa-coder', prompt: 'x', run_in_background: true, agentId: 'E1' } as never)
    expect([JSON.parse(m.get(PARENTS) ?? '{}'), parentOfC9()]).toEqual([{ C9: 'E1' }, 'E1'])
    res = { status: 'async_launched', agentId: 'C10' }
    await $.tool.call({ tool: 'Agent', subagent_type: 'pa-coder', prompt: 'y', agentId: 'E1' } as never)
    await $.tool.call({ tool: 'Agent', subagent_type: 'pa-coder', prompt: 'z' } as never) // the main session's: no caller, not recorded
    expect(JSON.parse(m.get(PARENTS) ?? '{}')).toEqual({ C9: 'E1', C10: 'E1' })
  })

  test('a failed shell keeps its record with the exit code until its agent reports', async ($, on) => {
    mock.clock(on, { now: 7_000 })
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: 'b2' } }) as never)
    on('tool.call', { tool: 'SendMessage' }, async () => ({ result: 'sent' }) as never)
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'make gate', run_in_background: true, agentId: 'C1' } as never)
    await append($, notice('b2', 'failed', 'Background command "make gate" failed with exit code 2'))
    expect(shells(m)['C1']?.map(s => [s.name, s.exit])).toEqual([['make', 2]])
    // 3.32.11 T2: with the time it ended (the band drops the red row 2 minutes after)
    expect((shells(m)['C1'] as { ended?: number }[] | undefined)?.map(s => s.ended)).toEqual([7_000])
    await $.tool.call({ tool: 'SendMessage', to: 'E1', message: 'STATUS: blocked', agentId: 'C1' } as never)
    expect(shells(m)).toEqual({})
  })

  test('3.3 T7: a pa_ext.py run is named external <brief stem>; other commands as before', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    let n = 0
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: `x${String(n += 1)}` } }) as never)
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: '"C:/py/python.exe" tools/pa_ext.py run openrouter/deepseek .run/3.40/ext/T4.c1.md', run_in_background: true, agentId: 'C1' } as never)
    await $.tool.call({ tool: 'Bash', command: '"C:/py/python.exe" tools/pa_ext.py run openrouter/deepseek .run/3.40/ext/T4.c2.md', run_in_background: true, agentId: 'C1' } as never)
    await $.tool.call({ tool: 'Bash', command: 'python tools/pa_ext.py say x', run_in_background: true, agentId: 'C1' } as never)
    await $.tool.call({ tool: 'Bash', command: 'make gate', run_in_background: true, agentId: 'C1' } as never)
    expect(shells(m)['C1']?.map(s => s.name)).toEqual(['external T4.c1', 'external T4.c2', 'pa_ext.py', 'make'])
  })

  test('3.32.8: the brief after run <config>/<alias> names an external shell, whatever follows; a resume its label', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    let n = 0
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: `y${String(n += 1)}` } }) as never)
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'python3 tools/pa_ext.py run openrouter-deepseek/deepseek .run/P40/ext/T11.cW48x.md > .run/P40/T11/ext/run_W48x.out 2>&1; echo $? > .run/P40/T11/ext/run_W48x.rc', run_in_background: true, agentId: 'C1' } as never)
    await $.tool.call({ tool: 'Bash', command: 'python3 tools/pa_ext.py run --resume T11.cG22x', run_in_background: true, agentId: 'C1' } as never)
    expect(shells(m)['C1']?.map(s => s.name)).toEqual(['external T11.cW48x', 'external T11.cG22x'])
  })

  test('3.32.7: a pa_ext.py run refused at its start (exit 4) leaves no record; other failures stay until the agent reports', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    let n = 0
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: `x${String(n += 1)}` } }) as never)
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'python tools/pa_ext.py run openrouter/deepseek .run/3.40/ext/T4.c1.md', run_in_background: true, agentId: 'C1' } as never)
    await $.tool.call({ tool: 'Bash', command: 'python tools/pa_ext.py run openrouter/deepseek .run/3.40/ext/T4.c2.md', run_in_background: true, agentId: 'C1' } as never)
    await $.tool.call({ tool: 'Bash', command: 'make gate', run_in_background: true, agentId: 'C1' } as never)
    await append($, notice('x1', 'failed', 'Background command "run c1" failed with exit code 4'))
    await append($, notice('x2', 'failed', 'Background command "run the c2" failed with exit code 3'))
    await append($, notice('x3', 'failed', 'Background command "make gate" failed with exit code 4'))
    expect(shells(m)['C1']?.map(s => [s.name, s.exit])).toEqual([['external T4.c2', 3], ['make', 4]])
  })

  test('3.32.17: a stopped agent\'s shells (killed, failed) go at the next turn\'s start; a running agent\'s stay', async ($, on) => {
    mock.clock(on)
    const list = [
      { id: 'C1', description: 'T6.c3', type: 'pa-coder', status: 'running', parentId: 'E1' },
      { id: 'C2', description: 'T6.c4', type: 'pa-coder', status: 'running', parentId: 'E1' },
      { id: 'C3', description: 'T6.c5', type: 'pa-coder', status: 'running', parentId: 'E1' },
    ] as { id: string; description: string; type: string; status: string; parentId: string }[]
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, list as Row[])
    let n = 0
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: `z${String(n += 1)}` } }) as never)
    on('turn.start', async ($, e) => ({ turnId: e.turnId }))
    await $.session.start(START)
    for (const agentId of ['C1', 'C2', 'C3']) {
      await $.tool.call({ tool: 'Bash', command: 'python3 tools/type_census.py', run_in_background: true, agentId } as never)
    }
    await $.turn.start({ text: '', turnId: 'U1' })
    expect(Object.keys(shells(m))).toEqual(['C1', 'C2', 'C3'])
    list[0]!.status = 'killed'
    list[1]!.status = 'failed'
    await $.turn.start({ text: '', turnId: 'U2' })
    expect(Object.keys(shells(m))).toEqual(['C3'])
  })

  test('3.33.5: records another process started (or a mod before 3.33.5) go at the next turn\'s start; this process\'s stay', async ($, on) => {
    mock.clock(on)
    const old = JSON.stringify({
      C8: [{ id: 'bcswowin1', name: 'loop.sh', at: 1, type: 'pa-coder' }],
      C9: [{ id: 'q1', name: 'make', at: 2, type: 'pa-coder', proc: 'S0-1' }],
    })
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON, [SHELLS]: old }, {}, LIST)
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: 'b5' } }) as never)
    on('turn.start', async ($, e) => ({ turnId: e.turnId }))
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'bash .run/3.45/t22/c18/loop.sh 3 region', run_in_background: true, agentId: 'C1' } as never)
    expect(Object.keys(shells(m))).toEqual(['C8', 'C9', 'C1'])
    await $.turn.start({ text: '', turnId: 'U1' })
    expect(Object.entries(shells(m)).map(([a, l]) => [a, l.map(s => [s.id, s.name])])).toEqual([['C1', [['b5', 'loop.sh']]]])
  })

  test('3.33.5: a final hand-back drops its agent\'s live shells once it is listed completed; a WAITING: shell one and a resumed agent keep theirs', async ($, on) => {
    mock.clock(on)
    const list = ['C1', 'C2', 'C3'].map(id => ({ id, description: 'T22.c15', type: 'pa-coder', status: 'running', parentId: 'E1' }))
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, list as Row[])
    let n = 0
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: `h${String(n += 1)}` } }) as never)
    on('tool.call', { tool: 'SubagentHandback' }, async () => ({ result: { success: true } }) as never)
    on('turn.start', async ($, e) => ({ turnId: e.turnId }))
    await $.session.start(START)
    for (const agentId of ['C1', 'C2', 'C3']) {
      await $.tool.call({ tool: 'Bash', command: 'bash .run/3.45/t22/c15/loop.sh 22 31 shared', run_in_background: true, agentId } as never)
    }
    await $.tool.call({ tool: 'SubagentHandback', message: 'blocked — the kill was denied, chunk 23 is still running', agentId: 'C1' } as never)
    await $.tool.call({ tool: 'SubagentHandback', message: 'WAITING: shell loop.sh (chunks 22-31)', agentId: 'C2' } as never)
    await $.tool.call({ tool: 'SubagentHandback', message: 'done', agentId: 'C3' } as never)
    await $.tool.call({ tool: 'Bash', command: 'git status', agentId: 'C3' } as never) // resumed: at work again
    await $.turn.start({ text: '', turnId: 'U1' })
    expect(Object.keys(shells(m))).toEqual(['C1', 'C2', 'C3']) // a held hand-back: still listed running
    for (const a of list) {
      a.status = 'completed'
    }
    await $.turn.start({ text: '', turnId: 'U2' })
    expect(Object.keys(shells(m))).toEqual(['C2', 'C3'])
  })

  type Paths = { cmd?: string; out?: string; log?: string; guard?: string }
  test('3.34: a record carries cmd, the last stdout redirect as log, a guard\'s status file, a cd\'s folder joined', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    let n = 0
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: `p${String(n += 1)}` } }) as never)
    await $.session.start(START)
    const cmds = [
      'python tools/pa_guard.py --log .run/3.34/bake.log --estimate 1800 -- bash tools/bake.sh',
      'make gate > .run/3.34/gate.log 2>&1',
      'python x.py > /dev/null 2>&1',
      'cd sub && python run.py --n 3 >> out.log 2>&1',
      `python long.py ${'a'.repeat(400)}`,
    ]
    for (const command of cmds) {
      await $.tool.call({ tool: 'Bash', command, run_in_background: true, agentId: 'C1' } as never)
    }
    const got = (shells(m)['C1'] ?? []) as Paths[]
    expect(got.map(s => [s.log, s.guard])).toEqual([
      [undefined, '.run/3.34/bake.log.guard.json'], ['.run/3.34/gate.log', undefined], [undefined, undefined],
      ['sub/out.log', undefined], [undefined, undefined],
    ])
    expect(got.map(s => s.cmd?.length)).toEqual([...cmds.slice(0, 4).map(c => c.length), 300])
  })

  test('3.35: a run started under the guard carries the long-run rule in its result (context); a plain one does not', async ($, on) => {
    mock.clock(on)
    world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    let n = 0
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: `g${String(n += 1)}` } }) as never)
    await $.session.start(START)
    const guarded = await $.tool.call({ tool: 'Bash', command: 'python3 tools/pa_guard.py --log .run/x/a.log --estimate 600 -- bash loop.sh', run_in_background: true, agentId: 'C1' } as never)
    const plain = await $.tool.call({ tool: 'Bash', command: 'make gate', run_in_background: true, agentId: 'C1' } as never)
    const note = ((guarded as { context?: readonly string[] }).context ?? []).join('\n')
    expect(note).toContain('PA3: this run (g1) is under the guard')
    expect(note).toContain('`PROGRESS: keys 41/187`')
    expect(note).toContain('TaskStop g1')
    expect(note).toContain('never a second shell to report for it')    // 3.36.11: no side reporter
    expect(note).not.toContain('side reporter')
    expect((plain as { context?: readonly string[] }).context ?? []).toEqual([])
  })

  test('3.34.3: a path written with a variable the command sets is recorded expanded (bfm: $P/x13/loopA2.log)', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    let n = 0
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: `v${String(n += 1)}` } }) as never)
    await $.session.start(START)
    const cmds = [
      'rm .run/3.45/t22/c18/STOP && P=.run/3.45/t22; RATE=25 /usr/bin/python3 tools/pa_guard.py --log $P/x13/loopA2.log --estimate 45000 -- bash $P/c18/loop.sh 2 pass > $P/x13/loopA2.log',
      'export D=".run/3.45"; Q=${D}/t22; make gate > "$Q/gate.log" 2>&1',
      'python x.py > $UNSET/out.log',
    ]
    for (const command of cmds) {
      await $.tool.call({ tool: 'Bash', command, run_in_background: true, agentId: 'C1' } as never)
    }
    const got = (shells(m)['C1'] ?? []) as Paths[]
    expect(got.map(s => [s.log, s.guard])).toEqual([
      ['.run/3.45/t22/x13/loopA2.log', '.run/3.45/t22/x13/loopA2.log.guard.json'],
      ['.run/3.45/t22/gate.log', undefined],
      ['$UNSET/out.log', undefined], // a variable the command does not set stays as written
    ])
  })

  test('3.34: a guarded shell is named by the command after the guard\'s --', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    let n = 0
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: `k${String(n += 1)}` } }) as never)
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'python tools/pa_guard.py --log out.log --estimate 600 -- make -j16', run_in_background: true, agentId: 'C1' } as never)
    await $.tool.call({ tool: 'Bash', command: 'python tools/pa_guard.py --log out.log --estimate 600 -- bash .run/x/loop.sh 22', run_in_background: true, agentId: 'C1' } as never)
    expect(shells(m)['C1']?.map(s => s.name)).toEqual(['make', 'loop.sh'])
  })

  test('3.34: out is Claude Code\'s output file from the result text, its final dot stripped', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    const res = 'Command running in background with ID: q1. Output is being written to: /tmp/claude/tasks/q1.output.'
    on('tool.call', { tool: 'Bash' }, async () => ({ result: res, text: res }) as never)
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'make gate', run_in_background: true, agentId: 'C1' } as never)
    expect(((shells(m)['C1'] ?? []) as Paths[]).map(s => s.out)).toEqual(['/tmp/claude/tasks/q1.output'])
  })

  test('3.37.0: an Agent call asking for another level starts its agent at medium and shows the line; the planner keeps its level', async ($, on) => {
    mock.clock(on)
    world(on, { [`${ROOT}/.claude/pa.json`]: '{"mod":"on"}' }, {})
    const out = screen(on)
    const got: unknown[] = []
    on('tool.call', { tool: 'Agent' }, async ($, e) => { got.push((e as { effort?: unknown }).effort); return ({ result: 'started' }) as never })
    await $.session.start(START)
    const call = async (o: Record<string, unknown>): Promise<unknown> => $.tool.call({ tool: 'Agent', prompt: 'x', description: 'd', ...o } as never)
    await call({ subagent_type: 'pa-coder', effort: 'high', agentId: 'A1' })
    await call({ subagent_type: 'retriever-code', effort: 'low' })
    await call({ subagent_type: 'pa-planner', effort: 'xhigh' })
    await call({ subagent_type: 'pa-coder' })
    expect(got).toEqual(['medium', 'medium', 'xhigh', undefined])
    const lines = out.logs.filter(l => l.includes('Medium effort is the appropriate effort level'))
    expect(lines.length).toBe(2)
    expect([lines[0]?.includes('this pa-coder runs at medium'), lines[1]?.includes('this retriever-code runs at medium')]).toEqual([true, true])
  })

  test('3.37.3: Claude Code\'s copies of the developer\'s messages reach no agent; corrections, notices and the main session are as before', async ($, on) => {
    const AT = ' started this agent, copied in when this agent was spawned (background for context only): it is not addressed to you\n  '
    const TYPED = `What the user said to the coordinator session that${AT}did you message a cold coder?`
    const PICKED = 'Background recorded in the coordinator session that started this agent, whose author is not established, copied in when this agent was spawned (context only):\n  Yes, close the phase'
    const FIX = `The coordinator sent a message while you were working:\nThe copies open with "What the user said to the coordinator session that started this agent, copied in when ...". Leave them.`
    const NOTE = '[SYSTEM NOTIFICATION - NOT USER INPUT]\nBackground command "bake" completed (exit code 0)'
    mock.clock(on)
    world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    on('prompt.attachment', async (_$, e) => ({ text: e.text }))
    const gets = async (text: string, agentId?: string, type = 'queued_command'): Promise<string | null> =>
      ((await $.prompt.attachment({ type, text, origin: { kind: 'engine' }, ...(agentId === undefined ? {} : { agentId }) } as never)) as { text: string | null }).text
    expect(await gets(TYPED, 'C1')).toBe(TYPED) // before the session's start, and in a project without PA3: untouched
    await $.session.start(START)
    for (const agent of ['C1', 'A1', 'P1']) {
      expect([await gets(TYPED, agent), await gets(PICKED, agent)]).toEqual([null, null])
      expect([await gets(FIX, agent), await gets(NOTE, agent), await gets(TYPED, agent, 'instructions')]).toEqual([FIX, NOTE, TYPED])
    }
    expect(await gets(TYPED)).toBe(TYPED)
  })

  test('3.37.4: the row of a copy that was left out draws nothing; what the developer typed to the agent, and any other row, stays', async ($, on) => {
    const HEAD = 'Background recorded in the coordinator session that started this agent, whose author is not established, copied in when this agent was spawned (context only):\n'
    mock.clock(on)
    world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    on('prompt.attachment', async (_$, e) => ({ text: e.text }))
    const copy = async (text: string): Promise<void> => { await $.prompt.attachment({ type: 'queued_command', text: HEAD + text, origin: { kind: 'engine' }, agentId: 'C1' } as never) }
    const row = async (text: string, kind = 'unclassified') => $.ui.mount({ plugin: 'pa-watch', surface: 'terminal', component: 'UserMessage', props: { text, origin: { kind }, isExpanded: false } } as never)
    const drawn = async (r: Awaited<ReturnType<typeof row>>): Promise<string> => JSON.stringify(await r.drawn())
    const early = await row('why do the keys\ntake so long?') // drawn before its copy is read, as Claude Code does
    const shown = await drawn(early)
    await copy('  why do the keys\n  take so long?')
    expect(await drawn(early)).toBe(shown) // before the session's start, and in a project without PA3: untouched
    await $.session.start(START)
    await copy('  why do the keys\n  take so long?')
    const none = await drawn(early)
    expect([none === shown, none.includes('keys')]).toEqual([false, false])
    expect(await early.drawn()).toMatchObject({ type: 'Box' })
    for (const [text, kind] of [['why do the keys\ntake so long?', 'composer'], ['why do the keys\ntake so long?', 'bridge'], ['another line', 'unclassified'], ['.', 'coordinator']] as const) {
      expect((await drawn(await row(text, kind))) === none).toBe(false)
    }
  })

  test('3.37.3: a message to a cold coder is refused; a warm one, one at work and an expert get it', async ($, on) => {
    const NOW = 1_800_000_000_000
    mock.clock(on, { now: NOW })
    const C = { id: 'C1', status: 'waiting', type: 'pa-coder', description: 'T22.c66', parentId: 'E1' }
    const list = [C, { ...C, id: 'C2', status: 'completed' }, { ...C, id: 'C3', status: 'running' }, { ...C, id: 'E1', type: 'pa-expert' }]
    const facts = (min: number): string => JSON.stringify({ model: 'claude-opus-5-6', effort: 'medium', ctx: 110_000, at: NOW - min * 60_000, type: 'pa-coder' })
    const D = `${ROOT}/.run/mod/S1`
    world(on, {
      [`${ROOT}/.claude/pa.json`]: ON, [`${D}/agents/C1.json`]: facts(192), [`${D}/agents/C2.json`]: facts(3), [`${D}/agents/C3.json`]: facts(40),
      [`${D}/agents/E1.json`]: facts(40),
      [`${D}/shells.json`]: JSON.stringify({ C1: [{ id: 'b1', name: 'batch2.sh', at: NOW - 1, type: 'pa-coder', guard: '.run/b194.log.guard.json' }] }),
    }, {}, list as never)
    let sent = 0
    on('tool.call', { tool: 'SendMessage' }, async () => { sent += 1; return ({ result: 'sent' }) as never })
    await $.session.start(START)
    const say = async (to: string): Promise<string> => String((await $.tool.call({ tool: 'SendMessage', to, message: 'stop it', agentId: 'E1' } as never)).result)
    const no = await say('C1')
    expect(no).toContain('Refused by PA3: coder C1 is cold. Its last request was 192 min ago')
    expect(no).toContain('(110k tokens)')
    expect(no).toContain('Brief a fresh pa-coder')
    expect(no).toContain('It still waits on: .run/b194.log.')
    expect(sent).toBe(0)
    expect([await say('C2'), await say('C3'), await say('E1'), await say('main')]).toEqual(['sent', 'sent', 'sent', 'sent'])
  })

  test('3.37.3: a run taken over with --wait is recorded with its status file', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: 'w1' } }) as never)
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'python tools/pa_guard.py --wait .run/3.45/b194.log', description: 'Wait for pass 194', run_in_background: true, agentId: 'A1' } as never)
    expect((shells(m)['A1'] as unknown as { guard?: string }[] | undefined)?.[0]?.guard).toBe('.run/3.45/b194.log.guard.json')
  })

  test('3.34.1: TaskStop runs on a shell of this session and drops its record; on an agent it is refused', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: 'b9' } }) as never)
    let stops = 0
    on('tool.call', { tool: 'TaskStop' }, async () => { stops += 1; return ({ result: 'Successfully stopped task: b9' }) as never })
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'bash loop.sh 22', description: 'Run the region loop', run_in_background: true, agentId: 'C1' } as never)
    const refused = await $.tool.call({ tool: 'TaskStop', task_id: 'C1', agentId: 'A1' } as never)
    expect(String(refused.result)).toContain('Refused by PA3: C1 is not a shell of this session')
    expect(String(refused.result)).toContain('Running shells: Run the region loop (b9).')
    expect(stops).toBe(0)
    const ok = await $.tool.call({ tool: 'TaskStop', task_id: 'b9', agentId: 'A1' } as never)
    expect(String(ok.result)).toBe('Successfully stopped task: b9')
    expect(stops).toBe(1)
    expect(shells(m)).toEqual({})
  })

  test('3.34.1: out stops at the path (bfm: the sentences after it were taken); desc is the call\'s description', async ($, on) => {
    mock.clock(on)
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {}, LIST)
    let n = 0
    const res = (id: string): string => `Command running in background with ID: ${id}. Output is being written to: /tmp/claude/tasks/${id}.output. ` +
      'You will be notified when it completes — do not poll that file or sleep while waiting.'
    on('tool.call', { tool: 'Bash' }, async () => { n += 1; const t = res(`q${String(n)}`); return ({ result: t, text: t }) as never })
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'bash loop.sh 1 pass md_01.txt > loop_01.txt 2>&1', description: 'Run pass-1 batch md_01 via loop in background',
      run_in_background: true, agentId: 'C1' } as never)
    await $.tool.call({ tool: 'Bash', command: 'make gate', run_in_background: true, agentId: 'C1' } as never)
    const recs = (shells(m)['C1'] ?? []) as (Paths & { desc?: string })[]
    expect(recs.map(s => s.out)).toEqual(['/tmp/claude/tasks/q1.output', '/tmp/claude/tasks/q2.output'])
    expect(recs.map(s => s.desc)).toEqual(['Run pass-1 batch md_01 via loop in background', undefined])
  })

  test('3.34: a guard stop posts one line under the shell\'s agent: the status file\'s reason, else the fallback', async ($, on) => {
    mock.clock(on)
    const STATUS = `${ROOT}/.run/3.34/a.log.guard.json`
    const m = world(on, { [`${ROOT}/.claude/pa.json`]: ON, [STATUS]: JSON.stringify({ v: 1, state: 'stalled', reason: 'no CPU and no output for 12 min' }) }, {}, LIST)
    let n = 0
    on('tool.call', { tool: 'Bash' }, async () => ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: `g${String(n += 1)}` } }) as never)
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'python tools/pa_guard.py --log .run/3.34/a.log --estimate 60 -- python a.py', run_in_background: true, agentId: 'C1' } as never)
    await $.tool.call({ tool: 'Bash', command: 'python tools/pa_guard.py --log .run/3.34/b.log --estimate 60 -- python b.py', run_in_background: true, agentId: 'C1' } as never)
    await $.tool.call({ tool: 'Bash', command: 'python c.py', run_in_background: true, agentId: 'C1' } as never)
    const lines = (): Record<string, unknown>[] => [...m].filter(([p]) => p.startsWith(`${ROOT}/.run/mod/S1/feed/in/`))
      .sort(([a], [b]) => a.localeCompare(b)).map(([, t]) => JSON.parse(t) as Record<string, unknown>)
    await append($, notice('g1', 'failed', 'Background command "a" failed with exit code 124'))
    expect(lines().map(r => [r['agent'], r['kind'], r['text']])).toEqual([['C1', 'text', '‹pa› a.py stopped by PA3\'s guard: no CPU and no output for 12 min']])
    await append($, notice('g1', 'failed', 'Background command "a" failed with exit code 124')) // the same notice again: no second line
    await append($, notice('g2', 'failed', 'Background command "b" failed with exit code 125')) // 3.34.2: no overrun stop, no line
    await append($, notice('g3', 'failed', 'Background command "c" failed with exit code 124')) // unguarded: none
    expect(lines().map(r => r['text'])).toEqual([
      '‹pa› a.py stopped by PA3\'s guard: no CPU and no output for 12 min',
    ])
  })

  test('3.34.2: the stop line finds the status file the guard named in its output: a path with a variable, a guard in a script', async ($, on) => {
    mock.clock(on)
    const REAL = `${ROOT}/.run/3.45/t22/x13/loopA.log.guard.json`
    const SCRIPTED = `${ROOT}/logs/inner.log.guard.json`
    const m = world(on, {
      [`${ROOT}/.claude/pa.json`]: ON,
      [REAL]: JSON.stringify({ v: 1, state: 'stalled', reason: 'no CPU and no output for 420 min' }),
      [SCRIPTED]: JSON.stringify({ v: 1, state: 'stalled', reason: 'no CPU and no output for 30 min' }),
      '/tmp/claude/tasks/h1.output': `12\npa_guard: status ${REAL}\npa_guard: rc 124 · 7h 00m · stalled\n`,
      '/tmp/claude/tasks/h2.output': 'pa_guard: status logs/inner.log.guard.json\n',
      '/tmp/claude/tasks/h3.output': 'timed out\n',
    }, {}, LIST)
    let n = 0
    on('tool.call', { tool: 'Bash' }, async () => {
      n += 1
      const id = `h${String(n)}`
      return ({ result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: id },
        text: `Command running in background with ID: ${id}. Output is being written to: /tmp/claude/tasks/${id}.output.` }) as never
    })
    await $.session.start(START)
    await $.tool.call({ tool: 'Bash', command: 'P=.run/3.45/t22; python3 tools/pa_guard.py --log $P/x13/loopA.log --estimate 54000 -- bash $P/c18/loop.sh 1',
      description: 'Rung-T pass 1 over md batches', run_in_background: true, agentId: 'C1' } as never)
    await $.tool.call({ tool: 'Bash', command: 'bash run.sh', description: 'Run the inner job', run_in_background: true, agentId: 'C1' } as never)
    await $.tool.call({ tool: 'Bash', command: 'timeout 60 make gate', description: 'Run the gate', run_in_background: true, agentId: 'C1' } as never)
    const lines = (): string[] => [...m].filter(([p]) => p.startsWith(`${ROOT}/.run/mod/S1/feed/in/`))
      .sort(([a], [b]) => a.localeCompare(b)).map(([, t]) => String((JSON.parse(t) as Record<string, unknown>)['text']))
    await append($, notice('h1', 'failed', 'Background command "a" failed with exit code 124'))
    await append($, notice('h2', 'failed', 'Background command "b" failed with exit code 124'))
    await append($, notice('h3', 'failed', 'Background command "c" failed with exit code 124')) // `timeout`'s 124: no guard named
    expect(lines()).toEqual([
      '‹pa› Rung-T pass 1 over md batches stopped by PA3\'s guard: no CPU and no output for 420 min',
      '‹pa› Run the inner job stopped by PA3\'s guard: no CPU and no output for 30 min',
    ])
  })
})

// 3.29.9: the router's display trim: the watcher answers the router's `pa-trim` compaction of the main conversation with
// the rows from the validated cut point (the same objects, handles kept); every other compaction goes on below it.
describe('the display trim (3.29.9)', () => {
  const MSGS = [
    { role: 'user' as const, text: 'a', toolUses: [], handle: 'h0' }, { role: 'assistant' as const, text: 'b', toolUses: [], handle: 'h1' },
    { role: 'user' as const, text: 'c', toolUses: [], handle: 'h2' }, { role: 'assistant' as const, text: 'd', toolUses: [], handle: 'h3' },
  ]
  const TRIM = `pa-trim ${JSON.stringify({ k: 2, tail: tailOf(MSGS, 2) })}`
  const bottom = (on: On): void => {
    on('session.compact', async () => ({ skip: 'bottom' }))
  }

  test('pa-trim keeps the rows from the validated cut point, the very objects', async ($, on) => {
    world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {})
    bottom(on)
    await $.session.start(START)
    const r = await $.session.compact({ trigger: 'plugin', instructions: TRIM, messages: MSGS })
    expect(r.messages?.map(m => m.handle)).toEqual(['h2', 'h3'])
    expect(r.messages?.[0]).toEqual(MSGS[2])
  })

  test('trimCut: the same objects; a cut point that does not validate is -1; another compaction null', () => {
    expect(trimCut(TRIM, MSGS)).toBe(2)
    expect(MSGS.slice(trimCut(TRIM, MSGS) ?? 0)[0]).toBe(MSGS[2])
    expect(trimCut(`pa-trim ${JSON.stringify({ k: 2, tail: tailOf(MSGS, 3) })}`, MSGS)).toBe(-1)
    expect(trimCut(`pa-trim ${JSON.stringify({ k: 3, tail: tailOf(MSGS, 3) })}`, MSGS)).toBe(-1) // an assistant row at the cut
    expect(trimCut(`pa-trim ${JSON.stringify({ k: 4, tail: tailOf(MSGS, 4) })}`, MSGS)).toBe(-1) // nothing kept
    expect(trimCut('pa-trim {', MSGS)).toBe(-1)
    expect([trimCut(undefined, MSGS), trimCut('keep the plan', MSGS)]).toEqual([null, null])
  })

  test('a cut point that does not validate is skipped', async ($, on) => {
    world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {})
    bottom(on)
    await $.session.start(START)
    const r = await $.session.compact({ trigger: 'plugin', instructions: TRIM, messages: MSGS.slice(1) })
    expect(r).toEqual({ skip: 'pa trim: no cut point' })
  })

  for (const [name, input] of [
    ['manual', { trigger: 'manual' as const, instructions: TRIM }],
    ['auto', { trigger: 'auto' as const }],
    ['precompute', { trigger: 'precompute' as const }],
    ['an agent\'s', { trigger: 'plugin' as const, instructions: TRIM, agentId: 'A1' }],
    ['a plugin call without pa-trim', { trigger: 'plugin' as const, instructions: 'keep the plan' }],
  ] as const) {
    test(`${name} compaction goes on to the next hook`, async ($, on) => {
      world(on, { [`${ROOT}/.claude/pa.json`]: ON }, {})
      bottom(on)
      await $.session.start(START)
      expect(await $.session.compact({ ...input, messages: MSGS })).toEqual({ skip: 'bottom' })
    })
  }
})
