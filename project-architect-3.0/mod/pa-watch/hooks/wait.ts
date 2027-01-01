// 3.40.0: how long an agent with a 5-minute cache may wait inside one reply. A foreground command keeps the reply open, so no
// keep-warm ping reaches the agent; past the cache's life its next request writes its whole context again (bfm 2026-12-22 to
// 12-29: 148 such rewrites, 32 million tokens). So its time limit ends before the cache does: Claude Code then moves the
// command to the background, where it runs on, and its end wakes the agent. Measured there, from one request's start to the
// next one's: 0 of 290 cold up to 310 s, about half after.

/** The agents whose cache lives 5 minutes and who have Bash (agents/*.md `cacheTtl: 5m`; tests/test_agents_wait.py holds the two together). */
export const SHORT_CACHE: readonly string[] = ['pa-coder', 'auditor', 'memory-curator']
/** The longest a reply waits on its commands, from its request's start. */
export const WAIT_MS = 285_000
/** What a later command of the same reply still gets when the earlier ones used the time up. */
export const WAIT_MIN_MS = 15_000
/** Claude Code's limit for a call that names none (settings: BASH_DEFAULT_TIMEOUT_MS). */
const DEFAULT_MS = 600_000

/** A reply's wait: its request's start, and the command of it that was moved to the background ('' none). */
export type Wait = { at: number; moved: string }

/** The time limit a foreground command gets in a reply whose request started at `at`; null when its own is short enough. */
export function waitLimit(at: number, now: number, asked: unknown): number | null {
  const own = typeof asked === 'number' && asked > 0 ? asked : DEFAULT_MS
  const left = Math.max(WAIT_MIN_MS, WAIT_MS - Math.max(0, now - at))
  return own <= left ? null : left
}

/** Why a later command of the same reply did not run: the one before it goes on in the background, its results unfinished. */
export const heldBack = (id: string): string =>
  `Not run: the command before it in this reply is still running (${id}), moved to the background before your cache runs out. ` +
  'End your turn without handing back; its end wakes you. Then run this one. Start a command you expect to take over 4 minutes with run_in_background, under tools/pa_guard.py.'
