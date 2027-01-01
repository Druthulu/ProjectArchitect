// The partner's eight tools `mcp__pa-watch__<name>` (agents/pa-claude.md, "The mod's tools"): their specs, input checks,
// and the inbox request each good call becomes. `requestName` is a copy of the router's mod/pa/hooks/inbox.ts naming,
// kept identical (plugins never import across each other); the same test vectors pin both. Pure.

export type ToolName = 'plan' | 'ask' | 'topic' | 'release' | 'plan_edit' | 'steer' | 'cleanup' | 'drive'

export const TOOL_NAMES: readonly ToolName[] = ['plan', 'ask', 'topic', 'release', 'plan_edit', 'steer', 'cleanup', 'drive']

const LATER = 'Returns at once; the answer arrives later as a message, so end your turn after calling it.'
/** 3.23 T13d.c3: release, plan_edit and steer send no confirmation that only says done. */
const QUIET = 'Returns at once and is taken; a message follows only when it is refused or changes the outcome, so end your turn after calling it.'
const QUIET_KINDS: readonly string[] = ['release', 'plan_edit', 'steer', 'drive']
const NO_REPLY = 'Returns at once; no reply follows.'

/** What `$.tool.register` takes for each tool. */
export const TOOL_SPECS: readonly { name: ToolName; description: string; inputSchema: Record<string, unknown> }[] = [
  {
    name: 'plan',
    description: `Presents the plan file at \`path\` to the developer in the plan-mode view. \`kind\` generation or phase: on approval the mod installs and commits it (a phase plan's \`rules\` and \`candidates\` lines are put to the developer one by one; an entry's lines after its first are its note in simple English, drawn as a card before its picker); a phase plan sent while REPLAN.md sits beside the approved plan is not shown: it is installed at the next task boundary; adhoc (the default): any other plan. ${LATER}`,
    inputSchema: {
      type: 'object',
      properties: {
        path: { type: 'string' }, kind: { type: 'string', enum: ['generation', 'phase', 'adhoc'] }, title: { type: 'string' },
        rules: { type: 'array', items: { type: 'string' } }, candidates: { type: 'array', items: { type: 'string' } },
      },
      required: ['path'],
    },
  },
  {
    name: 'ask',
    description: `Puts 2-4 short options to the developer as a picker; the choice is their option, their own words, or dismissed. ${LATER}`,
    inputSchema: {
      type: 'object',
      properties: { question: { type: 'string' }, options: { type: 'array', items: { type: 'string' }, minItems: 2, maxItems: 4 } },
      required: ['question', 'options'],
    },
  },
  {
    name: 'topic',
    description: `The conversation has turned to a new subject; the mod files the topic you are leaving, then the next message goes to a fresh Claude seeded from the journal. ${NO_REPLY}`,
    inputSchema: { type: 'object', properties: { summary: { type: 'string' } } },
  },
  {
    name: 'release',
    description: `Ends the hold you name (talk, report: your review of a finished task's closing report, with its outcome as the note, review, question with a note for the expert, close with your phase report as the note, which the mod keeps as the phase's recap, stopped: the developer's stopped task resumed with the note, or started over with fresh: true; generation: the next generation's start, when the developer asks for it in this session; session: the loop waiting since this session began, when the developer wants it to go on; update: the PA3 update the mod found, installed at the next safe point (agents at work park briefly), when the developer says in any words that they want it (after a failed update: tried again); skip-update: after a failed PA3 update, work goes on without it for this session, when the developer says in any words to go on without updating; batch, in coop: the tasks in \`tasks\` run, once you and the developer have locked them in), so plan work may continue. ${QUIET}`,
    inputSchema: {
      type: 'object',
      properties: { hold: { type: 'string', enum: ['talk', 'report', 'review', 'question', 'close', 'stopped', 'generation', 'session', 'update', 'skip-update', 'batch'] }, note: { type: 'string' }, fresh: { type: 'boolean' }, tasks: { type: 'array', items: { type: 'string' } } },
      required: ['hold'],
    },
  },
  {
    name: 'plan_edit',
    description: `A plan change, as the exact arguments of a tools/plan_edit.py call: during a review or question stop it is a decision, applied at once; outside one, a task added, moved or marked (other than the running one) is in the plan at once, any other change at the next task boundary. Refused, or applied but not committed: a refused: or applied: line. ${QUIET}`,
    inputSchema: { type: 'object', properties: { command: { type: 'string' }, why: { type: 'string' } }, required: ['command'] },
  },
  {
    name: 'steer',
    description: `A developer's correction for the running plan task \`task\` (T<n>), relayed to its expert, which tells its own coder what to stop, keep or undo; nothing is stopped. \`pause: true\` when the developer asks the work to pause (finish what runs, start nothing new): the pause is kept across a restart; \`pause: false\` when they want it to go on. Refused: a refused: line. ${QUIET}`,
    inputSchema: { type: 'object', properties: { task: { type: 'string' }, text: { type: 'string' }, pause: { type: 'boolean' } }, required: ['task', 'text'] },
  },
  {
    name: 'drive',
    description: `Sets the project's drive (.claude/pa.json), when the developer says so in any words: autopilot, tasks run up to the close question; coop, talk is the default and only a batch you two lock in runs. Read at the next task boundary, no restart. Refused: a refused: line. ${QUIET}`,
    inputSchema: { type: 'object', properties: { value: { type: 'string', enum: ['autopilot', 'coop'] } }, required: ['value'] },
  },
  {
    name: 'cleanup',
    description: `Deletes what a .run/ cleanup listed. Its steps are in templates/RUN_CLEANUP.md: read them first. Write the exact items to delete as {"paths": [...]} (paths inside .run/) to .run/mod/cleanup.json; this call has the mod check them, ask the developer with its own picker, and on their yes delete exactly those items. \`summary\`: one line for the picker (count and size). ${LATER}`,
    inputSchema: { type: 'object', properties: { summary: { type: 'string' } } },
  },
]

type Obj = Record<string, unknown>

function field(input: Obj, key: string, required: boolean): string | null {
  const v = input[key]
  if (v === undefined) {
    return required ? `${key} is required` : null
  }
  if (typeof v !== 'string') {
    return `${key} must be a string`
  }
  return required && v.trim() === '' ? `${key} is empty` : null
}

function lines(input: Obj, key: string): string | null {
  const v = input[key]
  return v === undefined || (Array.isArray(v) && v.every(x => typeof x === 'string')) ? null : `${key} must be an array of strings`
}

/** Why the input is bad, or null when it is good. */
export function validateInput(name: string, input: unknown): string | null {
  if (typeof input !== 'object' || input === null || Array.isArray(input)) {
    return 'input must be an object'
  }
  const o = input as Obj
  switch (name) {
    case 'plan': {
      const k = o['kind']
      if (k !== undefined && !['generation', 'phase', 'adhoc'].includes(String(k))) {
        return 'kind must be generation, phase or adhoc'
      }
      return field(o, 'path', true) ?? field(o, 'title', false) ?? lines(o, 'rules') ?? lines(o, 'candidates')
    }
    case 'ask': {
      const q = field(o, 'question', true)
      if (q !== null) {
        return q
      }
      const opts = o['options']
      if (!Array.isArray(opts) || opts.length < 2 || opts.length > 4) {
        return 'options must be 2-4 strings'
      }
      return opts.every(x => typeof x === 'string' && x.trim() !== '') ? null : 'options must be non-empty strings'
    }
    case 'topic':
      return field(o, 'summary', false)
    case 'release': {
      const h = field(o, 'hold', true)
      if (h !== null) {
        return h
      }
      if (o['fresh'] !== undefined && typeof o['fresh'] !== 'boolean') {
        return 'fresh must be a boolean'
      }
      if (o['hold'] === 'batch' && !(Array.isArray(o['tasks']) && o['tasks'].length > 0 && o['tasks'].every(x => typeof x === 'string' && x.trim() !== ''))) {
        return 'tasks must be a non-empty list of task ids'
      }
      if (o['hold'] === 'window') { // 3.38.0 (GitHub #33): said as what it is, not as an unknown name
        return "window is the pause at a usage limit: it ends by itself at the reset, and release can't end it. At the weekly limit the developer can " +
          'have the work go on with Anthropic Usage Credits (`pa_ledger.py limits set --credits yes`), and it then goes on by itself'
      }
      return ['talk', 'report', 'review', 'question', 'close', 'stopped', 'generation', 'session', 'update', 'skip-update', 'batch'].includes(String(o['hold'])) ? field(o, 'note', false) : 'hold must be talk, review, question, close, stopped, generation, session, update, skip-update or batch'
    }
    case 'plan_edit':
      return field(o, 'command', true) ?? field(o, 'why', false)
    case 'drive':
      return o['value'] === 'autopilot' || o['value'] === 'coop' ? null : 'value must be autopilot or coop'
    case 'cleanup':
      return field(o, 'summary', false)
    case 'steer':
      if (o['pause'] !== undefined && typeof o['pause'] !== 'boolean') {
        return 'pause must be a boolean'
      }
      return field(o, 'task', true) ?? field(o, 'text', true)
    default:
      return `unknown tool ${name}`
  }
}

/** The tool's own arguments of a `tool.call` envelope (they are spread beside `tool`, `tool_use_id`, `agentId`). */
export function argsOf(e: Readonly<Obj>): Obj {
  const out: Obj = {}
  for (const [k, v] of Object.entries(e)) {
    if (k !== 'tool' && k !== 'tool_use_id' && k !== 'agentId' && k !== 'consent') {
      out[k] = v
    }
  }
  return out
}

const KIND = /^[a-z][a-z0-9_]*$/

/** The file name of a request; its id is the name without `.json` (copy of the router's). */
export function requestName(ms: number, seq: number, kind: string): string {
  if (!KIND.test(kind)) {
    throw new Error(`bad request kind: ${kind}`)
  }
  return `${String(ms)}-${String(seq)}-${kind}.json`
}

/** The request body the router's drain parses: `{id, kind, caller, input, at}`. */
export function requestBody(id: string, kind: string, caller: string, input: unknown, at: number): string {
  return JSON.stringify({ id, kind, caller, input, at }, null, 1)
}

/** The tool's answer to a queued request. 3.34.1: a release names the holds left after it (`left`, from loop.json at the
 * call; undefined when unread): bfm 2026-12-02, Claude released `question` to resume work, missed `talk`, and nothing ran. */
export function queuedReply(kind: string, id: string, left?: readonly string[]): string {
  if (kind === 'release' && left !== undefined) {
    if (left.includes('window')) { // 3.38.0: the one hold no release ends
      const more = left.filter(h => h !== 'window')
      return `queued ${kind} ${id}; the work still waits for the usage limit's reset and then goes on by itself` +
        `${more.length === 0 ? '' : `; holds left beside it: ${more.join(', ')} (release one too if the work should go on then)`} — end your turn now`
    }
    return left.length === 0
      ? `queued ${kind} ${id}; no hold is left after it; a message follows only if it is refused or changes the outcome — end your turn now`
      : `queued ${kind} ${id}; holds left after it: ${left.join(', ')}; a message follows only if it is refused or changes the outcome — ` +
        `release a hold left too if the work should go on, else end your turn now`
  }
  return kind === 'topic'
    ? `queued ${kind} ${id}; no reply will follow`
    : QUIET_KINDS.includes(kind)
      ? `queued ${kind} ${id}; a message follows only if it is refused or changes the outcome — end your turn now`
      : `queued ${kind} ${id}; the answer arrives later as a message — end your turn now`
}

/** 3.34.1: the holds loop.json lists (`.run/mod/loop.json`, pa loop.ts LOOP_FILE), less the one released; undefined
 * when the file can't be read. */
export function holdsLeft(loopText: string | null, released: unknown): string[] | undefined {
  if (loopText === null) {
    return undefined
  }
  try {
    const o = JSON.parse(loopText) as { holds?: unknown }
    const holds = Array.isArray(o.holds) ? o.holds.filter((h): h is string => typeof h === 'string') : []
    return holds.filter(h => h !== released)
  } catch {
    return undefined
  }
}

/** A tool call's arguments in at most `n` characters, for the stream facts. */
export function argSummary(args: unknown, n = 120): string {
  let text: string
  try {
    text = JSON.stringify(args) ?? ''
  } catch {
    text = String(args)
  }
  return text.length > n ? `${text.slice(0, n - 1)}…` : text
}
