// 3.40.0: the wait limit of an agent with a 5-minute cache (wait.ts).
import { describe, expect, test } from 'claude-code/testing'

import { heldBack, WAIT_MIN_MS, WAIT_MS, waitLimit } from './wait'

describe('the wait limit (3.40.0)', () => {
  test('a command gets what is left of the reply, never more than it asked for', async () => {
    expect(waitLimit(0, 9_000, undefined)).toBe(WAIT_MS - 9_000) // no limit of its own: Claude Code's 10 minutes
    expect(waitLimit(0, 9_000, 1_200_000)).toBe(WAIT_MS - 9_000)
    expect(waitLimit(0, 9_000, 120_000)).toBe(null)
    expect(waitLimit(0, 200_000, 120_000)).toBe(WAIT_MS - 200_000) // earlier commands of the reply count
    expect(waitLimit(0, 400_000, 120_000)).toBe(WAIT_MIN_MS)
    expect(waitLimit(0, 400_000, 5_000)).toBe(null)
    expect(waitLimit(50_000, 0, undefined)).toBe(WAIT_MS) // a clock set back
  })

  test('a later command says what it waits for', async () => {
    expect(heldBack('b7')).toContain('the command before it in this reply is still running (b7)')
  })
})
