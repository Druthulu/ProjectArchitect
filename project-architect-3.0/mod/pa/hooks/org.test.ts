// 3.36.6 (GitHub #28): PA3 installed as the organization's, as the wiki's Team-and-Enterprise page has the admin set it
// (managed `appendPlugins`): this file loads the router in the `append` tier, beneath Claude Code's built-in guard and
// out of the user tier the guard sends its events past. The guard's events then reach the mod: no refusal, and its
// compaction veto stands. The kit hands hooks resolved host paths (`Z:\r\...` on Windows); the map keys are `/r/...`.
import { describe, expect, mock, type Plugin, test, tier } from 'claude-code/testing'
import type { On } from 'claude-code'

tier('append')

const ROOT = '/r'
const BASE = `${ROOT}/.run/mod`
const ON = '{"mod":"on","warmer":"off","upgrade":"ask","external":{"remind":false}}'
const norm = (p: string): string => p.replace(/\\/g, '/').replace(/^[A-Za-z]:/, '')
const ISTART = { cwd: ROOT, surface: null, isInteractive: true } as const
const MSGS = [{ role: 'user' as const, text: 'hi', toolUses: [] }]

/** Claude Code's built-in guard where it is seated (a Team or Enterprise login, managed settings): it sends these
 * events past the user tier, the mods a person installs; an organization's mods still get them. */
const GUARD: Plugin = {
  name: 'cc-plugin-sec-default',
  tier: 'prepend',
  register(on) {
    on('settings.read', async ($, e, next) => next.to(e, 'append'))
    on('session.compact', async ($, e, next) => next.to(e, 'append'))
  },
}

/** The world beneath the plugins: files, the session, and quiet answers for what an interactive start raises. */
function world(on: On, files: Record<string, string>): Map<string, string> {
  const m = new Map(Object.entries(files))
  mock.env(on, {})
  on('session.root', async () => ({ value: ROOT }))
  on('session.id', async () => ({ value: 'S1' }))
  on('session.version', async () => ({ value: { version: '2.1.337', base: '2.1.337' } }))
  on('fs.read', async ($, e) => {
    const t = m.get(norm(e.path))
    return t === undefined ? { deny: `ENOENT ${norm(e.path)}` } : { value: t }
  })
  on('fs.write', async ($, e) => {
    m.set(norm(e.path), e.text)
    return { value: undefined }
  })
  on('fs.exists', async ($, e) => ({ value: [...m.keys()].some(p => p === norm(e.path) || p.startsWith(`${norm(e.path)}/`)) }))
  on('fs.list', async () => ({ value: [] }))
  on('session.start', async () => ({ cwd: ROOT }))
  on('session.compact', async () => ({ skip: 'bottom' }))
  on('classic.SessionStart', async () => ({}))
  on('settings.read', async () => ({ value: {} }))
  on('process.run', async () => ({ value: { exitCode: 2, stdout: '', stderr: 'invalid choice' } }))
  on('agent.list', async () => ({ value: [] }))
  return m
}

describe('3.36.6: PA3 as the organization\'s (managed appendPlugins)', () => {
  test('the guard is seated, and the mod runs: no refusal, its compaction veto stands', { plugins: [GUARD] }, async ($, on) => {
    const clock = mock.clock(on, { now: 100_000 })
    const files = world(on, { [`${ROOT}/.claude/pa.json`]: ON })
    await $.session.start(ISTART)
    await clock.advance(1_000)
    expect(files.has(`${BASE}/S1/state.json`)).toBe(true)
    expect(await $.session.compact({ trigger: 'manual', messages: MSGS })).toEqual({ skip: 'PA 3.2: the journal replaces compaction' })
    expect(await $.session.compact({ trigger: 'auto', messages: MSGS })).toEqual({ skip: 'PA 3.2: the journal replaces compaction' })
  })
})
