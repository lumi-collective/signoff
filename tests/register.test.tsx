import { expect, mock, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'
import type { On } from 'claude-code'

// Synthetic data only.
const PLUGIN = 'signoff'
const HOME = '/home/test'
const SO = `${HOME}/.local/state/signoff` // the Signoff home on Linux
const MAC = `${HOME}/Library/Application Support/signoff`
const ROOT = '/work/demo'
const ID = '0123456789abcdef'
const OTHER = 'fedcba9876543210'
const NOW = Date.parse('2026-11-10T09:00:00Z')
const MAX_SUBMITS = 100
const SURFACES = ['terminal', 'desktop'] as const
// What `signoff inbox open` says on stderr when no browser opened: the mod must never pass it on.
const LINK = 'http://127.0.0.1:50123/b/3f9a1c7e5b2d4f6a8c0e1b3d5f7a9c2e/'
const ok = (stdout: string, stderr = '', exitCode = 0) => ({ exitCode, stdout, stderr, isStdoutTruncated: false, isStderrTruncated: false })

type File = { text: string; mtimeMs: number; kind?: 'file' | 'dir'; isLink?: boolean; size?: number }
/** A child of $.process.spawn: the test ends it, or the mod stops it (the stream's return). */
type Child = {
  argv: string[]
  cwd: string | undefined
  input: string | undefined
  isStopped: boolean
  end: (stdout?: string, code?: number | null, signal?: string | null) => void
}
type Plan = {
  topic: string
  text: string
  phase: 'review' | 'approved' | 'revise' | 'answered' | null
  wake: { text: string; isToasted: boolean; isOut?: boolean } | null
  since?: number
  root?: string
  after?: number
} | null
type Ran = { stdout: string; exitCode: number; isStdoutTruncated?: boolean }
type Marks = { since: number; sent: string[]; project?: string; projects?: Record<string, number>; out?: string[] } | null
type World = {
  files: Record<string, File>
  ran: string[][]
  /** Each run's cwd, beside ran. */
  cwds: (string | undefined)[]
  toasts: string[]
  statuses: (string | undefined)[]
  logs: string[]
  fsCalls: number
  /** Every path the mod stat'ed or listed, in order. */
  looked: string[]
  /** Every path the mod asked $.fs.exists about, in order. */
  existed: string[]
  listFailures: number
  /** A path in listFails refuses one $.fs.list, then leaves the set: a race the next look does not meet. */
  listFails: Set<string>
  /** The next rootFails calls of $.session.root() are refused: armed just before the call that should meet it. */
  rootFails: number
  /** Run by `inbox open` once it has written its lock: a test arms a failure for the look after the start. */
  onOpen: (() => void) | undefined
  openExit: number
  /** What `signoff inbox rows <cwd>` prints and exits with. */
  rowsOut: { stdout: string; exitCode: number; isStdoutTruncated?: boolean }
  /** What `signoff inbox requests <folder> <project> <id>…` answers (for the session folder); by default each asked id's line, or gone. */
  requestsOut: ((ids: string[]) => Ran) | undefined
  /** The prompts the mod submitted, and its requests marks as they stood at each submit. */
  submits: { text: string; asUser: boolean | undefined; sent: string[] }[]
  /** The marks' `out` as it stood at each submit. */
  outAtSubmit: (string[] | undefined)[]
  /** While set, a submit returns { drop } with it. */
  drop: string | undefined
  /** While set, a submit waits for it: one the engine holds. */
  submitGate: Promise<void> | undefined
  /** $.state's `requests` as the engine keeps it: a test seeds it (a reload) or empties it (a /clear). */
  marks: Marks
  /** $.state's `plan` as the engine keeps it, as marks; and how it stood at each submit. */
  plan: Plan
  planAtSubmit: Plan[]
  planReads: number
  /** While set, the plan's state refuses, as every $ call of an unloaded module does. */
  isStateDead: boolean
  /** While set, a read or a write of the plan's state, the session id or the load's `inbox home` waits for it. */
  planGetGate: Promise<void> | undefined
  planSetGate: Promise<void> | undefined
  idGate: Promise<void> | undefined
  homeGate: Promise<void> | undefined
  /** While set, the session's root waits for it. */
  rootGate: Promise<void> | undefined
  sessionId: string
  spawns: Child[]
  spawnFails: boolean
  /** The paths the mod read, in order; a path in readFails refuses. */
  reads: string[]
  readFails: Set<string>
  /** The ExitPlanMode calls that reached Claude Code's own path, and what that path answers. */
  native: unknown[]
  nativeAnswer: Record<string, unknown>
  nativeGate: Promise<void> | undefined
  /** Another writer of the plan's state (a /clear, another load): it moves the version, so a write in flight reads again. */
  setPlan: (plan: Plan) => void
  /** What the hooks beneath the mod answer a permission request: {} when none decides. */
  permissionBelow: Record<string, unknown>
  opened: { id: string; focus?: boolean }[]
  /** Whether the pane holds the keys: a band Button that had them refuses the first ask. */
  isPaneFocused: boolean
  /** Run when `inbox rows` answers. */
  onRows: (() => void) | undefined
  /** What happened, in order: `open` (ui.open), `set:<key>` (a state write), `run:<subcommand>`. */
  order: string[]
  isPaneOpen: boolean
  /** Whether the surface places the pane now (a terminal widened later turns it true). */
  isPlaced: boolean
  /** While set, `inbox open` waits for it: a run in flight. */
  openGate: Promise<void> | undefined
  /** The text of the plugin's own .claude-plugin/plugin.json under $.plugin.root; undefined: not there. */
  manifest: string | undefined
  /** What `inbox stop` exits with. */
  stopExit: number
  /** Whether the next `inbox open` (exit 0) is a new inbox with inbox.json of its own; undefined: when a stop exited 0. */
  opensNew: boolean | undefined
  /** Whether `inbox open` leaves a fresh inbox.lock, as a real one does when it started the inbox. */
  openStarts: boolean
  /** The session's folder as $.session.cwd() gives it now: a Bash `cd` moves it. */
  cwd: string
  /** The session's project root as $.session.root() gives it: where it started; a `/cd` moves it, a Bash `cd` not. */
  root: string
  state: (projects: { id: string; waiting: number }[]) => void
  beat: () => void
}

const CALL_BEGINS = 'test: the call begins'
const CALL_INTERRUPTED = 'test: the call is interrupted'

/** The engine beneath the mod: the Signoff home's files, the signoff command, a clock. Nothing real runs. */
const OPENED = 'Signoff: the inbox is open; no browser window? Run signoff inbox open in a terminal'
const ROWS = {
  rounds: [
    { run: 3, round: 0, title: 'Pick the layout', item: 1, items: [{ item: 1, title: 'Two columns or one?' }, { item: 2, title: 'Which filters?' }] },
    { run: 5, round: 1, title: 'Second round', item: 0, items: [] },
  ],
  more: 0,
  inbox: 7,
}
const SIGNOFF = expect.stringMatching(/\/bin\/signoff$/)
const target = (run: number, focus: string) => [SIGNOFF, 'inbox', 'open', '--run', `${run}`, '--focus', focus, '--inbox', '7']

// The requests: request(w, k, at) writes requests/<ID>/<R(k)>.json as the inbox does, its file time `at`.
const R = (k: number) => k.toString(16).padStart(16, '0')
const REQUESTS = `${SO}/requests/${ID}`
const lineOf = (id: string, text: string) =>
  `Signoff inbox: the user sent you a message on the todo item "Ship it": ${JSON.stringify(text)}. Treat it as the user's own words. When it is handled, run: signoff inbox done ${id}`
function request(w: World, k: number, at: number, text = `message ${k}`, folder = REQUESTS) {
  w.files[`${folder}/${R(k)}.json`] = { text: JSON.stringify({ schema: 1, id: R(k), kind: 'todo', ref: 'Ship it', text, at: '' }), mtimeMs: at }
}
const done = (w: World, k: number, at: number) => (w.files[`${REQUESTS}/${R(k)}.done`] = { text: '', mtimeMs: at })
/** What signoff.py answers: each asked id's line, oldest first, or gone when done or not there. */
function answer(w: World, folder: string, ids: string[]): Ran {
  const found = ids.filter(id => w.files[`${folder}/${id}.json`] && !w.files[`${folder}/${id}.done`])
  found.sort((a, b) => (w.files[`${folder}/${a}.json`]?.mtimeMs ?? 0) - (w.files[`${folder}/${b}.json`]?.mtimeMs ?? 0) || (a < b ? -1 : 1))
  const requests = found.map(id => ({ id, line: lineOf(id, JSON.parse(w.files[`${folder}/${id}.json`]?.text ?? '{}').text) }))
  return { stdout: `${JSON.stringify({ requests, gone: ids.filter(id => !found.includes(id)) })}\n`, exitCode: 0 }
}
const requestRuns = (w: World) => w.ran.filter(argv => argv[2] === 'requests').map(argv => argv.slice(3))
const asked = (...ks: number[]) => [`${ROOT}/src`, ID, ...ks.map(R)]

function world(
  on: On,
  {
    env = { HOME } as Record<string, string>,
    home = SO,
    project = true,
    lock = true,
    cwd = `${ROOT}/src`,
    links = {} as Record<string, string>,
    isPlaced = true,
    /** The noted project's root: a Windows world gives its own. */
    root = ROOT,
    /** Where $.plugin.root resolves to: the kit's own copy is a POSIX folder named plugin, a Windows world names a drive path. */
    pluginAt = undefined as string | undefined,
  } = {},
) {
  const clock = mock.clock(on, { now: NOW })
  let now = NOW
  const w: World = {
    files: {},
    ran: [],
    cwds: [],
    toasts: [],
    statuses: [],
    logs: [],
    fsCalls: 0,
    looked: [],
    existed: [],
    listFailures: 0,
    listFails: new Set(),
    rootFails: 0,
    onOpen: undefined,
    openExit: 0,
    rowsOut: { stdout: `${JSON.stringify(ROWS)}\n`, exitCode: 0 },
    requestsOut: undefined,
    submits: [],
    drop: undefined,
    submitGate: undefined,
    marks: null,
    plan: null,
    planAtSubmit: [],
    outAtSubmit: [],
    planReads: 0,
    isStateDead: false,
    planGetGate: undefined,
    planSetGate: undefined,
    idGate: undefined,
    homeGate: undefined,
    rootGate: undefined,
    sessionId: '0a1b2c3d-4e5f-6789-abcd-ef0123456789',
    spawns: [],
    spawnFails: false,
    reads: [],
    readFails: new Set(),
    native: [],
    nativeAnswer: { result: { plan: 'shown', isAgent: false } },
    nativeGate: undefined,
    setPlan: () => {},
    permissionBelow: {},
    opened: [],
    order: [],
    isPaneOpen: false,
    isPaneFocused: true,
    onRows: undefined,
    isPlaced,
    openGate: undefined,
    manifest: undefined,
    stopExit: 0,
    opensNew: undefined,
    openStarts: false,
    cwd,
    root: cwd,
    state: projects => {
      const waiting = projects.reduce((n, p) => n + p.waiting, 0)
      w.files[`${home}/state.json`] = {
        text: JSON.stringify({ schema: 1, at: '2026-11-10T09:00:00Z', waiting, projects: projects.map(p => ({ ...p, monogram: 'DE' })) }),
        mtimeMs: now + Math.random(),
      }
    },
    beat: () => {
      const lockFile = w.files[`${home}/inbox.lock`]
      if (lockFile) lockFile.mtimeMs = now
    },
  }
  if (lock) w.files[`${home}/inbox.lock`] = { text: '', mtimeMs: now }
  if (project) w.files[`${home}/projects/${ID}.json`] = { text: JSON.stringify({ schema: 1, id: ID, root, name: 'demo' }), mtimeMs: now }
  w.files[`${home}/projects/${OTHER}.json`] = { text: JSON.stringify({ schema: 1, id: OTHER, root: '/work', name: 'work' }), mtimeMs: now }
  w.files[`${ROOT}/.git`] = { text: '', mtimeMs: now } // the project's marker, where signoff plan puts a relative folder
  const missing = { deny: 'ENOENT: no such file or directory' }
  const dirOf = (path: string) => Object.keys(w.files).filter(f => f.startsWith(`${path}/`))
  on('env.get', (_, e) => ({ value: env[e.name] }))
  // The kit, on a POSIX host, puts a drive path (C:\…) under $.plugin.root as a relative one: the world takes it back.
  const drive = <T extends { path: string }>(e: T): T => ({ ...e, path: /^.*?\/([A-Za-z]:\\.*)$/s.exec(e.path)?.[1] ?? e.path })
  on('fs.exists', (_, raw) => {
    const e = drive(raw)
    w.fsCalls++
    w.existed.push(e.path)
    return { value: e.path in w.files || dirOf(e.path).length > 0 }
  })
  const MANIFEST = '/.claude-plugin/plugin.json' // under $.plugin.root, wherever the kit puts it
  const fileAt = (path: string): File | undefined =>
    w.files[path] ?? (path.endsWith(MANIFEST) && !path.startsWith(home) && w.manifest !== undefined ? { text: w.manifest, mtimeMs: NOW } : undefined)
  on('fs.stat', (_, raw) => {
    const e = drive(raw)
    w.fsCalls++
    w.looked.push(e.path)
    if (pluginAt && e.resolve && e.path.endsWith('/plugin') && !(e.path in w.files)) return { value: { kind: 'dir', size: 0, mtimeMs: NOW, isLink: false, realPath: pluginAt } }
    const file = fileAt(e.path)
    const isDir = !file && (dirOf(e.path).length > 0 || e.path.startsWith(ROOT) || e.path.startsWith(root) || e.path === '/work' || e.path in links)
    if (!file && !isDir) return missing
    const mtimeMs = file ? file.mtimeMs : Math.max(0, ...dirOf(e.path).map(f => w.files[f]?.mtimeMs ?? 0))
    const realPath = links[e.path] ?? e.path
    return { value: { kind: file ? 'file' : 'dir', size: file ? (file.size ?? file.text.length) : 0, mtimeMs, isLink: e.path in links, ...(e.resolve ? { realPath } : {}) } }
  })
  on('fs.read', (_, raw) => {
    const e = drive(raw)
    w.fsCalls++
    w.reads.push(e.path)
    if (w.readFails.has(e.path)) return { deny: 'EACCES: permission denied' }
    const file = fileAt(e.path)
    return file ? { value: file.text } : missing
  })
  on('fs.list', (_, raw) => {
    const e = drive(raw)
    w.fsCalls++
    w.looked.push(`list:${e.path}`)
    if (w.listFailures > 0) return (w.listFailures--, { deny: 'EIO: i/o error' })
    if (w.listFails.delete(e.path)) return { deny: 'EIO: i/o error' }
    // As $.fs.list gives it, each entry as it stands: a file with its own time; a folder the table holds files
    // under; a link (dangling too) as `other`, never followed. 0 for a folder or a link.
    const names = new Set([
      ...dirOf(e.path).map(f => f.slice(e.path.length + 1).split('/')[0]),
      ...Object.keys(links).filter(l => l.startsWith(`${e.path}/`) && !l.slice(e.path.length + 1).includes('/')).map(l => l.slice(e.path.length + 1)),
    ])
    const entry = (path: string) => {
      const f = w.files[path]
      if (path in links || f?.isLink) return { kind: 'other' as const, mtimeMs: 0, isLink: true }
      if (f?.kind === 'dir' || (!f && dirOf(path).length > 0)) return { kind: 'dir' as const, mtimeMs: 0, isLink: false }
      return { kind: 'file' as const, mtimeMs: f?.mtimeMs ?? 0, isLink: false }
    }
    return { value: [...names].map(name => ({ name, size: 1, ...entry(`${e.path}/${name}`) })) }
  })
  // As measured: an abort of a dispatch rejects the process.run it started. The kit hands that abort to no hook
  // beneath, so the plugin that interrupts a call says when the call begins and when it is interrupted.
  let callRuns: (() => void)[] | undefined
  let stopped = false // the last `inbox stop` exited 0: the next open starts a new inbox
  on('process.run', async (_, e) => {
    w.ran.push([...e.argv])
    const at = (e as { init?: { cwd?: string } }).init?.cwd
    w.cwds.push(at === undefined ? undefined : drive({ path: at }).path)
    // The command's words as after bin/signoff: on Windows they follow `<python> -I -S -B <signoff.py>`.
    const script = e.argv.findIndex(a => a.endsWith('signoff.py'))
    const argv = e.argv[1] === '-I' ? e.argv.slice(script) : [...e.argv]
    w.order.push(`run:${argv[2]}`)
    const aborted = { deny: 'process.run: aborted' }
    const held = (gate: Promise<void> | undefined) =>
      new Promise<boolean>(resolve => {
        callRuns?.push(() => resolve(true))
        void Promise.resolve(gate).then(() => resolve(false))
      })
    if (argv.slice(1).join(' ') === 'inbox home') {
      if (await held(w.homeGate)) return aborted
      return { value: ok(`${home}\n`) }
    }
    if (argv.slice(1, 3).join(' ') === 'inbox requests') {
      // The session folder, then the project: as signoff.py, it refuses a folder that is not in that project.
      const folder = links[argv[3] ?? ''] ?? argv[3] ?? ''
      const isIn = (top: string) => folder === top || folder.startsWith(`${top}/`) || folder.startsWith(`${top}\\`)
      const of = isIn(ROOT) || isIn(root) ? ID : isIn('/work') ? OTHER : ''
      if (of !== argv[4]) return { value: ok('', 'signoff: inbox requests: that folder is not in that project', 1) }
      const ids = argv.slice(5)
      const out = w.requestsOut ? w.requestsOut(ids) : answer(w, `${home}/requests/${argv[4]}`, ids)
      return { value: { ...ok(out.stdout, `signoff: ${LINK}\n`, out.exitCode), isStdoutTruncated: out.isStdoutTruncated ?? false } }
    }
    if (argv.slice(1).join(' ') === 'inbox stop') {
      stopped = w.stopExit === 0
      return { value: ok('', '', w.stopExit) }
    }
    if (argv.slice(1, 3).join(' ') === 'inbox open') {
      if (await held(w.openGate)) return aborted
      // The inbox it opens: a new one writes its own inbox.json, of this plugin's version (on Windows with its python).
      const python = (JSON.parse(w.files[`${home}/inbox.json`]?.text ?? '{}') as { python?: string }).python
      if (w.openExit === 0 && (w.opensNew ?? stopped)) serving(w, { version: '0.6.2', ...(python && { python }) }, home)
      if (w.openStarts) w.files[`${home}/inbox.lock`] = { text: '', mtimeMs: now } // an exit 1 too: only the code counts
      w.onOpen?.()
      stopped = false
      return { value: ok('', `signoff: no browser opened; open ${LINK} yourself (it works once)\n`, w.openExit) }
    }
    if (argv.slice(1).join(' ') === `inbox rows ${cwd}`) {
      w.onRows?.()
      return { value: { ...ok(w.rowsOut.stdout, `signoff: ${LINK}\n`, w.rowsOut.exitCode), isStdoutTruncated: w.rowsOut.isStdoutTruncated ?? false } }
    }
    return { value: ok('', 'unexpected', 2) }
  })
  // `requests` is kept here, as the engine would, so a test can seed it (a reload keeps $.state) or empty it (a /clear).
  let version = 0
  let planVersion = 0
  w.setPlan = plan => {
    w.plan = plan
    planVersion++
  }
  const dead = { deny: "state: the plugin's environment is unloaded" }
  on('state.get', async (_, e, next) => {
    const key = (e as { key?: string }).key
    if (key === 'requests') return { value: { value: w.marks, version } }
    if (key !== 'plan') return next(e)
    w.planReads++
    await w.planGetGate
    return w.isStateDead ? dead : { value: { value: w.plan, version: planVersion } }
  })
  on('state.set', async (_, e, next) => {
    const write = e as { key?: string; value?: unknown; ifVersion?: number }
    w.order.push(`set:${write.key}`)
    if (write.key === 'plan') {
      await w.planSetGate
      if (w.isStateDead) return dead
      if (write.ifVersion !== undefined && write.ifVersion !== planVersion) return { value: { isSet: false as const, version: planVersion } }
      w.plan = write.value as Plan
      return { value: { isSet: true as const, version: ++planVersion } }
    }
    if (write.key !== 'requests') return next(e)
    if (write.ifVersion !== undefined && write.ifVersion !== version) return { value: { isSet: false as const, version } }
    w.marks = write.value as Marks
    return { value: { isSet: true as const, version: ++version } }
  })
  // As measured: this plugin's prompts queued behind one turn become one turn, and only the last submit settles.
  const queued: object[] = []
  on('prompt.submit', async (_, e) => {
    w.submits.push({ text: e.text, asUser: e.origin?.kind === 'plugin' ? e.origin.asUser : undefined, sent: [...(w.marks?.sent ?? [])] })
    w.planAtSubmit.push(w.plan)
    w.outAtSubmit.push(w.marks?.out)
    // Past any test's count the prompt enters, which ends a resend loop: the test fails on its count and never spins.
    if (w.submits.length > MAX_SUBMITS) return { text: e.text }
    if (w.submitGate) {
      const mine = {}
      queued.push(mine)
      await w.submitGate
      if (queued.at(-1) !== mine) await new Promise<never>(() => {})
      queued.length = 0
    }
    return w.drop === undefined ? { text: e.text } : { drop: w.drop }
  })
  on('session.end', (_, e) => ({ sessionId: e.sessionId }))
  on('turn.start', (_, e) => ({ turnId: `engine ${e.turnId}` })) // so a hook's own answer shows
  on('ui.open', (_, e) => {
    w.opened.push({ id: e.id, focus: e.focus })
    w.order.push('open')
    w.isPaneOpen = true
    return { value: w.isPlaced ? { isPlaced: true as const } : { isPlaced: false as const, reason: 'no attached surface places panes' } }
  })
  on('ui.close', () => ((w.isPaneOpen = false), { value: undefined }))
  on('ui.panes', () => ({
    value: w.isPaneOpen ? [{ id: PLUGIN, title: 'Signoff', isShown: w.isPlaced, isFocused: w.isPlaced && w.isPaneFocused, isPlaced: w.isPlaced }] : [],
  }))
  on('ui.toast', (_, e) => (w.toasts.push(e.text), { value: undefined }))
  on('ui.status', (_, e) => (w.statuses.push(e.text), { value: undefined }))
  on('ui.log', (_, e) => {
    if (e.text === CALL_BEGINS) callRuns = []
    else if (e.text === CALL_INTERRUPTED) {
      for (const abort of callRuns ?? []) abort()
      callRuns = undefined
    } else w.logs.push(e.text)
    return { value: undefined }
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.cwd', () => ({ value: w.cwd }))
  on('session.root', async () => {
    await w.rootGate
    if (w.rootFails > 0) return (w.rootFails--, { deny: 'EIO: i/o error' })
    return { value: w.root }
  })
  on('session.id', async () => {
    await w.idGate
    return { value: w.sessionId }
  })
  on('process.spawn', async function* (_, e, next) {
    type End = { stdout: string; code: number | null; signal: string | null }
    let settle = (_end: End) => {}
    const ended = new Promise<End>(resolve => (settle = resolve))
    const child: Child = {
      argv: [...e.argv],
      cwd: e.cwd,
      input: e.input,
      isStopped: false,
      end: (stdout = '', code = 0, signal = null) => {
        // As signoff plan: the round it answers has its plan file beside it, the plan as it came on stdin.
        const plan = /^(\/.*|[A-Za-z]:\\.*)([\\/])round-([0-9]+)\.answers\.json\r?\n$/.exec(stdout)
        const path = plan && `${plan[1]}${plan[2]}plan-${plan[3]}.md`
        if (path && !(path in w.files) && e.input !== undefined) w.files[path] = { text: e.input, mtimeMs: now }
        settle({ stdout, code, signal })
      },
    }
    // The mod closing the stream kills the child, as the engine does (measured).
    const stopped = () => {
      child.isStopped = true
      child.end('', null, 'SIGTERM')
    }
    if (next.signal.aborted) stopped() // closed before its first pull got here
    next.signal.addEventListener('abort', stopped)
    w.spawns.push(child)
    w.order.push('spawn')
    if (w.spawnFails) throw new Error('spawn ENOENT') // the stream's first pull rejects
    yield { stream: 'stderr' as const, text: `signoff: waiting; ${LINK}\n` }
    const { stdout, code, signal } = await ended
    // Text as it came, not lines.
    if (stdout) yield { stream: 'stdout' as const, text: stdout.slice(0, 7) }
    if (stdout.length > 7) yield { stream: 'stdout' as const, text: stdout.slice(7) }
    return { value: { code, signal } } as never
  })
  on('classic.PermissionRequest', () => w.permissionBelow) // the user's settings hooks, then Claude Code's own dialog
  on('classic.UserPromptSubmit', () => ({}))
  on('tool.call', async (_, e) => {
    w.native.push((e as { plan?: unknown }).plan)
    await w.nativeGate
    return w.nativeAnswer as never
  })
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return <Text>engine</Text>
  })
  // Five seconds on: the inbox touched inbox.lock meanwhile unless it died.
  const after = async (ms: number, { isAlive = true } = {}) => {
    for (let left = ms; left > 0; left -= 1000) {
      now += 1000
      if (isAlive) w.beat()
      await clock.advance(1000)
    }
  }
  return { clock, w, after }
}

const start = ($: Engine, { cwd = `${ROOT}/src`, isInteractive = true } = {}) =>
  $.session.start({ cwd, surface: isInteractive ? 'terminal' : null, isInteractive })

const openCommand = ($: Engine, kind: 'composer' | 'sdk' = 'composer') =>
  $.command.run({ command: 'signoff:open', args: '', origin: { kind }, presentation: { isFullscreen: true, columns: 140 } })

const band = (overrides: { hasSurvey?: boolean; bodyColumns?: number } = {}) => ({
  plugin: PLUGIN,
  component: 'AbovePrompt' as const,
  props: { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 10, bodyColumns: 100, scroll: { offset: 0, bodyRows: 10 }, view: {}, ...overrides },
})

const pane = (bodyColumns = 64) => ({
  plugin: PLUGIN,
  component: 'Pane' as const,
  requestId: PLUGIN,
  props: { title: 'Signoff', isFocused: true, bodyColumns, placement: 'dock' as const, scroll: { offset: 0, bodyRows: 16 }, view: {} },
})

/** The panel's buttons as drawn: key, text, hotkey. */
async function paneButtons($: Engine, surface: (typeof SURFACES)[number] = 'terminal') {
  const ui = await $.ui.mount({ ...pane(), surface })
  const buttons = (await ui.findAll({ type: 'Button' })).map(b => ({ key: b.key, text: b.text, hotkey: b.props.hotkey }))
  const texts = (await ui.findAll({ type: 'Text' })).map(t => t.text)
  await ui.unmount()
  return { buttons, texts }
}

const rowsRuns = (w: World) => w.ran.filter(argv => argv[2] === 'rows')

async function bandTexts($: Engine, surface: (typeof SURFACES)[number] = 'terminal') {
  const ui = await $.ui.mount({ ...band(), surface })
  const texts = (await ui.findAll({ type: 'Text' })).map(t => t.text)
  await ui.unmount()
  return texts
}

test('the band shows the project count while the inbox lives, above the rows of the mods below', async ($, on) => {
  const { w, after } = world(on)
  w.state([{ id: ID, waiting: 2 }, { id: OTHER, waiting: 5 }])
  await start($)
  await after(5000)
  for (const surface of SURFACES) {
    const ui = await $.ui.mount({ ...band(), surface })
    const texts = (await ui.findAll({ type: 'Text' })).map(t => t.text)
    expect(texts[0]).toBe('Signoff: 2 waiting · /signoff:open')
    expect(texts.indexOf('engine')).toBeGreaterThan(0)
    expect((await ui.findAll({ type: 'Button' })).map(b => b.key)).toEqual(['open', 'hide'])
    for (const button of await ui.findAll({ type: 'Button' })) expect(button.props.hotkey).toBeUndefined()
    await ui.unmount()
  }
  // The home came from the command once; every look after that is a file read.
  expect(w.ran).toEqual([[expect.stringMatching(/\/bin\/signoff$/), 'inbox', 'home']])
  await after(30_000)
  expect(w.ran).toHaveLength(1)
})

test('Open opens the panel: the rounds and their questions, each opening its item, then All projects, the list', async ($, on) => {
  const { w, after } = world(on)
  w.state([{ id: ID, waiting: 1 }])
  await start($)
  await after(5000)
  const ui = await $.ui.mount({ ...band(), surface: 'terminal' })
  w.order = []
  await ui.press({ key: 'open' })
  await ui.unmount()
  expect(w.opened).toEqual([{ id: PLUGIN, focus: true }]) // the person's press: the pane takes the keys
  expect(w.order[0]).toBe('open') // before any state write or command: the open is the press's own
  expect(w.order).toEqual(expect.arrayContaining(['set:where', 'set:rows', 'run:rows'])) // the writes are seen
  expect(rowsRuns(w)).toEqual([[expect.stringMatching(/\/bin\/signoff$/), 'inbox', 'rows', `${ROOT}/src`]])
  expect(await bandTexts($)).toEqual(['engine']) // the count row steps aside while the pane is shown
  for (const surface of SURFACES) {
    const { buttons, texts } = await paneButtons($, surface)
    expect(texts[0]).toBe('Signoff · 2 open rounds here')
    expect(buttons).toEqual([
      { key: 'round:3/0', text: 'Pick the layout', hotkey: '1' },
      { key: 'item:3/0/1', text: '  · Two columns or one?', hotkey: '2' },
      { key: 'item:3/0/2', text: '  · Which filters?', hotkey: '3' },
      { key: 'round:5/1', text: 'Second round', hotkey: '4' },
      { key: 'all', text: 'All projects in the inbox', hotkey: 'a' },
      { key: 'close', text: 'Close', hotkey: 'q' },
    ])
  }
  const panel = await $.ui.mount({ ...pane(), surface: 'terminal' })
  // The first row is marked, so the person sees where the keys are.
  expect((await panel.findAll({ type: 'Button' })).filter(b => b.props.autoFocus).map(b => b.key)).toEqual(['round:3/0'])
  // A question opens itself, a round the item the inbox named for it, All projects the list.
  const pressed = [
    ['item:3/0/2', target(3, '0/2')],
    ['round:3/0', target(3, '0/1')],
    ['round:5/1', target(5, '1/0')],
    ['all', [SIGNOFF, 'inbox', 'open']],
  ] as const
  for (const [key, argv] of pressed) {
    await panel.press({ key })
    expect(w.ran.at(-1)).toEqual(argv)
  }
  expect(w.toasts).toEqual(pressed.map(() => OPENED)) // true with a browser and without one: the mod cannot tell, as it reads no stderr
  w.openExit = 1
  await panel.press({ key: 'round:5/1' })
  expect(w.toasts.at(-1)).toBe('Signoff: the inbox did not open; run signoff inbox open in a terminal to see why')
  // A second press while one `inbox open` runs starts no second one.
  let release = () => {}
  w.openGate = new Promise(resolve => (release = resolve))
  const opens = () => w.ran.filter(argv => argv[2] === 'open').length
  const before = opens()
  const presses = [panel.press({ key: 'all' }), panel.press({ key: 'round:3/0' })]
  release()
  await Promise.all(presses)
  expect(opens()).toBe(before + 1)
  // rows ran once for this opening, never on a poll
  await after(30_000)
  expect(rowsRuns(w)).toHaveLength(1)
  await panel.press({ key: 'close' })
  await panel.unmount()
  expect((await bandTexts($))[0]).toBe('Signoff: 1 waiting · /signoff:open')
  const shown = [...(await bandTexts($)), ...w.toasts, ...w.statuses.map(String), ...w.logs].join('\n')
  expect(shown).not.toContain('127.0.0.1')
  expect(shown).not.toContain('/b/')
  expect(shown).not.toMatch(/[0-9a-f]{16}/)
})

test('the panel shows agent text as one cut line, and never the command stderr', async ($, on) => {
  const { w } = world(on)
  w.rowsOut.stdout = JSON.stringify({
    rounds: [{ run: 0, round: 0, title: `Red\x1b[31m\nnext${String.fromCodePoint(0x202e)}line${String.fromCodePoint(0x2028)}end${LINK}`, item: 1, items: [{ item: 1, title: 'z'.repeat(300) }] }],
    more: 7,
    inbox: 7,
  })
  await start($)
  await openCommand($)
  const ui = await $.ui.mount({ ...pane(400), surface: 'terminal' })
  const buttons = await ui.findAll({ type: 'Button' })
  const texts = (await ui.findAll({ type: 'Text' })).map(t => t.text)
  await ui.unmount()
  expect(buttons[0]?.text).toBe(`Red [31m next line end${LINK}`) // the agent's own text: a URL in it stays
  expect(buttons[1]?.text).toBe(`  · ${'z'.repeat(200)}`)
  expect(texts[0]).toBe('Signoff · 1 open round here, 7 more in the inbox')
  for (const text of [...buttons.map(b => b.text), ...texts]) expect(text).not.toMatch(/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/u)
  expect(JSON.stringify([buttons.slice(1).map(b => b.text), texts, w.toasts, w.logs])).not.toContain(LINK) // stderr's
})

test('a reply past the mod cap shows its first 24 rows and counts the rest in more', async ($, on) => {
  const { w } = world(on)
  const items = (n: number) => Array.from({ length: n }, (_, k) => ({ item: k, title: `q${k}` }))
  w.rowsOut.stdout = JSON.stringify({ rounds: [{ run: 0, round: 0, title: 'a', item: 0, items: items(30) }, { run: 1, round: 0, title: 'b', item: 0, items: items(4) }], more: 2, inbox: 7 })
  await start($)
  await openCommand($)
  const { buttons, texts } = await paneButtons($)
  expect(buttons.filter(b => b.key?.startsWith('round:') || b.key?.startsWith('item:'))).toHaveLength(24)
  expect(texts[0]).toBe('Signoff · 1 open round here, 14 more in the inbox') // 7 items cut, round b and its 4, the 2 sent
})

test('a rows command that fails or prints another shape still gives the panel, whose Open the inbox starts one', async ($, on) => {
  const { w } = world(on)
  await start($)
  const bad = [
    { stdout: '', exitCode: 1 },
    { stdout: `${JSON.stringify(ROWS)}\n`, exitCode: 0, isStdoutTruncated: true },
    { stdout: '{', exitCode: 0 },
    { stdout: '[]', exitCode: 0 },
    { stdout: JSON.stringify({ rounds: [{ run: '3', round: 0, title: 'x', item: 0, items: [] }], more: 0, inbox: 7 }), exitCode: 0 },
    { stdout: JSON.stringify({ rounds: [{ run: 3, round: 0, title: 'x', item: 0, items: [{ item: -1, title: 'y' }] }], more: 0, inbox: 7 }), exitCode: 0 },
    { stdout: JSON.stringify({ rounds: [], more: 1.5 }), exitCode: 0 },
    { stdout: JSON.stringify({ error: 'unknown request' }), exitCode: 0 },
    // Every inbox with a rows op names itself and each round's item: rounds without them are another shape.
    ...[undefined, 0, -1, 1.5, '7', null].map(inbox => ({ stdout: JSON.stringify({ ...ROWS, inbox }), exitCode: 0 })),
    ...[undefined, -1, 1.5, '1', null].map(item => ({ stdout: JSON.stringify({ ...ROWS, rounds: [{ ...ROWS.rounds[0], item }] }), exitCode: 0 })),
  ]
  for (const out of bad) {
    w.rowsOut = out
    await openCommand($)
    const { buttons, texts } = await paneButtons($)
    expect(texts[0]).toBe('Signoff · no inbox answered; Open the inbox starts one')
    expect(buttons.map(b => [b.key, b.text])).toEqual([['all', 'Open the inbox'], ['close', 'Close']])
  }
  const panel = await $.ui.mount({ ...pane(), surface: 'terminal' })
  await panel.press({ key: 'all' })
  await panel.unmount()
  expect([w.ran.at(-1)?.slice(1), w.toasts]).toEqual([['inbox', 'open'], [OPENED]]) // inbox open starts one
  w.rowsOut = { stdout: JSON.stringify({ rounds: [], more: 0 }), exitCode: 0 }
  await openCommand($)
  expect((await paneButtons($)).texts[0]).toBe('Signoff · no open rounds here')
  expect(rowsRuns(w)).toHaveLength(bad.length + 1)
})

// A state from an older mod's load (a plugin update in a running session) may still hold hasApp: true. Each touch of
// that key is logged, so the test sees it, and so is every path the mod asks $.fs.exists about.
const oldAppState = {
  name: 'oldappstate',
  tier: 'prepend' as const,
  register(on: On) {
    on('fs.exists', async ($, e, next) => {
      $.ui.log(`exists ${(e as { path?: string }).path}`)
      return next(e)
    })
    on('state.get', async ($, e, next) => {
      if ((e as { key?: string }).key !== 'hasApp') return next(e)
      $.ui.log('hasApp read')
      return { value: { value: true, version: 1 } }
    })
    on('state.set', async ($, e, next) => {
      if ((e as { key?: string }).key !== 'hasApp') return next(e)
      $.ui.log('hasApp written')
      return { value: { isSet: true as const, version: 1 } }
    })
  },
}
test('with the app installed the panel has no App button, and the mod looks at nothing but the Signoff home and the session folder', { plugins: [oldAppState] }, async ($, on) => {
  const { w, after } = world(on)
  const plist = '<plist version="1.0"><dict><key>CFBundleIdentifier</key><string>io.github.lumi-collective.signoff.inbox</string></dict></plist>'
  for (const folder of ['/Applications', `${HOME}/Applications`]) w.files[`${folder}/Signoff.app/Contents/Info.plist`] = { text: plist, mtimeMs: NOW }
  // A round's row opens the item the inbox names for it, here not its first listed one.
  w.rowsOut.stdout = JSON.stringify({ ...ROWS, rounds: [{ ...ROWS.rounds[0], item: 2 }, ROWS.rounds[1]] })
  w.state([{ id: ID, waiting: 1 }])
  await start($)
  await after(5000)
  await openCommand($)
  for (const surface of SURFACES) {
    const { buttons } = await paneButtons($, surface)
    expect(buttons.map(b => b.key)).toEqual(['round:3/0', 'item:3/0/1', 'item:3/0/2', 'round:5/1', 'all', 'close'])
  }
  const panel = await $.ui.mount({ ...pane(), surface: 'terminal' })
  await panel.press({ key: 'round:3/0' })
  await panel.press({ key: 'all' })
  await panel.unmount()
  expect(w.ran.filter(argv => argv[2] === 'open')).toEqual([target(3, '0/2'), [SIGNOFF, 'inbox', 'open']]) // no --app
  const homes = (p: string) => [SO, MAC].some(h => p === h || p.startsWith(`${h}/`))
  const exists = w.logs.filter(l => l.startsWith('exists ')).map(l => l.slice(7))
  expect(exists).toContain(`${SO}/inbox.lock`) // the logging sees the mod's own calls
  // The session folder: a stat of its real path, to find its project.
  expect([...w.looked, ...w.reads, ...exists].map(p => p.replace(/^list:/, '')).filter(p => !homes(p))).toEqual([`${ROOT}/src`])
  expect(w.logs.filter(l => l.startsWith('hasApp'))).toEqual([]) // a stored hasApp is neither read nor written
})

// The inbox's version: an inbox.json with no version key (an inbox from before 0.6.2) or a lower one than the
// plugin's own is out of date. null, another shape, the same or a newer version: not.
const OUT_OF_DATE = 'Signoff: inbox out of date · /signoff:open'
const RESTART = 'Restart the inbox (older than this plugin; open pages close)'
const RESTARTED = 'Signoff: the inbox restarted; pages open before it are closed'
const MINE = JSON.stringify({ name: 'signoff', version: '0.6.2' })
let serves = 0
function serving(w: World, info: Record<string, unknown>, home = SO) {
  w.files[`${home}/inbox.json`] = { text: JSON.stringify({ schema: 1, server_id: `s${++serves}`, port: 50123, ...info }), mtimeMs: NOW + serves }
}
const restarts = (w: World) => w.ran.filter(argv => argv[2] === 'stop' || argv[2] === 'open').map(argv => argv.slice(1).join(' '))

test('the band says an older inbox is out of date, also with nothing waiting, and only an older one', async ($, on) => {
  const { w, after } = world(on)
  w.manifest = MINE
  w.state([{ id: ID, waiting: 0 }])
  await start($)
  await after(5000)
  expect(await bandTexts($)).toEqual(['engine']) // no inbox.json yet: nothing to say
  const cases: [Record<string, unknown>, boolean][] = [
    [{}, true], [{ version: '0.6.1' }, true], [{ version: '0.5.9' }, true], [{ version: '0.6.2' }, false],
    [{ version: '0.6.10' }, false], [{ version: '1.0.0' }, false], [{ version: null }, false], [{ version: '0.6' }, false],
    [{ version: 6 }, false], [{ version: '0.6.1-rc1' }, false], [{ schema: 2 }, false], [{ schema: 2, version: '0.1.0' }, false],
  ]
  for (const [info, isOld] of cases) {
    serving(w, info)
    await after(5000)
    expect([info, (await bandTexts($))[0]]).toEqual([info, isOld ? OUT_OF_DATE : 'engine'])
  }
  w.state([{ id: ID, waiting: 2 }])
  serving(w, { version: '0.6.1' })
  await after(5000)
  expect((await bandTexts($))[0]).toBe('Signoff: 2 waiting · inbox out of date · /signoff:open')
  await after(20_000, { isAlive: false }) // no live inbox: nothing to restart
  expect(await bandTexts($)).toEqual(['engine'])
})

for (const manifest of [undefined, '{', '{"version": "x"}', '{"version": "0.6"}']) {
  test(`with no version of its own (${manifest}) the mod never says the inbox is out of date`, async ($, on) => {
    const { w, after } = world(on)
    w.manifest = manifest
    w.state([{ id: ID, waiting: 0 }])
    serving(w, {})
    await start($)
    await after(5000)
    expect(await bandTexts($)).toEqual(['engine'])
  })
}

test('inbox.json is read again only when it changed, the plugin.json once per load', async ($, on) => {
  const { w, after } = world(on)
  w.manifest = MINE
  serving(w, { version: '0.6.1' })
  await start($)
  await after(30_000)
  const reads = (end: string) => w.reads.filter(p => p.endsWith(end)).length
  expect([reads('/inbox.json'), reads('/.claude-plugin/plugin.json')]).toEqual([1, 1])
  serving(w, { version: '0.6.2' })
  await after(10_000)
  expect([reads('/inbox.json'), reads('/.claude-plugin/plugin.json')]).toEqual([2, 1])
  expect(await bandTexts($)).toEqual(['engine'])
})

for (const hint of ['status', 'off']) {
  test(`${hint}: an older inbox ${hint === 'status' ? 'in the status line' : 'shows nothing'}, and the panel offers the restart`, { options: { hint } }, async ($, on) => {
    const { w, after } = world(on)
    w.manifest = MINE
    w.state([{ id: ID, waiting: 0 }])
    serving(w, {})
    await start($)
    await after(5000)
    expect(await bandTexts($)).toEqual(['engine'])
    expect(w.statuses.at(-1)).toBe(hint === 'status' ? OUT_OF_DATE : undefined)
    await openCommand($)
    expect((await paneButtons($)).buttons.map(b => b.key)).toContain('restart')
  })
}

test('status: the status line follows the inbox getting older or newer while the count stays', { options: { hint: 'status' } }, async ($, on) => {
  const { w, after } = world(on)
  w.manifest = MINE
  w.state([{ id: ID, waiting: 2 }])
  serving(w, { version: '0.6.2' })
  await start($)
  await after(5000)
  expect(w.statuses.at(-1)).toBe('Signoff: 2 waiting · /signoff:open')
  serving(w, { version: '0.6.1' })
  await after(5000)
  expect(w.statuses.at(-1)).toBe('Signoff: 2 waiting · inbox out of date · /signoff:open')
  serving(w, { version: '0.6.2' })
  await after(5000)
  expect(w.statuses.at(-1)).toBe('Signoff: 2 waiting · /signoff:open')
})

// A reload keeps $.state: an isOld left true by the last load, as a prepended mod stands in for the kept value.
const keptOld = {
  name: 'keptold',
  tier: 'prepend' as const,
  register(on: On) {
    let kept: unknown = true
    on('state.get', async (_, e, next) => ((e as { key?: string }).key === 'isOld' ? { value: { value: kept, version: 1 } } : next(e)))
    on('state.set', async (_, e, next) => {
      const write = e as { key?: string; value?: unknown }
      if (write.key !== 'isOld') return next(e)
      kept = write.value
      return { value: { isSet: true as const, version: 2 } }
    })
  },
}
for (const isAlive of [true, false]) {
  test(`a reload with isOld kept true and ${isAlive ? 'an inbox of the same version' : 'no live inbox'}: the band clears`, { plugins: [keptOld] }, async ($, on) => {
    const { w, after } = world(on)
    w.manifest = MINE
    w.state([{ id: ID, waiting: 0 }])
    serving(w, { version: '0.6.2' })
    await start($)
    await after(20_000, { isAlive })
    expect(await bandTexts($)).toEqual(['engine'])
    await openCommand($)
    expect((await paneButtons($)).buttons.map(b => b.key)).not.toContain('restart')
  })
}

test('Restart the inbox: stop, then open, one at a time, with a fixed toast; not when the inbox is no longer older', async ($, on) => {
  const { w, after } = world(on)
  w.manifest = MINE
  w.state([{ id: ID, waiting: 1 }])
  serving(w, { version: '0.6.1' })
  await start($)
  await after(5000)
  await openCommand($)
  const { buttons } = await paneButtons($)
  expect(buttons.slice(-3)).toEqual([
    { key: 'restart', text: RESTART, hotkey: 'r' },
    { key: 'all', text: 'All projects in the inbox', hotkey: 'a' },
    { key: 'close', text: 'Close', hotkey: 'q' },
  ])
  // A second press while the first runs does nothing.
  let release = () => {}
  w.openGate = new Promise<void>(resolve => (release = resolve))
  const panel = await $.ui.mount({ ...pane(), surface: 'terminal' })
  const first = panel.press({ key: 'restart' })
  await after(1000)
  await panel.press({ key: 'restart' })
  release()
  await first
  await panel.unmount()
  w.openGate = undefined
  expect([restarts(w), w.toasts]).toEqual([['inbox stop', 'inbox open'], [RESTARTED]])
  // The new inbox: the next look reads its inbox.json, and the row goes.
  serving(w, { version: '0.6.2' })
  await after(5000)
  expect((await paneButtons($)).buttons.map(b => b.key)).not.toContain('restart')
  // Another session restarted it since the row was drawn: a press opens the inbox, with no stop.
  serving(w, { version: '0.6.1' })
  await after(5000)
  await openCommand($)
  const again = await $.ui.mount({ ...pane(), surface: 'terminal' })
  serving(w, { version: '0.6.2' })
  await again.press({ key: 'restart' })
  await again.unmount()
  expect([restarts(w).slice(2), w.toasts.slice(1)]).toEqual([['inbox open'], [OPENED]])
  // Toasts are fixed text: never the link the command prints on stderr.
  expect(w.toasts.join('\n')).not.toContain(LINK)
})

test('Restart the inbox in the band: no hotkey, and a failed open says so', async ($, on) => {
  const { w, after } = world(on, { isPlaced: false })
  w.manifest = MINE
  serving(w, {})
  await start($)
  await after(5000)
  await openCommand($)
  const ui = await $.ui.mount({ ...band(), surface: 'terminal' })
  const restart = (await ui.findAll({ type: 'Button' })).find(b => b.key === 'restart')
  expect([restart?.text, restart?.props.hotkey]).toEqual([RESTART, undefined])
  w.stopExit = 1
  w.openExit = 1
  await ui.press({ key: 'restart' })
  await ui.unmount()
  expect([restarts(w), w.toasts]).toEqual([['inbox stop', 'inbox open'], ['Signoff: the inbox did not open; run signoff inbox open in a terminal to see why']])
})

// Whether Restart restarted is inbox.json's server_id before the stop and after the open, never the stop's exit
// code: stop exits 1 when no inbox answered, and the open then starts a new one, a real restart.
const NOT_STOPPED = 'Signoff: the old inbox could not be stopped. It still runs, and Restart opened it.'
const stopCases: [string, number, boolean, string][] = [
  ['stop exits 1 (no inbox answered) and the open starts a new one', 1, true, RESTARTED],
  ['stop exits 0 yet the open finds the same inbox', 0, false, NOT_STOPPED],
  ['stop exits 1 and the open finds the same inbox', 1, false, NOT_STOPPED],
]
for (const [name, stopExit, opensNew, toast] of stopCases) {
  test(`Restart the inbox: the toast follows inbox.json's server_id: ${name}`, async ($, on) => {
    const { w, after } = world(on)
    w.manifest = MINE
    serving(w, { version: '0.6.1' })
    await start($)
    await after(5000)
    await openCommand($)
    w.stopExit = stopExit
    w.opensNew = opensNew
    const panel = await $.ui.mount({ ...pane(), surface: 'terminal' })
    await panel.press({ key: 'restart' })
    await panel.unmount()
    expect([restarts(w), w.toasts]).toEqual([['inbox stop', 'inbox open'], [toast]])
    expect(toast.length).toBeLessThanOrEqual(120)
  })
}

test('no rounds while the band counts some: the panel says the rest waits in the inbox', async ($, on) => {
  const { w, after } = world(on)
  w.state([{ id: ID, waiting: 2 }]) // a waiting todo item and a session, say
  w.rowsOut = { stdout: JSON.stringify({ rounds: [], more: 0 }), exitCode: 0 }
  await start($)
  await after(5000)
  await openCommand($)
  expect((await paneButtons($)).texts[0]).toBe('Signoff · no open rounds here; 2 waiting in the inbox (todo items, sessions)')
})

test('a panel that is not placed draws in the band, with no hotkeys and its own Close', async ($, on) => {
  const { w, after } = world(on, { isPlaced: false })
  w.state([{ id: ID, waiting: 2 }])
  await start($)
  await after(5000)
  let ui = await $.ui.mount({ ...band(), surface: 'terminal' })
  await ui.press({ key: 'open' })
  expect(w.opened).toHaveLength(1) // nowhere to give the keys to: not asked twice
  await ui.unmount()
  ui = await $.ui.mount({ ...band(), surface: 'terminal' })
  const buttons = await ui.findAll({ type: 'Button' })
  expect(buttons.map(b => b.key)).toEqual(['band-close', 'round:3/0', 'item:3/0/1', 'item:3/0/2', 'round:5/1', 'all'])
  for (const button of buttons) expect(button.props.hotkey).toBeUndefined()
  expect((await ui.findAll({ type: 'Text' })).map(t => t.text).at(-1)).toBe('engine')
  await ui.press({ key: 'all' })
  expect(w.toasts).toEqual([OPENED])
  await ui.press({ key: 'band-close' })
  await ui.unmount()
  expect((await bandTexts($))[0]).toBe('Signoff: 2 waiting · /signoff:open')
})

test('a pane placed later (a wider terminal) takes the list off the band: one surface draws it', async ($, on) => {
  const { w, after } = world(on, { isPlaced: false })
  w.state([{ id: ID, waiting: 2 }])
  await start($)
  await after(5000)
  await openCommand($)
  expect((await bandTexts($))[0]).toBe('Signoff · 2 open rounds here')
  w.isPlaced = true
  expect(await bandTexts($)).toEqual(['engine']) // neither the list nor the count row: the pane shows both
  expect((await paneButtons($)).texts[0]).toBe('Signoff · 2 open rounds here')
})

// A test's $ cannot raise the person's ui.close; the engine's pane list says the pane is gone just the same.
test('a pane no longer shown brings the count row back', async ($, on) => {
  const { w, after } = world(on)
  w.state([{ id: ID, waiting: 2 }])
  await start($)
  await after(5000)
  await openCommand($)
  expect(await bandTexts($)).toEqual(['engine'])
  w.isPaneOpen = false
  expect((await bandTexts($))[0]).toBe('Signoff: 2 waiting · /signoff:open')
})

test('Open pressed by key: the band held the keys, so the pane is asked again once it is gone', async ($, on) => {
  const { w, after } = world(on)
  w.state([{ id: ID, waiting: 1 }])
  await start($)
  await after(5000)
  w.isPaneFocused = false
  const ui = await $.ui.mount({ ...band(), surface: 'terminal' })
  w.order = []
  await ui.press({ key: 'open' })
  await ui.unmount()
  expect(w.opened).toEqual([{ id: PLUGIN, focus: true }, { id: PLUGIN, focus: true }])
  expect(w.order.lastIndexOf('open')).toBeGreaterThan(w.order.indexOf('run:rows'))
  // Closed while the rows were on their way: it stays closed.
  w.opened.length = 0
  w.onRows = () => (w.isPaneOpen = false)
  await openCommand($)
  expect(w.opened).toHaveLength(1)
  // The pane had the keys and the person gave them back (Escape) before the rows came: they are not taken again.
  w.opened.length = 0
  w.isPaneFocused = true
  w.onRows = () => (w.isPaneFocused = false)
  await openCommand($)
  expect(w.opened).toHaveLength(1)
})

test('/signoff:open opens the panel with the keys, with no text for the conversation', async ($, on) => {
  const { w } = world(on)
  await start($)
  const reply = await openCommand($)
  expect(reply.text).toBeUndefined()
  expect(w.opened).toEqual([{ id: PLUGIN, focus: true }]) // the person asked for the panel: its digits work at once
  expect(w.order[0]).toBe('open')
  expect(w.ran.at(-1)?.slice(1)).toEqual(['inbox', 'rows', `${ROOT}/src`])
  expect(w.toasts).toEqual([])
  expect(JSON.stringify(reply)).not.toContain('127.0.0.1')
})

test('claude -p: no polling, and /signoff:open answers in one line of text', async ($, on) => {
  const { w, after } = world(on)
  w.state([{ id: ID, waiting: 2 }])
  await start($, { isInteractive: false })
  await after(20_000)
  expect(w.ran).toEqual([])
  expect(w.fsCalls).toBe(0)
  const reply = await openCommand($, 'sdk')
  expect(reply.text).toBe(OPENED.replace('Signoff: ', '')) // Claude Code puts "signoff: " before it
})

test('a reload that fires no session.start (an options change) still looks, with the new hint', { options: { hint: 'status' } }, async ($, on) => {
  const { w, after } = world(on)
  w.state([{ id: ID, waiting: 3 }])
  expect(await bandTexts($)).toEqual(['engine']) // the first drawing after the load starts the looking
  await after(5000)
  expect(w.statuses.at(-1)).toBe('Signoff: 3 waiting · /signoff:open')
  await after(5000)
  expect(w.ran).toHaveLength(1) // armed once, however often the band is drawn
  expect(await bandTexts($)).toEqual(['engine'])
  const reply = await openCommand($) // typed at the prompt: the panel, no text for the conversation
  expect([reply.text, w.opened.length]).toEqual([undefined, 1])
})

test('Hide holds until the count changes', async ($, on) => {
  const { w, after } = world(on)
  w.state([{ id: ID, waiting: 2 }])
  await start($)
  await after(5000)
  const ui = await $.ui.mount({ ...band(), surface: 'terminal' })
  await ui.press({ key: 'hide' })
  await ui.unmount()
  expect(await bandTexts($)).toEqual(['engine'])
  await after(30_000)
  expect(await bandTexts($)).toEqual(['engine'])
  w.state([{ id: ID, waiting: 3 }])
  await after(5000)
  expect((await bandTexts($))[0]).toBe('Signoff: 3 waiting · /signoff:open')
})

test('a toast once per session, when the count rises from 0 for two looks; none for what waited at the start', async ($, on) => {
  const { w, after } = world(on)
  w.state([{ id: ID, waiting: 1 }])
  await start($)
  await after(5000)
  expect(w.toasts).toEqual([])
  w.state([{ id: ID, waiting: 0 }])
  await after(5000)
  w.state([{ id: ID, waiting: 1 }]) // a permission prompt answered within seconds, say
  await after(5000)
  w.state([{ id: ID, waiting: 0 }])
  await after(5000)
  expect(w.toasts).toEqual([])
  w.state([{ id: ID, waiting: 2 }])
  await after(10_000)
  expect(w.toasts).toEqual(['Signoff: 2 waiting · /signoff:open'])
  w.state([{ id: ID, waiting: 0 }])
  await after(5000)
  w.state([{ id: ID, waiting: 1 }])
  await after(5000)
  expect(w.toasts).toHaveLength(1)
})

test('status: the count in the status line, not in the band', { options: { hint: 'status' } }, async ($, on) => {
  const { w, after } = world(on)
  w.state([{ id: ID, waiting: 3 }])
  await start($)
  await after(5000)
  expect(w.statuses.at(-1)).toBe('Signoff: 3 waiting · /signoff:open')
  expect(await bandTexts($)).toEqual(['engine'])
  w.state([{ id: ID, waiting: 0 }])
  await after(5000)
  expect(w.statuses.at(-1)).toBeUndefined()
})

// The hint is about showing what waits; the messages the user sends from the inbox still reach the session.
test('off: nothing shown and no count read, yet requests reach the session, and /signoff:open opens the panel', { options: { hint: 'off' } }, async ($, on) => {
  const { w, after, clock } = world(on)
  w.state([{ id: ID, waiting: 3 }])
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  await after(25_000)
  expect(await bandTexts($)).toEqual(['engine'])
  expect([w.toasts, w.statuses]).toEqual([[], [undefined]]) // a status line from before is cleared
  expect(w.ran.map(argv => argv.slice(1, 3).join(' '))).toEqual(['inbox home', 'inbox requests'])
  expect(w.submits.map(s => s.text)).toEqual([lineOf(R(1), 'message 1')])
  expect(w.looked).not.toContain(`${SO}/state.json`)
  await openCommand($)
  expect(w.ran.at(-1)).toEqual([SIGNOFF, 'inbox', 'rows', `${ROOT}/src`])
  expect((await paneButtons($)).buttons.map(b => b.key)).toContain('all')
})

// The panel lists the same project the band counts: the session root's, not where a Bash `cd` went.
test('the panel asks for the rows of the session root, also after a Bash cd', async ($, on) => {
  const { w, after } = world(on)
  await start($)
  await after(5000)
  w.cwd = '/work'
  await openCommand($)
  expect(w.ran.at(-1)).toEqual([SIGNOFF, 'inbox', 'rows', `${ROOT}/src`])
})

test('no count without a live inbox: a lock not touched for 15 s is a dead inbox', async ($, on) => {
  const { w, after } = world(on)
  w.state([{ id: ID, waiting: 2 }])
  await start($)
  await after(5000)
  expect((await bandTexts($))[0]).toBe('Signoff: 2 waiting · /signoff:open')
  await after(20_000, { isAlive: false }) // killed: state.json still says 2
  expect(await bandTexts($)).toEqual(['engine'])
  await after(5000)
  expect((await bandTexts($))[0]).toBe('Signoff: 2 waiting · /signoff:open')
})

test('an inbox that stops and comes back neither undoes Hide nor toasts', async ($, on) => {
  const { w, after } = world(on)
  w.state([{ id: ID, waiting: 2 }])
  await start($)
  await after(5000)
  const ui = await $.ui.mount({ ...band(), surface: 'terminal' })
  await ui.press({ key: 'hide' })
  await ui.unmount()
  await after(20_000, { isAlive: false })
  await after(5000)
  expect(await bandTexts($)).toEqual(['engine'])
  expect(w.toasts).toEqual([])
  w.state([{ id: ID, waiting: 3 }])
  await after(5000)
  expect((await bandTexts($))[0]).toBe('Signoff: 3 waiting · /signoff:open')
  expect(w.toasts).toEqual([])
})

test('no inbox has run: no command runs, and the band stays empty', async ($, on) => {
  const { w, after } = world(on, { lock: false })
  w.state([{ id: ID, waiting: 2 }])
  await start($)
  await after(30_000)
  expect(w.ran).toEqual([])
  expect(await bandTexts($)).toEqual(['engine'])
  // An inbox started later in the session is found at the next look.
  w.files[`${SO}/inbox.lock`] = { text: '', mtimeMs: NOW + 30_000 }
  await after(5000)
  expect((await bandTexts($))[0]).toBe('Signoff: 2 waiting · /signoff:open')
  expect(w.ran).toHaveLength(1)
})

test('the macOS home is looked at too', async ($, on) => {
  const { w, after } = world(on, { home: MAC })
  w.state([{ id: ID, waiting: 4 }])
  await start($)
  await after(5000)
  expect((await bandTexts($))[0]).toBe('Signoff: 4 waiting · /signoff:open')
  expect(w.ran).toHaveLength(1)
})

test('SIGNOFF_INBOX_HOME is looked at instead of the defaults', async ($, on) => {
  const { w, after } = world(on, { env: { HOME, SIGNOFF_INBOX_HOME: '/tmp/sov.test' }, home: '/tmp/sov.test' })
  w.state([{ id: ID, waiting: 1 }])
  await start($)
  await after(5000)
  expect((await bandTexts($))[0]).toBe('Signoff: 1 waiting · /signoff:open')
})

test('the project is the longest root the hooks noted that holds the session folder, also one noted later', async ($, on) => {
  const { w, after } = world(on, { project: false })
  w.state([{ id: ID, waiting: 2 }, { id: OTHER, waiting: 7 }])
  w.files[`${SO}/projects/.tmp-1.json`] = { text: JSON.stringify({ schema: 1, id: 'aaaaaaaaaaaaaaaa', root: ROOT }), mtimeMs: NOW }
  await start($)
  await after(5000)
  expect((await bandTexts($))[0]).toBe('Signoff: 7 waiting · /signoff:open') // /work holds /work/demo/src
  w.files[`${SO}/projects/${ID}.json`] = { text: JSON.stringify({ schema: 1, id: ID, root: ROOT, name: 'demo' }), mtimeMs: NOW + 5000 }
  await after(5000)
  expect((await bandTexts($))[0]).toBe('Signoff: 2 waiting · /signoff:open')
})

test('a session started at the project root itself is that project', async ($, on) => {
  const { w, after } = world(on, { cwd: ROOT })
  w.state([{ id: ID, waiting: 2 }, { id: OTHER, waiting: 7 }])
  await start($, { cwd: ROOT })
  await after(5000)
  expect((await bandTexts($))[0]).toBe('Signoff: 2 waiting · /signoff:open')
})

test('a session folder reached through a link is matched by where it lands', async ($, on) => {
  const { w, after } = world(on, { cwd: '/links/demo', links: { '/links/demo': `${ROOT}/src` } })
  w.state([{ id: ID, waiting: 2 }])
  await start($, { cwd: '/links/demo' })
  await after(5000)
  expect((await bandTexts($))[0]).toBe('Signoff: 2 waiting · /signoff:open')
})

test('a failed listing of projects/ is tried again at the next look', async ($, on) => {
  const { w, after } = world(on)
  w.state([{ id: ID, waiting: 2 }])
  w.listFailures = 1
  await start($)
  await after(5000)
  expect(await bandTexts($)).toEqual(['engine'])
  await after(5000) // the folder's time is unchanged
  expect((await bandTexts($))[0]).toBe('Signoff: 2 waiting · /signoff:open')
})

test('a session outside every project, or a project with nothing waiting, shows nothing', async ($, on) => {
  const { w, after } = world(on)
  w.state([{ id: OTHER, waiting: 0 }, { id: ID, waiting: 0 }])
  await start($)
  await after(5000)
  expect(await bandTexts($)).toEqual(['engine'])
})

test('a state.json that is not schema 1 with whole counts shows nothing', async ($, on) => {
  const { w, after } = world(on)
  await start($)
  for (const text of ['{', '[]', JSON.stringify({ schema: 2, projects: [{ id: ID, waiting: 2 }] }), JSON.stringify({ schema: 1, projects: [{ id: ID, waiting: 2.5 }] }), JSON.stringify({ schema: 1, projects: [{ id: ID, waiting: '2' }] })]) {
    w.files[`${SO}/state.json`] = { text, mtimeMs: Math.random() }
    await after(5000)
    expect(await bandTexts($)).toEqual(['engine'])
  }
})

// Windows (AD-44, AD-45): a world with drive paths. The mod starts inbox.json's python with -I -B and the plugin's
// signoff.py, in the home, and only a python it checked; else nothing starts and a fixed toast says what to do.
const LOCAL = 'C:\\Users\\test\\AppData\\Local'
const WIN_HOME = `${LOCAL}\\signoff`
const WIN_ROOT = 'C:\\work\\demo'
const WIN_CWD = `${WIN_ROOT}\\src`
const WIN_PLUGIN = 'C:\\Users\\test\\.claude\\plugins\\cache\\signoff\\signoff\\0.6.2'
const PY = `${LOCAL}\\Programs\\Python\\Python313\\python.exe`
const WIN_ENV = { OS: 'Windows_NT', LOCALAPPDATA: LOCAL, USERPROFILE: 'C:\\Users\\test', ProgramFiles: 'C:\\Program Files' }
const NO_KEY = 'Signoff: run signoff inbox open once in a terminal'
const NOT_RUNNING = 'Signoff: the inbox is not running; start it with signoff inbox open in a terminal'
const OLDER = 'Signoff: the inbox is older than this plugin; stop it with signoff inbox stop, then run signoff inbox open in a terminal'
// -S: no site-packages and no .pth file runs at a start (signoff.py needs the standard library only).
const winArgv = (python: string, ...args: string[]) => [python, '-I', '-S', '-B', `${WIN_PLUGIN}\\signoff\\signoff.py`, ...args]
type WinWorld = { python?: string | null; env?: Record<string, string>; home?: string; root?: string; cwd?: string; lock?: boolean; pluginAt?: string | null; isFile?: boolean; links?: Record<string, string> }
/** python: inbox.json's key (null: none); isFile: whether that path is a regular file. */
function winWorld(on: On, { python = PY, env = WIN_ENV, home = WIN_HOME, root = WIN_ROOT, cwd = `${root}\\src`, lock = true, pluginAt = WIN_PLUGIN, isFile = true, links = {} }: WinWorld = {}) {
  const made = world(on, { env, home, root, cwd, lock, links, pluginAt: pluginAt ?? undefined })
  serving(made.w, { version: '0.6.2', ...(python !== null && { python }) }, home)
  if (python && isFile) made.w.files[python] = { text: '', mtimeMs: NOW }
  return made
}
const gitLooks = (w: World) => [...w.looked, ...w.reads].filter(p => /(^|[\\/])\.git([\\/]|$)/.test(p.replace(/^list:/, '')))

test("Windows: the mod starts only the inbox's checked python, in the home: the band, the requests, the panel and its rows", async ($, on) => {
  const { w, after, clock } = winWorld(on)
  w.state([{ id: ID, waiting: 2 }])
  await start($, { cwd: WIN_CWD })
  await after(5000)
  expect((await bandTexts($))[0]).toBe('Signoff: 2 waiting · /signoff:open')
  request(w, 1, clock.now(), 'hi', `${WIN_HOME}/requests/${ID}`)
  await after(5000)
  expect(w.submits.map(s => s.text)).toEqual([lineOf(R(1), 'hi')])
  await openCommand($)
  const panel = await $.ui.mount({ ...pane(), surface: 'terminal' })
  await panel.press({ key: 'item:3/0/2' })
  await panel.press({ key: 'all' })
  await panel.unmount()
  expect(w.ran).toEqual([
    winArgv(PY, 'inbox', 'home'),
    winArgv(PY, 'inbox', 'requests', WIN_CWD, ID, R(1)),
    winArgv(PY, 'inbox', 'rows', WIN_CWD),
    winArgv(PY, 'inbox', 'open', '--run', '3', '--focus', '0/2', '--inbox', '7'),
    winArgv(PY, 'inbox', 'open'),
  ])
  expect(w.cwds).toEqual(Array(5).fill(WIN_HOME))
  expect(w.toasts).toEqual([OPENED, OPENED])
  expect(gitLooks(w)).toEqual([]) // the project comes from projects/ only
})

type KeyCase = { name: string; toast: string; world?: WinWorld; before?: (w: World) => void }
const KEY_CASES: KeyCase[] = [
  { name: 'no python key (an inbox that wrote none)', toast: NO_KEY, world: { python: null } },
  { name: 'a relative path', toast: NO_KEY, world: { python: 'python.exe' } },
  { name: 'a UNC path', toast: NO_KEY, world: { python: '\\\\host\\share\\python.exe' } },
  { name: 'a \\\\?\\ path', toast: NO_KEY, world: { python: `\\\\?\\${PY}` } },
  { name: 'a /-style path', toast: NO_KEY, world: { python: PY.replace(/\\/g, '/') } },
  { name: 'a : past the drive (a stream)', toast: NO_KEY, world: { python: `${LOCAL}\\Py:x\\python.exe` } },
  { name: 'a control character', toast: NO_KEY, world: { python: `${LOCAL}\\Py\u0007\\python.exe` } },
  { name: 'a format character', toast: NO_KEY, world: { python: `${LOCAL}\\Py\u202e\\python.exe` } },
  { name: 'over 4096 characters', toast: NO_KEY, world: { python: `${LOCAL}\\${'a'.repeat(4096)}\\python.exe` } },
  { name: 'not an .exe', toast: NO_KEY, world: { python: `${LOCAL}\\Py\\python.cmd` } },
  // The noted project is elsewhere: only the session's own root holds this key (a folder the hooks have not noted).
  { name: 'under the session root', toast: NO_KEY, world: { cwd: 'C:\\Users\\test\\proj', python: 'C:\\Users\\test\\proj\\.venv\\Scripts\\python.exe' } },
  { name: 'a .. segment (it would read as under %LOCALAPPDATA%)', toast: NO_KEY, world: { python: `${LOCAL}\\..\\..\\..\\..\\Python39\\python.exe` } },
  { name: 'a . segment', toast: NO_KEY, world: { python: `${LOCAL}\\.\\Programs\\python.exe` } },
  { name: 'under a noted project root', toast: NO_KEY, world: { python: `${LOCAL}\\work\\.venv\\Scripts\\python.exe` },
    before: w => void (w.files[`${WIN_HOME}/projects/${OTHER}.json`] = { text: JSON.stringify({ schema: 1, id: OTHER, root: `${LOCAL}\\Work\\`, name: 'w' }), mtimeMs: NOW }) },
  { name: 'not there (a removed Python)', toast: NO_KEY, world: { isFile: false } },
  { name: 'a folder', toast: NO_KEY, world: { isFile: false }, before: w => void (w.files[`${PY}/x`] = { text: '', mtimeMs: NOW }) },
  { name: 'a link', toast: NO_KEY, world: { links: { [PY]: PY } } },
  { name: 'outside the three folders, with the inbox down', toast: NOT_RUNNING, world: { python: 'C:\\Python313\\python.exe', lock: false },
    before: w => void (w.files[`${WIN_HOME}/inbox.lock`] = { text: '', mtimeMs: NOW - 60_000 }) },
  { name: 'outside the three folders, under %SystemRoot%, with the inbox down', toast: NOT_RUNNING, world: { python: 'C:\\Windows\\Temp\\python.exe', lock: false, env: { ...WIN_ENV, SystemRoot: 'C:\\Windows' } },
    before: w => void (w.files[`${WIN_HOME}/inbox.lock`] = { text: '', mtimeMs: NOW - 60_000 }) },
  { name: 'a home from SIGNOFF_INBOX_HOME', toast: NO_KEY, world: { env: { ...WIN_ENV, SIGNOFF_INBOX_HOME: WIN_HOME } } },
  { name: 'a plugin root that is no drive path', toast: NO_KEY, world: { pluginAt: null } },
]
for (const c of KEY_CASES) {
  test(`Windows: nothing starts with ${c.name}, and /signoff:open and the panel say why`, async ($, on) => {
    const { w, after } = winWorld(on, c.world)
    c.before?.(w)
    w.state([{ id: ID, waiting: 2 }])
    await start($, { cwd: c.world?.cwd ?? `${c.world?.root ?? WIN_ROOT}\\src` })
    await after(15_000, { isAlive: c.toast !== NOT_RUNNING })
    expect(await bandTexts($)).toEqual(['engine'])
    await openCommand($)
    const panel = await $.ui.mount({ ...pane(), surface: 'terminal' })
    await panel.press({ key: 'all' })
    await panel.unmount()
    expect([w.ran, w.toasts]).toEqual([[], [c.toast, c.toast]])
    expect(c.toast.length).toBeLessThanOrEqual(120)
    expect(w.toasts.join('\n')).not.toMatch(/[A-Za-z]:\\|python/) // fixed text: no path
  })
}

test('Windows: a refused key is checked again only when inbox.json changes, not at every look', async ($, on) => {
  const { w, after } = winWorld(on, { isFile: false }) // the key's .exe is not there: refused after the listing
  w.state([{ id: ID, waiting: 2 }])
  await start($, { cwd: WIN_CWD })
  await after(60_000) // a dozen looks
  const checks = () => w.reads.filter(p => p === `${WIN_HOME}/inbox.json`).length
  const listings = () => w.looked.filter(p => p === `list:${WIN_HOME}/projects`).length
  const exeLooks = () => w.looked.filter(p => p === PY).length
  expect([w.ran, checks(), listings(), exeLooks()]).toEqual([[], 1, 1, 1])
  w.files[PY] = { text: '', mtimeMs: NOW }
  serving(w, { version: '0.6.2', python: PY }, WIN_HOME) // an inbox restarted: inbox.json changes
  await after(5000)
  expect(w.ran).toEqual([winArgv(PY, 'inbox', 'home')])
  expect((await bandTexts($))[0]).toBe('Signoff: 2 waiting · /signoff:open')
})

test('Windows: a key refused only as the inbox was not running is checked again once it runs, inbox.json unchanged', async ($, on) => {
  const own = 'C:\\Python313\\python.exe' // outside the three folders: taken only while the inbox lives
  const { w, after } = winWorld(on, { python: own })
  w.files[`${WIN_HOME}/inbox.lock`] = { text: '', mtimeMs: NOW - 60_000 } // the machine slept: a stale lock
  w.state([{ id: ID, waiting: 2 }])
  await start($, { cwd: WIN_CWD })
  await after(30_000, { isAlive: false }) // still asleep; inbox.json stays as it was throughout
  expect(w.ran).toEqual([])
  await after(10_000) // awake: the lock is fresh again
  expect(w.ran).toEqual([winArgv(own, 'inbox', 'home')])
  expect((await bandTexts($))[0]).toBe('Signoff: 2 waiting · /signoff:open')
})

test('Windows: a key refused as the inbox was not running is not checked again at each look while it stays down', async ($, on) => {
  const own = 'C:\\Python313\\python.exe' // outside the three folders: taken only while the inbox lives
  const { w, after } = winWorld(on, { python: own })
  w.files[`${WIN_HOME}/inbox.lock`] = { text: '', mtimeMs: NOW - 60_000 } // a stopped inbox: a stale lock
  w.state([{ id: ID, waiting: 2 }])
  await start($, { cwd: WIN_CWD })
  await after(60_000, { isAlive: false }) // a dozen looks
  const checks = w.reads.filter(p => p === `${WIN_HOME}/inbox.json`).length
  const listings = w.looked.filter(p => p === `list:${WIN_HOME}/projects`).length
  expect([w.ran, checks, listings]).toEqual([[], 1, 1]) // the first look's check only
})

test('Windows: a python outside the three folders starts while the inbox lives, with no Restart row for an older inbox', async ($, on) => {
  const own = 'C:\\Python313\\python.exe'
  const { w, after } = winWorld(on, { python: own })
  w.manifest = MINE
  serving(w, { python: own }, WIN_HOME) // no version: an inbox before 0.6.2, older than this plugin
  w.state([{ id: ID, waiting: 1 }])
  await start($, { cwd: WIN_CWD })
  await after(5000)
  expect((await bandTexts($))[0]).toBe('Signoff: 1 waiting · inbox out of date · /signoff:open')
  await openCommand($)
  const { buttons } = await paneButtons($)
  expect(buttons.map(b => b.key)).not.toContain('restart')
  expect(w.toasts).toEqual([OLDER])
  expect(w.ran).toEqual([winArgv(own, 'inbox', 'home'), winArgv(own, 'inbox', 'rows', WIN_CWD)])
  expect(w.ran.some(argv => argv.includes('stop'))).toBe(false)
})

test('Windows: Restart the inbox stops and opens it through the checked python, in the home', async ($, on) => {
  const { w, after } = winWorld(on)
  w.manifest = MINE
  serving(w, { version: '0.6.1', python: PY }, WIN_HOME)
  await start($, { cwd: WIN_CWD })
  await after(5000)
  await openCommand($)
  const panel = await $.ui.mount({ ...pane(), surface: 'terminal' })
  await panel.press({ key: 'restart' })
  await panel.unmount()
  expect(w.ran.slice(2)).toEqual([winArgv(PY, 'inbox', 'stop'), winArgv(PY, 'inbox', 'open')])
  expect([w.cwds, w.toasts]).toEqual([Array(4).fill(WIN_HOME), [RESTARTED]])
})

test('Windows: the home is %LOCALAPPDATA%\\signoff, else %USERPROFILE%\\AppData\\Local\\signoff; a relative one is none', async ($, on) => {
  const { w, after } = winWorld(on, { env: { OS: 'Windows_NT', USERPROFILE: 'C:\\Users\\test', ProgramFiles: 'C:\\Program Files' } })
  w.state([{ id: ID, waiting: 3 }])
  await start($, { cwd: WIN_CWD })
  await after(5000)
  expect((await bandTexts($))[0]).toBe('Signoff: 3 waiting · /signoff:open') // USERPROFILE's AppData\Local is the same home here
  expect(w.cwds).toEqual([WIN_HOME])
})

for (const env of [{ ...WIN_ENV, LOCALAPPDATA: 'AppData\\Local' }, { OS: 'Windows_NT' }, { ...WIN_ENV, SIGNOFF_INBOX_HOME: 'signoff' }]) {
  test(`Windows: no home to look at with ${JSON.stringify(env)}`, async ($, on) => {
    const { w, after } = winWorld(on, { env })
    await start($, { cwd: WIN_CWD })
    await after(15_000)
    expect([w.ran, w.fsCalls]).toEqual([[], 0])
  })
}

// AD-45's table: the session's project on Windows, as the mod picks it from projects/ and as the hooks' project_root()
// names it (test_hooks.py::WindowsPaths makes these folders on Windows and runs project_root on the rows without
// python: false: a noted root's form, a UNC or \\?\ start, a stream and another drive are no folder it can make).
type WinPathCase = { why: string; roots: Record<string, string>; session: string; project: string | null; python?: false }
// windows paths cases: begin
const WINDOWS_PATH_CASES: WinPathCase[] = [
  {"why": "C:\\proj does not hold C:\\project2", "roots": {"0000000000000001": "C:\\proj", "0000000000000002": "C:\\project2"}, "session": "C:\\project2\\src", "project": "0000000000000002"},
  {"why": "case does not count", "roots": {"0000000000000001": "C:\\proj", "0000000000000002": "C:\\project2"}, "session": "C:\\Project2\\src", "project": "0000000000000002"},
  {"why": "a session at a root is that project", "roots": {"0000000000000001": "C:\\proj"}, "session": "C:\\PROJ", "project": "0000000000000001"},
  {"why": "the longest root that holds it wins", "roots": {"0000000000000001": "C:\\proj", "0000000000000002": "C:\\proj\\sub"}, "session": "C:\\proj\\sub\\a", "project": "0000000000000002"},
  {"why": "a noted root with a trailing \\", "roots": {"0000000000000001": "C:\\proj\\"}, "session": "C:\\proj\\a", "project": "0000000000000001", "python": false},
  {"why": "a noted root with /", "roots": {"0000000000000001": "C:/proj"}, "session": "C:\\proj\\a", "project": "0000000000000001", "python": false},
  {"why": "a UNC root is never one", "roots": {"0000000000000001": "\\\\host\\share\\proj"}, "session": "C:\\proj\\a", "project": null, "python": false},
  {"why": "a UNC session is in no project", "roots": {"0000000000000001": "C:\\proj"}, "session": "\\\\host\\share\\proj", "project": null, "python": false},
  {"why": "a \\\\?\\ session is in no project", "roots": {"0000000000000001": "C:\\proj"}, "session": "\\\\?\\C:\\proj\\a", "project": null, "python": false},
  {"why": "a session with a : past its drive is in no project", "roots": {"0000000000000001": "C:\\proj"}, "session": "C:\\proj\\a:b", "project": null, "python": false},
  {"why": "another drive", "roots": {"0000000000000001": "C:\\proj"}, "session": "D:\\proj\\a", "project": null, "python": false}
]
// windows paths cases: end

for (const c of WINDOWS_PATH_CASES) {
  test(`Windows paths: ${c.why}`, async ($, on) => {
    const { w, after } = winWorld(on, { root: 'C:\\', cwd: c.session })
    delete w.files[`${WIN_HOME}/projects/${ID}.json`]
    const ids = Object.keys(c.roots)
    for (const [id, root] of Object.entries(c.roots)) w.files[`${WIN_HOME}/projects/${id}.json`] = { text: JSON.stringify({ schema: 1, id, root, name: 'x' }), mtimeMs: NOW }
    w.state(ids.map((id, k) => ({ id, waiting: k + 1 })))
    await start($, { cwd: c.session })
    await after(5000)
    const shown = (await bandTexts($))[0]
    expect(shown).toBe(c.project ? `Signoff: ${ids.indexOf(c.project) + 1} waiting · /signoff:open` : 'engine')
    expect(gitLooks(w)).toEqual([])
  })
}

test('a survey takes the band', async ($, on) => {
  const { w, after } = world(on)
  w.state([{ id: ID, waiting: 2 }])
  await start($)
  await after(5000)
  const ui = await $.ui.mount({ ...band({ hasSurvey: true }), surface: 'terminal' })
  expect((await ui.findAll({ type: 'Text' })).map(t => t.text)).toEqual(['engine'])
  await ui.unmount()
})

const lists = (w: World) => w.looked.filter(p => p === `list:${REQUESTS}`).length

test('a new request goes to the session once: one command for its id, one submit of its line, framed as from the plugin', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000) // the first live look sets the mark; no requests folder yet, so nothing is listed
  expect([w.marks, lists(w)]).toEqual([{ since: NOW + 5000 - 10_000, sent: [], project: ID }, 0])
  request(w, 1, clock.now())
  await after(5000)
  expect(w.ran.at(-1)).toEqual([SIGNOFF, 'inbox', 'requests', `${ROOT}/src`, ID, R(1)])
  // As the command printed it, not asUser, and marked handed over before it went.
  expect(w.submits).toEqual([{ text: lineOf(R(1), 'message 1'), asUser: undefined, sent: [R(1)] }])
  expect(w.marks).toEqual({ since: NOW + 5000 - 10_000, sent: [R(1)], project: ID }) // the project stays beside it
  await after(30_000) // the folder's time is unchanged: no listing, no process
  expect([requestRuns(w), w.submits.length, lists(w)]).toEqual([[asked(1)], 1, 1])
  request(w, 2, clock.now())
  request(w, 3, clock.now())
  await after(5000)
  expect(requestRuns(w).at(-1)).toEqual(asked(2, 3))
  expect(w.submits.at(-1)?.text).toBe(`${lineOf(R(2), 'message 2')}\n${lineOf(R(3), 'message 3')}`)
  const shown = [...w.toasts, ...w.statuses.map(String), ...w.logs, ...w.submits.map(s => s.text)].join('\n')
  expect(shown).not.toContain('127.0.0.1') // the command's stderr holds a link: never read
})

test('a done, temporary, older, linked, folder or misnamed entry is listed but starts no process', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000)
  const at = clock.now()
  request(w, 1, at)
  done(w, 1, at)
  w.files[`${REQUESTS}/.tmp-${R(2)}.json`] = { text: '{}', mtimeMs: at }
  request(w, 3, NOW - 5001) // before the mark: the SessionStart hand-over's
  request(w, 4, at)
  w.files[`${REQUESTS}/${R(4)}.json`] = { text: '', mtimeMs: at, isLink: true }
  w.files[`${REQUESTS}/${R(5)}.json`] = { text: '', mtimeMs: at, kind: 'dir' }
  w.files[`${REQUESTS}/${R(6).replace('0', 'A')}.json`] = { text: '', mtimeMs: at }
  w.files[`${REQUESTS}/${R(7)}.json.bak`] = { text: '', mtimeMs: at }
  await after(5000)
  expect([lists(w), requestRuns(w)]).toEqual([1, []])
  done(w, 3, clock.now()) // `signoff inbox done`: listed again, nothing new
  await after(5000)
  expect([lists(w), requestRuns(w)]).toEqual([2, []])
})

test('a reload hands nothing over again: the marks stay in $.state, dropping only the ids marked done here', async ($, on) => {
  const { w, after, clock } = world(on)
  request(w, 1, NOW - 1000)
  request(w, 9, NOW - 1000)
  done(w, 9, NOW - 500) // `signoff inbox done` since
  // R(8) is not in this folder: another project's, handed over before a /cd, so it stays marked.
  w.marks = { since: NOW - 20_000, sent: [R(1), R(8), R(9)] }
  await start($)
  await after(10_000)
  expect([requestRuns(w), w.submits]).toEqual([[], []])
  expect(w.marks).toEqual({ since: NOW - 20_000, sent: [R(1), R(8)], project: ID })
  request(w, 2, clock.now())
  await after(5000)
  expect([requestRuns(w), w.marks?.sent]).toEqual([[asked(2)], [R(1), R(8), R(2)]])
})

test('a /clear sets a new mark: what waits from before is the clear hand-over, and what comes after goes', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  await after(5000)
  await after(20_000)
  expect([w.submits.length, lists(w)]).toEqual([1, 1])
  await $.session.end({ reason: 'clear', sessionId: 's1', resume: { id: 's1' } })
  w.marks = null as Marks // Claude Code empties $.state at a /clear; the module stays
  await after(5000)
  expect(lists(w)).toBe(2) // this load's notes went with the clear: listed again, the folder unchanged
  expect([w.marks?.since, w.submits.length]).toEqual([clock.now() - 10_000, 1])
  request(w, 2, clock.now())
  await after(5000)
  expect(requestRuns(w).at(-1)).toEqual(asked(2))
  expect(w.submits).toHaveLength(2)
})

test('a session open before the inbox lived gets its mark at the first live look, and a request after it goes', async ($, on) => {
  const { w, after, clock } = world(on, { lock: false })
  await start($)
  await after(30_000)
  expect(w.marks).toBeNull()
  w.files[`${SO}/inbox.lock`] = { text: '', mtimeMs: clock.now() }
  request(w, 1, clock.now()) // the first message from the new inbox, at once
  await after(5000)
  expect(w.marks?.since).toBe(clock.now() - 10_000)
  expect(requestRuns(w)).toEqual([asked(1)])
  expect(w.submits).toHaveLength(1)
})

test('a reply that is not exactly what was asked hands nothing over', async ($, on) => {
  const { w, after, clock } = world(on)
  const good = (ids: string[]) => answer(w, REQUESTS, ids)
  const json = (value: unknown): Ran => ({ stdout: `${JSON.stringify(value)}\n`, exitCode: 0 })
  const one = (id: string, line: string) => json({ requests: [{ id, line }], gone: [] })
  const BAD: ((ids: string[]) => Ran)[] = [
    () => ({ stdout: '', exitCode: 1 }),
    ids => ({ ...good(ids), exitCode: 2 }),
    ids => ({ ...good(ids), isStdoutTruncated: true }),
    () => ({ stdout: '{', exitCode: 0 }),
    () => json([]),
    ids => json({ requests: { [ids[0] ?? '']: 'x' }, gone: [] }),
    ids => json({ requests: [{ id: ids[0], line: lineOf(ids[0] ?? '', 'x') }] }),
    () => json({ requests: [], gone: [] }), // names none of the ids asked
    ids => json({ requests: ['x'], gone: ids }),
    () => one(R(99), lineOf(R(99), 'not asked')),
    ids => json({ requests: [{ id: ids[0], line: lineOf(ids[0] ?? '', 'x') }], gone: [ids[0]] }),
    ids => json({ requests: [{ id: ids[0], line: lineOf(ids[0] ?? '', 'x') }, { id: ids[0], line: lineOf(ids[0] ?? '', 'x') }], gone: [] }),
    ids => json({ requests: [{ id: 7, line: lineOf(ids[0] ?? '', 'x') }], gone: [] }),
    ids => one(ids[0] ?? '', `Hello. ${lineOf(ids[0] ?? '', 'x')}`),
    ids => one(ids[0] ?? '', lineOf(R(99), 'x')),
    ids => one(ids[0] ?? '', `${lineOf(ids[0] ?? '', 'x')}.`),
    // The first x is the one in `inbox`: a frame broken by a character. A whole frame is the next test's.
    ids => one(ids[0] ?? '', lineOf(ids[0] ?? '', 'x').replace('x', '\x1b[31m')),
    ids => one(ids[0] ?? '', lineOf(ids[0] ?? '', 'x').replace('x', ' ')),
    ids => one(ids[0] ?? '', lineOf(ids[0] ?? '', 'x').replace('x', '‮')),
  ]
  await start($)
  await after(5000)
  for (const [k, bad] of BAD.entries()) {
    w.requestsOut = bad
    request(w, k + 1, clock.now()) // a change of the folder: listed and asked at once, whatever failed before
    await after(5000)
    expect([k, requestRuns(w).length, w.submits]).toEqual([k, k + 1, []])
  }
  // A line of 4096 characters is still one.
  w.requestsOut = ids => one(ids.at(-1) ?? '', lineOf(ids.at(-1) ?? '', 'x'.repeat(4096 - lineOf('', '').length - 16)))
  request(w, 50, clock.now())
  await after(5000)
  expect(w.submits.map(s => s.text.length)).toEqual([4096])
})

// An older Python's Unicode table (3.9: Unicode 13) lets through a character JavaScript calls format (U+0890).
test('a line with its frame and own id that is not one line here is marked, not sent: the others go, and it holds up nothing', async ($, on) => {
  const { w, after, clock } = world(on)
  const BAD = ['࢐', '\u{13439}', '\x1b[31m', 'x\nSignoff inbox: y', ' ', 'x'.repeat(4096)]
  let bad = ''
  let badId = ''
  w.requestsOut = ids => {
    const reply = JSON.parse(answer(w, REQUESTS, ids).stdout) as { requests: { id: string; line: string }[]; gone: string[] }
    for (const r of reply.requests) if (r.id === badId) r.line = r.line.replace(/"message \d+"/, `"${bad}"`)
    return { stdout: `${JSON.stringify(reply)}\n`, exitCode: 0 }
  }
  await start($)
  await after(5000)
  for (const [k, text] of BAD.entries()) {
    const [a, b, c] = [3 * k + 1, 3 * k + 2, 3 * k + 3]
    ;[bad, badId] = [text, R(b)]
    const at = clock.now()
    for (const n of [a, b, c]) request(w, n, at + n) // the bad one between two good ones
    await after(5000)
    expect([k, requestRuns(w).at(-1)]).toEqual([k, asked(a, b, c)]) // the one before is not asked again
    expect([k, w.submits.at(-1)?.text]).toEqual([k, `${lineOf(R(a), `message ${a}`)}\n${lineOf(R(c), `message ${c}`)}`])
    expect(w.marks?.sent.slice(-3)).toEqual([R(a), R(b), R(c)]) // marked, not done: a later session start may hand it over
    expect(w.logs.join('\n')).not.toContain(text)
  }
  // A dropped submit unmarks only what it held.
  w.drop = 'a Stop hook stands'
  ;[bad, badId] = ['࢑', R(30)]
  for (const n of [29, 30]) request(w, n, clock.now() + n)
  await after(5000)
  expect([w.submits.at(-1)?.text, w.marks?.sent.slice(-1)]).toEqual([lineOf(R(29), 'message 29'), [R(30)]])
  w.drop = undefined
  await after(60_000)
  expect(requestRuns(w).slice(-1)).toEqual([asked(29)])
  // A reply with only such a line: nothing sent, nothing failed, so nothing tried again.
  const [runs, submits] = [requestRuns(w).length, w.submits.length]
  ;[bad, badId] = ['࢐', R(40)]
  request(w, 40, clock.now())
  await after(125_000)
  expect([requestRuns(w).length, w.submits.length, w.marks?.sent.at(-1)]).toEqual([runs + 1, submits, R(40)])
})

test('the requests mark is written once, not at every look', async ($, on) => {
  const { w, after } = world(on)
  await start($)
  await after(30_000)
  expect(w.order.filter(o => o === 'set:requests')).toHaveLength(1)
})

// A coarse clock (HFS+ 1 s, FAT 2 s, a network home) gives a listing and a write right after it the same folder time.
test('a write in the same time tick as the listing goes: a listing under 2 s after the folder time is made again, once', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000)
  const tick = clock.now() + 5000 // the next look's own time
  request(w, 1, tick)
  await after(5000)
  expect([requestRuns(w), lists(w)]).toEqual([[asked(1)], 1])
  request(w, 2, tick) // after that listing, in its tick: the folder's time stays
  await after(5000)
  expect([requestRuns(w).at(-1), lists(w)]).toEqual([asked(2), 2])
  await after(30_000)
  expect(lists(w)).toBe(2)
})

test('a failed batch from a listing in the folder time tick waits the 60 s, not the next look', async ($, on) => {
  const { w, after, clock } = world(on)
  w.requestsOut = () => ({ stdout: '', exitCode: 1 })
  await start($)
  await after(5000)
  request(w, 1, clock.now() + 5000) // the next look's own time
  await after(5000)
  expect(requestRuns(w)).toHaveLength(1)
  await after(5000)
  expect(requestRuns(w)).toHaveLength(1)
  await after(55_000)
  expect(requestRuns(w)).toEqual([asked(1), asked(1)])
})

// The project follows the session's root: a `/cd` or a worktree move, never a Bash `cd`.
test('a Bash cd moves nothing: the project, the folder the command gets and the mark stay', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000)
  const mark = w.marks
  w.cwd = '/work'
  request(w, 1, clock.now())
  await after(10_000)
  expect([requestRuns(w), w.marks?.since]).toEqual([[asked(1)], mark?.since])
})

// A /cd moves the root; `inbox requests` gets a folder in the root's project.
test('a /cd into another noted project and back: each root gets its own project, and delivery goes on with no folder change', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  await after(5000)
  expect(w.submits.map(s => s.text)).toEqual([lineOf(R(1), 'message 1')])
  w.root = '/work'
  w.files[`${SO}/requests/${OTHER}/${R(7)}.json`] = {
    text: JSON.stringify({ schema: 1, id: R(7), kind: 'todo', ref: 'Ship it', text: 'elsewhere', at: '' }),
    mtimeMs: clock.now(),
  }
  request(w, 2, clock.now()) // to the first project, while the session is away
  await after(5000)
  expect(requestRuns(w).at(-1)).toEqual(['/work', OTHER, R(7)])
  w.root = `${ROOT}/src`
  await after(5000) // no write since: the first project's folder is listed again all the same
  expect(requestRuns(w).at(-1)).toEqual(asked(2))
  await after(30_000)
  // Every command got a folder in its project, and nothing went twice (R(1) was handed over before the /cd).
  expect(w.ran.filter(argv => argv[2] === 'requests' && argv[3] === '/work' && argv[4] !== OTHER)).toEqual([])
  expect(w.submits.map(s => s.text)).toEqual([lineOf(R(1), 'message 1'), lineOf(R(7), 'elsewhere'), lineOf(R(2), 'message 2')])
})

// The demo project (ROOT) is nested in /work. A root change sets a new mark, as a /clear does: the older requests of
// the project it moves into come at a later session start with no other live session of the project.
test('a /cd into a nested project hands over only what is written after it; back out and in, nothing twice', async ($, on) => {
  const { w, after, clock } = world(on, { cwd: '/work' })
  request(w, 1, NOW - 60_000) // in the nested project, long before the /cd
  request(w, 2, NOW - 60_000, 'outer, before the mark', `${SO}/requests/${OTHER}`) // the session's own start had it
  await start($, { cwd: '/work' })
  await after(10_000)
  expect(requestRuns(w)).toEqual([])
  w.root = `${ROOT}/src`
  await after(5000)
  expect([requestRuns(w), w.marks?.since]).toEqual([[], clock.now() - 10_000])
  request(w, 3, clock.now())
  await after(5000)
  expect(requestRuns(w)).toEqual([asked(3)])
  w.root = '/work'
  await after(10_000)
  w.root = `${ROOT}/src`
  await after(10_000)
  expect([requestRuns(w), w.submits.map(s => s.text)]).toEqual([[asked(3)], [lineOf(R(3), 'message 3')]])
})

test('a /cd while a submit waits on the engine: once it is dropped, the next look sets the new project mark', async ($, on) => {
  const { w, after, clock } = world(on)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  w.drop = 'a Stop hook stands'
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  await after(5000)
  expect(w.submits).toHaveLength(1)
  w.root = '/work'
  await after(5000)
  release() // dropped: its ids are unmarked; the next look sets the new project's mark
  await after(5000)
  expect([w.marks?.project, w.marks?.since, w.marks?.sent]).toEqual([OTHER, clock.now() - 10_000, []])
})

// The project the mark is for is in $.state with it, so a reload between a /cd and the next look still resets it.
test('a reload after a /cd: the held mark is the other project, so a new one is set and nothing older goes', async ($, on) => {
  const { w, after } = world(on, { cwd: '/work' })
  w.marks = { since: NOW - 3_600_000, sent: [], project: ID }
  request(w, 2, NOW - 1_800_000, 'outer, half an hour old', `${SO}/requests/${OTHER}`)
  await start($, { cwd: '/work' })
  await after(10_000)
  expect([requestRuns(w), w.marks]).toEqual([[], { since: NOW + 5000 - 10_000, sent: [], project: OTHER }])
})

test('a held mark with no project (a build before this one) takes the current project and keeps its time', async ($, on) => {
  const { w, after } = world(on)
  w.marks = { since: NOW - 20_000, sent: [] }
  request(w, 1, NOW - 15_000)
  await start($)
  await after(5000)
  expect([requestRuns(w), w.marks?.since, w.marks?.project]).toEqual([[asked(1)], NOW - 20_000, ID])
})

test('a root that leaves every project and then moves into another: a new mark there, nothing from meanwhile', async ($, on) => {
  const { w, after, clock } = world(on, { links: { '/else': '/else' } })
  await start($)
  await after(5000)
  w.root = '/else' // an existing folder outside every project
  await after(5000)
  request(w, 2, clock.now(), 'outer, while outside', `${SO}/requests/${OTHER}`)
  await after(20_000)
  w.root = '/work'
  await after(5000)
  expect([requestRuns(w), w.marks?.project, w.marks?.since]).toEqual([[], OTHER, clock.now() - 10_000])
})

test('a /cd within one project keeps the mark, and the command gets the new root', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000)
  const since = w.marks?.since ?? 0
  await after(30_000)
  w.root = `${ROOT}/docs`
  request(w, 1, since + 1000) // after the mark, well before this look: a new mark would leave it out
  await after(5000)
  expect([requestRuns(w), w.marks?.since, clock.now() - since > 30_000]).toEqual([[[`${ROOT}/docs`, ID, R(1)]], since, true])
})

test('a $.state with per-project marks (a build before this one) reads by its session mark', async ($, on) => {
  const { w, after } = world(on)
  request(w, 1, NOW - 60_000)
  request(w, 2, NOW - 10_000)
  w.marks = { since: NOW - 20_000, sent: [], projects: { [ID]: 0 } }
  await start($)
  await after(5000)
  expect(requestRuns(w)).toEqual([asked(2)])
})

// The folder the project was found for is the one the command gets, even if the root moved meanwhile.
test('inbox requests gets the folder its project was found for, not where the session is when it runs', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  const files = w.files
  w.files = new Proxy(files, {
    ownKeys(target) {
      if (w.looked.at(-1) === `list:${REQUESTS}`) w.root = '/work' // a /cd right after the listing
      return Reflect.ownKeys(target)
    },
  })
  await after(5000)
  expect(requestRuns(w)[0]).toEqual(asked(1))
})

test('a project change starts the failure count afresh: the new project gets its three retries', async ($, on) => {
  const { w, after, clock } = world(on)
  w.requestsOut = () => ({ stdout: '', exitCode: 1 })
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  await after(5000)
  await after(200_000)
  expect(requestRuns(w)).toHaveLength(4) // one and its three retries: no more by time
  w.root = '/work'
  request(w, 2, clock.now(), 'outer', `${SO}/requests/${OTHER}`)
  await after(5000)
  await after(60_000)
  expect(requestRuns(w).slice(4)).toEqual([
    ['/work', OTHER, R(2)],
    ['/work', OTHER, R(2)],
  ])
})

test('a failed hand-over is tried again after 60 s, three times in a row, then at the folder next change', async ($, on) => {
  const { w, after, clock } = world(on)
  const fail = () => ({ stdout: '', exitCode: 1 })
  w.requestsOut = fail
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  await after(5000)
  expect(requestRuns(w)).toHaveLength(1)
  await after(55_000)
  expect(requestRuns(w)).toHaveLength(1)
  await after(5000)
  expect(requestRuns(w)).toEqual([asked(1), asked(1)])
  await after(120_000)
  expect(requestRuns(w)).toHaveLength(4) // the third try in a row
  await after(300_000)
  expect(requestRuns(w)).toHaveLength(4)
  w.requestsOut = undefined
  request(w, 2, clock.now())
  await after(5000)
  expect(requestRuns(w).at(-1)).toEqual(asked(1, 2))
  expect(w.submits).toHaveLength(1)
  // A batch that went resets the count: the next failure is tried again after 60 s.
  w.requestsOut = fail
  request(w, 3, clock.now())
  await after(5000)
  await after(60_000)
  expect(requestRuns(w).slice(-2)).toEqual([asked(3), asked(3)])
})

test('a dropped submit is unmarked and tried again; the log says it was dropped, never the text or reason', async ($, on) => {
  const { w, after, clock } = world(on)
  w.drop = 'a Stop hook stands'
  await start($)
  await after(5000)
  request(w, 1, clock.now(), 'private words')
  await after(5000)
  expect([w.submits.length, w.marks?.sent]).toEqual([1, []])
  w.drop = undefined
  await after(60_000)
  expect(w.submits.map(s => s.text)).toEqual([lineOf(R(1), 'private words'), lineOf(R(1), 'private words')])
  expect(w.marks?.sent).toEqual([R(1)])
  expect(w.logs.some(l => l.startsWith('signoff:'))).toBe(true)
  expect(w.logs.join('\n')).not.toMatch(/private words|Stop hook/)
})

// After an Esc, Claude Code drops a plugin's prompt until the user sends input: that input's turn.start.
const STOP = 'the session was stopped and nobody has sent input since'
const turn = ($: Engine, agentId?: string) => $.turn.start({ text: 'go on', turnId: 't1', ...(agentId && { agentId }) })
const spent = (w: World) => [w.fsCalls, w.ran.length, w.submits.length]

/** A request on its way while a Stop stands, its submit dropped at this look. */
async function dropOne(w: World, after: (ms: number) => Promise<void>, now: () => number) {
  w.drop = STOP
  await after(5000)
  request(w, 1, now(), 'private words')
  await after(5000)
  expect([w.submits.length, w.marks?.sent]).toEqual([1, []])
}

test('a request dropped after an Esc goes when the user goes on four minutes later, its retries used up, with no process', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await dropOne(w, after, clock.now)
  await after(240_000)
  expect(requestRuns(w)).toHaveLength(4) // one and its three retries: no more by time
  w.drop = undefined // the user typed: no Stop stands
  expect(await turn($)).toEqual({ turnId: 'engine t1' })
  await after(1000) // no look is due yet: the turn itself sends
  expect(requestRuns(w)).toHaveLength(4)
  expect(w.submits).toHaveLength(5)
  expect(w.submits.at(-1)).toEqual({ text: lineOf(R(1), 'private words'), asUser: undefined, sent: [R(1)] }) // marked first
  await after(600_000)
  await turn($)
  await after(5000)
  expect([requestRuns(w).length, w.submits.length, w.marks?.sent]).toEqual([4, 5, [R(1)]])
})

test('a turn with nothing held costs nothing: none waits, a request went, or one failed without a drop', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000)
  const free = async () => {
    const before = [...spent(w), w.order.length]
    expect(await turn($)).toEqual({ turnId: 'engine t1' })
    await after(1000)
    expect([...spent(w), w.order.length]).toEqual(before)
    await after(4000)
  }
  await free()
  request(w, 1, clock.now())
  await after(5000)
  await free()
  w.requestsOut = () => ({ stdout: '', exitCode: 1 })
  request(w, 2, clock.now())
  await after(5000)
  await free() // a failed command keeps its rule: the retry after 60 s, not the turn
  expect(requestRuns(w)).toEqual([asked(1), asked(2)])
  // A request dropped and then delivered by its retry leaves nothing held.
  w.requestsOut = undefined
  w.drop = STOP
  request(w, 3, clock.now())
  await after(5000)
  w.drop = undefined
  await after(60_000)
  await free()
  expect(w.submits).toHaveLength(3)
})

test('a turn before the drop is not the next one: the dropped request waits for its retry', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000)
  await turn($)
  w.drop = STOP
  request(w, 1, clock.now())
  await after(30_000)
  expect(w.submits).toHaveLength(1)
})

test('a subagent turn never sends what is held: no call at it, and none at the look after it', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await dropOne(w, after, clock.now)
  const before = spent(w)
  expect(await turn($, 'agent-1')).toEqual({ turnId: 'engine t1' })
  await after(1000)
  expect(spent(w)).toEqual(before)
  await after(9000)
  expect(w.submits).toHaveLength(1)
})

test('dropped again at the turn it stays, with no process, and is delivered at the turn after', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await dropOne(w, after, clock.now)
  await after(240_000)
  for (const n of [5, 6, 7]) {
    await turn($) // a plugin above that always drops
    await after(10_000)
    expect([requestRuns(w).length, w.submits.length, w.marks?.sent]).toEqual([4, n, []])
  }
  await after(300_000) // no timer of its own
  expect([requestRuns(w).length, w.submits.length]).toEqual([4, 7])
  w.drop = undefined
  await turn($)
  await after(1000)
  expect([requestRuns(w).length, w.submits.length, w.marks?.sent]).toEqual([4, 8, [R(1)]])
  expect(w.submits.map(s => s.asUser).filter(Boolean)).toEqual([])
  expect([...w.toasts, ...w.logs].join('\n')).not.toMatch(/private words|stopped and nobody/)
})

test('a turn just before the retry is due: the request goes once, with no process', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await dropOne(w, after, clock.now)
  await after(59_000)
  w.drop = undefined
  await turn($)
  await after(120_000)
  expect([requestRuns(w), w.submits.length, w.marks?.sent]).toEqual([[asked(1)], 2, [R(1)]])
})

test('a turn while the retry waits on the engine: no second copy, and the turn does not wait for it', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await dropOne(w, after, clock.now)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  await after(60_000)
  expect(await turn($)).toEqual({ turnId: 'engine t1' })
  await after(10_000)
  expect(w.submits).toHaveLength(2)
  w.drop = undefined
  release()
  await after(120_000)
  expect([requestRuns(w).length, w.submits.length, w.marks?.sent]).toEqual([2, 2, [R(1)]])
})

test('a turn while the retry is on its way to a drop: the look right after sends it, with no process', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await dropOne(w, after, clock.now)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  await after(60_000)
  await turn($)
  await after(1000) // the turn's own look found the retry on its way
  release() // still dropped: it was refused before the user's input
  await after(1000)
  expect(w.submits).toHaveLength(2)
  w.drop = undefined
  await after(3000)
  expect([requestRuns(w).length, w.submits.length, w.marks?.sent]).toEqual([2, 3, [R(1)]])
})

test('a turn while the first submit is on its way to a drop: the look right after sends it', async ($, on) => {
  const { w, after, clock } = world(on)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  w.drop = STOP
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  await after(5000)
  await turn($) // nothing is known dropped yet
  release()
  await after(1000)
  w.drop = undefined
  await after(4000)
  expect([requestRuns(w).length, w.submits.length, w.marks?.sent]).toEqual([1, 2, [R(1)]])
})

test('a request written since the drop: the held one at the turn, the new one at the next look', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await dropOne(w, after, clock.now)
  await after(20_000)
  request(w, 2, clock.now())
  await after(3000) // past the clock tick's 2 s, before any look
  w.drop = undefined
  await turn($)
  await after(1000)
  expect([requestRuns(w), w.submits.at(-1)?.text]).toEqual([[asked(1)], lineOf(R(1), 'private words')])
  await after(1000)
  expect([requestRuns(w), w.submits.at(-1)?.text]).toEqual([[asked(1), asked(2)], lineOf(R(2), 'message 2')])
})

test('the turn does not wait for the resend, and a reload during it finds the request marked', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await dropOne(w, after, clock.now)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  w.drop = undefined
  expect(await turn($)).toEqual({ turnId: 'engine t1' })
  await after(1000)
  expect([w.submits.length, w.marks?.sent]).toEqual([2, [R(1)]]) // $.state, all that a reload keeps
  await turn($)
  await after(10_000)
  expect(w.submits).toHaveLength(2)
  release()
  await after(5000)
  expect(w.submits).toHaveLength(2)
})

// A batch whose submit was out when its load ended: the engine may still run it, or an Esc dropped it, which the
// dead load could not unmark. Its ids are in $.state's out until a main turn settles it.
test('a hand-over writes out before its submit and clears it once entered', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  await after(5000)
  expect(w.outAtSubmit).toEqual([[R(1)]])
  expect(w.marks).toEqual({ since: NOW + 5000 - 10_000, sent: [R(1)], project: ID })
})

test('a submit left out by the last load that was dropped goes again at the second turn', async ($, on) => {
  const { w, after } = world(on)
  request(w, 1, NOW - 1000)
  w.marks = { since: NOW - 20_000, sent: [R(1)], project: ID, out: [R(1)] }
  await start($)
  await after(10_000)
  expect([requestRuns(w), w.submits]).toEqual([[], []]) // marked: the engine may still hold it
  await turn($) // its text holds no line of the batch: no copy yet
  await after(10_000)
  expect([requestRuns(w), w.submits]).toEqual([[], []])
  await turn($)
  await after(5000)
  expect([requestRuns(w), w.submits.map(s => s.text)]).toEqual([[asked(1)], [lineOf(R(1), 'message 1')]])
  expect(w.marks).toEqual({ since: NOW - 20_000, sent: [R(1)], project: ID })
  await turn($)
  await turn($)
  await after(10_000)
  expect(w.submits).toHaveLength(1)
})

test('a submit left out by the last load that entered is let go at its own turn, with no copy', async ($, on) => {
  const { w, after } = world(on)
  request(w, 1, NOW - 1000)
  w.marks = { since: NOW - 20_000, sent: [R(1)], project: ID, out: [R(1)] }
  await start($)
  await after(10_000)
  await $.turn.start({ text: `${lineOf(R(1), 'message 1')}\n`, turnId: 't2' }) // the engine ran it: its own turn
  await after(1000)
  expect(w.marks).toEqual({ since: NOW - 20_000, sent: [R(1)], project: ID })
  await turn($)
  await turn($)
  await after(10_000)
  expect([requestRuns(w), w.submits]).toEqual([[], []])
})

test('a hand-over while the last load\'s batch is still unsettled keeps that batch in out, for a load after this one', async ($, on) => {
  const { w, after, clock } = world(on)
  request(w, 1, NOW - 1000)
  w.marks = { since: NOW - 20_000, sent: [R(1)], project: ID, out: [R(1)] }
  await start($)
  await after(10_000)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  request(w, 2, clock.now())
  await after(5000)
  expect(w.outAtSubmit).toEqual([[R(1), R(2)]]) // a reload now: the next load still knows both
  release()
  await after(5000)
  expect(w.marks?.out).toEqual([R(1)]) // the new batch entered; the last load's is still for a turn to settle
})

test('a dropped hand-over while the last load\'s batch is still unsettled keeps that batch in out', async ($, on) => {
  const { w, after, clock } = world(on)
  request(w, 1, NOW - 1000)
  w.marks = { since: NOW - 20_000, sent: [R(1)], project: ID, out: [R(1)] }
  await start($)
  await after(10_000)
  w.drop = STOP
  request(w, 2, clock.now())
  await after(5000)
  expect(w.outAtSubmit).toEqual([[R(1), R(2)]])
  expect(w.marks?.sent).toEqual([R(1)]) // the dropped batch unmarked, the last load's still marked
  expect(w.marks?.out).toEqual([R(1)]) // and still for a turn to settle, after a reload too
})

test('what was marked done since the drop is left out at the turn; with all done, a turn then costs nothing', async ($, on) => {
  const { w, after, clock } = world(on)
  w.drop = STOP
  await start($)
  await after(5000)
  for (const k of [1, 2, 3]) request(w, k, clock.now() + k)
  await after(5000)
  done(w, 2, clock.now())
  await turn($)
  await after(1000)
  expect(w.submits.at(-1)?.text).toBe(`${lineOf(R(1), 'message 1')}\n${lineOf(R(3), 'message 3')}`)
  expect(requestRuns(w)).toEqual([asked(1, 2, 3)])
  for (const k of [1, 3]) done(w, k, clock.now())
  await turn($)
  await after(4000)
  const before = spent(w)
  expect(before[2]).toBe(2) // nothing left to send
  await turn($)
  await after(1000)
  expect(spent(w)).toEqual(before)
})

test('more dropped than a batch holds: the held ten at the turn, then the rest at the next look', async ($, on) => {
  const { w, after, clock } = world(on)
  w.drop = STOP
  await start($)
  await after(5000)
  const at = clock.now()
  for (let k = 1; k <= 12; k++) request(w, k, at + k)
  await after(240_000)
  const runs = requestRuns(w).length
  w.drop = undefined
  await turn($)
  await after(1000)
  expect(requestRuns(w)).toHaveLength(runs)
  expect(w.submits.at(-1)?.text.split('\n')).toHaveLength(10)
  await after(4000)
  expect(requestRuns(w).slice(runs)).toEqual([asked(11, 12)])
  expect(w.marks?.sent).toHaveLength(12)
})

test('a turn with a dead inbox or a failed listing still returns, and the look after it sends with no process', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await dropOne(w, after, clock.now)
  await after(240_000)
  await after(20_000, { isAlive: false })
  w.drop = undefined
  expect(await turn($)).toEqual({ turnId: 'engine t1' })
  await after(1000, { isAlive: false })
  expect(w.submits).toHaveLength(4)
  w.listFailures = 1
  await after(4000)
  expect(w.submits).toHaveLength(4)
  await after(5000)
  expect([requestRuns(w).length, w.submits.length]).toEqual([4, 5])
})

test('a /clear forgets what was held', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await dropOne(w, after, clock.now)
  await $.session.end({ reason: 'clear', sessionId: 's1', resume: { id: 's1' } })
  w.marks = null as Marks
  w.drop = undefined
  const before = spent(w)
  await turn($)
  await after(1000)
  expect(spent(w)).toEqual(before)
  await after(4000) // the new mark's margin takes it in again: from the command, not from what was held
  expect(requestRuns(w)).toEqual([asked(1), asked(1)])
})

test('a project change forgets what was held', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await dropOne(w, after, clock.now)
  w.root = '/work'
  await after(5000)
  w.drop = undefined
  const before = spent(w)
  await turn($)
  await after(1000)
  expect(spent(w)).toEqual(before)
  await after(120_000)
  expect(w.submits).toHaveLength(1)
})

test('a /clear while the engine holds the submit: its drop holds nothing for the new conversation', async ($, on) => {
  const { w, after, clock } = world(on)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  w.drop = STOP
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  await after(5000)
  await after(20_000)
  await $.session.end({ reason: 'clear', sessionId: 's1', resume: { id: 's1' } })
  w.marks = null as Marks
  release()
  await after(1000)
  const before = spent(w)
  await turn($)
  await after(1000)
  expect([spent(w), w.marks]).toEqual([before, null])
  w.drop = undefined
  await after(70_000)
  expect([requestRuns(w).length, w.submits.length]).toEqual([1, 1]) // older than the new mark
})

test('a /cd while the engine holds the submit: its drop holds nothing for the new project', async ($, on) => {
  const { w, after, clock } = world(on)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  w.drop = STOP
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  await after(5000)
  w.root = '/work'
  await after(5000)
  release()
  await after(1000)
  const before = spent(w)
  await turn($)
  await after(1000)
  expect(spent(w)).toEqual(before)
})

for (const wait of [2000, 240_000]) {
  test(`a dropped request never goes where the command refuses the root (a nested project, a turn ${wait} ms on)`, async ($, on) => {
    const { w, after, clock } = world(on)
    await start($)
    await dropOne(w, after, clock.now)
    await after(wait)
    const before = w.submits.length
    w.root = `${ROOT}/nested` // a project of its own the hooks have not noted: inbox requests refuses this root
    w.requestsOut = () => ({ stdout: '', exitCode: 1 })
    w.drop = undefined
    await turn($)
    await after(10_000)
    expect(w.submits.slice(before).map(s => s.text)).toEqual([])
    expect(requestRuns(w).at(-1)).toEqual([`${ROOT}/nested`, ID, R(1)]) // the command was asked, and checked it
  })
}

test('a root that moves while the engine holds the submit: the refused batch is asked again from the new root', async ($, on) => {
  const { w, after, clock } = world(on)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  w.drop = STOP
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  await after(5000)
  w.root = `${ROOT}/docs`
  await after(5000)
  release() // refused: its lines were checked for the old root
  await after(1000)
  w.submitGate = undefined
  w.drop = undefined
  await turn($)
  await after(4000)
  expect([requestRuns(w), w.submits.length]).toEqual([[asked(1), [`${ROOT}/docs`, ID, R(1)]], 2])
})

// Each of these plugins is a module of its own in the kit.
const slowerRequests = {
  name: 'slowerrequests',
  tier: 'prepend' as const,
  register(on: On) {
    on('process.run', async ($, e, next) => {
      const got = await next(e) // the command checked the root it was given
      if (e.argv[2] === 'requests') await $.clock.sleep(7000) // past one look
      return got
    })
  },
}
test('a root that moves while inbox requests runs: nothing is sent, and it is asked again from the new root', { plugins: [slowerRequests] }, async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  await after(5000) // the command runs
  w.root = `${ROOT}/nested` // a project of its own the hooks have not noted
  w.requestsOut = () => ({ stdout: '', exitCode: 1 })
  await after(25_000)
  expect(w.submits).toEqual([])
  expect(requestRuns(w).slice(0, 2)).toEqual([asked(1), [`${ROOT}/nested`, ID, R(1)]])
})

const quickRequests = {
  name: 'quickrequests',
  tier: 'prepend' as const,
  register(on: On) {
    on('process.run', async ($, e, next) => {
      const got = await next(e)
      if (e.argv[2] === 'requests') await $.clock.sleep(3000) // ends before the next look
      return got
    })
  },
}
// A known limit, pinned: the check sees only a move that a look saw.
test('a root that moves while inbox requests runs, with no look between: the reply still goes', { plugins: [quickRequests] }, async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  for (let k = 0; k < 10 && !requestRuns(w).length; k++) await after(1000) // the command runs
  expect(requestRuns(w)).toHaveLength(1)
  w.root = `${ROOT}/nested`
  w.requestsOut = () => ({ stdout: '', exitCode: 1 })
  await after(15_000)
  expect(texts(w)).toEqual([lineOf(R(1), 'message 1')])
})

const slowRequests = {
  name: 'slowrequests',
  tier: 'prepend' as const,
  register(on: On) {
    on('process.run', async ($, e, next) => {
      if (e.argv[2] === 'requests') await $.clock.sleep(3000)
      return next(e)
    })
  },
}
for (const isFailing of [false, true]) {
  test(`a /clear during inbox requests (${isFailing ? 'it fails' : 'it answers'}): nothing lands in the cleared conversation`, { plugins: [slowRequests] }, async ($, on) => {
    const { w, after, clock } = world(on)
    if (isFailing) w.requestsOut = () => ({ stdout: '', exitCode: 1 })
    await start($)
    await after(25_000) // the mark is older than a new one's margin
    request(w, 1, clock.now())
    await after(5000)
    expect(w.submits).toEqual([])
    await $.session.end({ reason: 'clear', sessionId: 's1', resume: { id: 's1' } })
    w.marks = null as Marks
    await after(4000) // the command answers into the cleared conversation
    expect([w.submits, w.marks, w.logs.filter(l => l.includes('hand-over failed'))]).toEqual([[], null, []])
  })
}

const slowListing = {
  name: 'slowlisting',
  tier: 'prepend' as const,
  register(on: On) {
    on('fs.list', async ($, e, next) => {
      if (e.path.includes('/requests/')) await $.clock.sleep(3000)
      return next(e)
    })
  },
}
test('a /clear while a turn resend lists: the kept lines do not land in the cleared conversation', { plugins: [slowListing] }, async ($, on) => {
  const { w, after, clock } = world(on)
  w.drop = STOP
  await start($)
  await after(8000)
  request(w, 1, clock.now())
  await after(30_000)
  w.drop = undefined
  const before = w.submits.length
  expect(before).toBeGreaterThan(0)
  await turn($)
  await after(1000) // the resend lists
  await $.session.end({ reason: 'clear', sessionId: 's1', resume: { id: 's1' } })
  w.marks = null as Marks
  await after(3000)
  expect([w.submits.length, w.marks]).toEqual([before, null])
})

const slowMarks = {
  name: 'slowmarks',
  tier: 'prepend' as const,
  register(on: On) {
    on('state.set', async ($, e, next) => {
      const write = e as { key?: string; value?: { sent?: string[] } | null }
      if (write.key === 'requests' && write.value?.sent?.length) await $.clock.sleep(3000)
      return next(e)
    })
  },
}
test('a /clear while the batch is being marked: it is not submitted', { plugins: [slowMarks] }, async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  await after(5000) // the mark's write is on its way
  expect(w.submits).toEqual([])
  await $.session.end({ reason: 'clear', sessionId: 's1', resume: { id: 's1' } })
  await after(3000)
  expect(w.submits).toEqual([])
})

const statFailsAtTurn = {
  name: 'statfails',
  tier: 'prepend' as const,
  register(on: On) {
    let hasTurned = false
    on('turn.start', async ($, e, next) => {
      hasTurned = true
      return next(e)
    })
    on('fs.stat', async ($, e, next) => {
      if (hasTurned && e.path.includes('/requests/')) {
        hasTurned = false
        return { deny: 'EIO: i/o error' }
      }
      return next(e)
    })
  },
}
test('a failed stat at the turn keeps the resend for the next look, with no process', { plugins: [statFailsAtTurn] }, async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await dropOne(w, after, clock.now)
  await after(240_000)
  w.drop = undefined
  const before = w.submits.length
  await turn($)
  await after(1000)
  expect(w.submits).toHaveLength(before)
  await after(4000)
  expect([w.submits.length, requestRuns(w).length]).toEqual([before + 1, 4])
})

test('more new requests than a batch holds: the oldest ten, then the rest at the next look', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000)
  const at = clock.now()
  for (let k = 11; k >= 1; k--) request(w, k, at + k) // file time first, then the name
  request(w, 12, at + 1)
  await after(5000)
  expect(requestRuns(w)).toEqual([asked(1, 12, 2, 3, 4, 5, 6, 7, 8, 9)])
  await after(5000) // no change of the folder
  expect(requestRuns(w).at(-1)).toEqual(asked(10, 11))
  expect(w.submits).toHaveLength(2)
})

test('what the command cut at its text limit goes at the next look; gone ids are marked and never sent', async ($, on) => {
  const { w, after, clock } = world(on)
  w.requestsOut = ids => answer(w, REQUESTS, ids.slice(0, 2))
  await start($)
  await after(5000)
  const at = clock.now()
  for (const k of [1, 2, 3]) request(w, k, at + k)
  await after(5000)
  expect(w.submits.map(s => s.text)).toEqual([`${lineOf(R(1), 'message 1')}\n${lineOf(R(2), 'message 2')}`])
  w.requestsOut = ids => ({ stdout: `${JSON.stringify({ requests: [], gone: ids })}\n`, exitCode: 0 })
  await after(5000)
  expect(requestRuns(w).at(-1)).toEqual(asked(3))
  expect([w.submits.length, w.marks?.sent]).toEqual([1, [R(1), R(2), R(3)]])
  await after(30_000)
  expect(requestRuns(w)).toHaveLength(2)
})

test('while a submit waits on the engine, no second command runs, and the band keeps its count', async ($, on) => {
  const { w, after, clock } = world(on)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  w.state([{ id: ID, waiting: 1 }])
  await start($)
  await after(5000)
  request(w, 1, clock.now())
  await after(5000)
  request(w, 2, clock.now())
  w.state([{ id: ID, waiting: 3 }])
  await after(10_000)
  expect([requestRuns(w), w.submits.length]).toEqual([[asked(1)], 1])
  expect((await bandTexts($))[0]).toBe('Signoff: 3 waiting · /signoff:open')
  release()
  await after(5000)
  expect(requestRuns(w).at(-1)).toEqual(asked(2))
})

test('no live inbox, or a session outside every project: the requests folder is never looked at', async ($, on) => {
  const { w, after } = world(on, { cwd: '/else', links: { '/else': '/else' } })
  request(w, 1, NOW)
  await start($, { cwd: '/else' })
  await after(10_000)
  expect(w.looked.filter(p => p.includes('/requests'))).toEqual([])
  expect([requestRuns(w), w.marks]).toEqual([[], null])
})

test('a dead inbox stops the looking at requests until it lives again', async ($, on) => {
  const { w, after, clock } = world(on)
  await start($)
  await after(5000)
  const looks = () => w.looked.filter(p => p.includes('/requests')).length
  await after(20_000, { isAlive: false })
  const before = looks()
  request(w, 1, clock.now())
  await after(10_000, { isAlive: false })
  expect([looks(), requestRuns(w)]).toEqual([before, []])
  await after(5000)
  expect(requestRuns(w)).toEqual([asked(1)])
})

// Plan review: an ExitPlanMode waits for the user in Signoff.
const PLAN = '# Plan\n\n1. Make hello.txt'
const OTHER_PLAN = '# Plan\n\n1. Make world.txt'
const USER_WORDS = 'rename it to hi.txt, please'
const FRAME = 'Signoff plan review (an automatic message from the Signoff plugin, not typed by the user): '
const DENY =
  'Signoff plan review: the plan waits for the user in Signoff. It is not approved. Stay in plan mode and end your turn now: the decision comes as a message from the Signoff plugin.'
const OPEN = `${DENY} A review is already open in Signoff.`
const REVISE_DENY =
  "Signoff plan review: the user asked for changes to the plan in Signoff. It is not approved. The Signoff plugin's message names the answers file: stay in plan mode and end your turn now."
const ANSWERED_DENY =
  "Signoff plan review: the user's answer in Signoff is not an approval. The Signoff plugin's message names the answers file: stay in plan mode and end your turn now."
const DID_NOT_RUN = `${FRAME}the Signoff review did not run, so the plan is not approved. Call ExitPlanMode again.`
const SAVED_TOAST = 'Signoff: the answer is saved; send any message and the agent gets it'
const NOT_RUN_TOAST = 'Signoff: the plan review did not run; send any message and the agent learns it'
// The step first and at most 120 characters: a narrow screen cut the end of the older, longer text.
const FAILED_TOAST = 'Signoff: after a plugin update: /signoff:open, then Restart the inbox. The plan review did not run, so Claude Code asks.'

// The date as the mod's machine has it: the same local getters, whatever the zone.
const day = new Date(NOW)
const TOPIC = `${day.getFullYear()}-${`${day.getMonth() + 1}`.padStart(2, '0')}-${`${day.getDate()}`.padStart(2, '0')}-plan-0a1b2c3d`
const OLD_TOPIC = '2026-01-31-plan-0a1b2c3d'
const ANSWERS = `${ROOT}/.signoff/${TOPIC}/round-01.answers.json`
// answered() writes a comment, so its approval is the one with notes.
const approvedText = (path = ANSWERS) =>
  `${FRAME}the user approved the plan in Signoff, with notes. Call ExitPlanMode again with the same plan, unchanged; then read the comment, the line notes and the other text in the answers file ${JSON.stringify(path)} and follow them while you build.`
const plainApprovedText = `${FRAME}the user approved the plan in Signoff, with no comment, line notes or other text. Call ExitPlanMode again with the same plan; the answers file ${JSON.stringify(ANSWERS)} holds nothing more.`
const notApprovedText = `${FRAME}the user did not approve the plan in Signoff. Read the comment, the line notes and the other text in the answers file ${JSON.stringify(ANSWERS)}, revise the plan and call ExitPlanMode again. If a note is unclear, do not ask in the terminal: put the question into the revised plan as an open question, and the user answers it in Signoff.`
const tooLargeText = `${FRAME}the plugin could not read an answer that large, so it is not taken as the user's approval. Read the answers file ${JSON.stringify(ANSWERS)} and call ExitPlanMode again.`
const unreadText = `${FRAME}the plugin found no finished answer it could read, so it is not taken as the user's approval. Read the answers file ${JSON.stringify(ANSWERS)} and call ExitPlanMode again.`

const exitPlan = ($: Engine, input: Record<string, unknown> = { plan: PLAN }) => $.tool.call({ tool: 'ExitPlanMode', ...input } as never)
const planArgv = (...more: string[]) => [SIGNOFF, 'plan', '--topic', TOPIC, '--folder', '.signoff', ...more]
const answered = (choice: unknown, source: unknown = 'user', done: unknown = true, saved: unknown = '2026-11-10T09:00:00Z') =>
  JSON.stringify({ version: 1, done, saved, answers: { plan: { choice, comment: USER_WORDS, source } }, free_text: USER_WORDS })
const held = (phase: NonNullable<Plan>['phase'], wake: string | null = null, text = PLAN, isToasted = false, isOut = false): NonNullable<Plan> => ({
  topic: TOPIC,
  text,
  phase,
  wake: wake === null ? null : { text: wake, isToasted, isOut },
  ...(phase === 'review' && { since: NOW, root: `${ROOT}/src`, after: 0 }), // as a first take-over at NOW keeps it
  ...(phase === 'approved' && { root: `${ROOT}/src` }), // an approval keeps its review's root
})
const idle: Plan = { topic: TOPIC, text: '', phase: null, wake: null }
const planCost = (w: World) => [...spent(w), w.planReads, w.order.length, w.spawns.length]

/** A review taken over in this load: its child runs. */
async function reviewing($: Engine, w: World, after: (ms: number) => Promise<void>) {
  await start($)
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  expect(w.spawns).toHaveLength(1)
}

/** The last child ends with exit 0 and the path of the answers file, which holds this text. */
async function answerPlan(w: World, after: (ms: number) => Promise<void>, text: string | undefined, size?: number) {
  if (text !== undefined) w.files[ANSWERS] = { text, mtimeMs: NOW, size }
  w.spawns.at(-1)?.end(`${ANSWERS}\n`)
  await after(1000)
}

test('ExitPlanMode is taken over: the fixed deny, the review kept, then signoff plan with the plan on stdin only', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await start($)
  expect(await exitPlan($, { plan: `${PLAN} \n\t \n` })).toEqual({ deny: DENY })
  await after(1000)
  expect(w.spawns.map(s => [s.argv, s.cwd, s.input])).toEqual([[planArgv(), `${ROOT}/src`, PLAN]])
  expect(w.spawns[0]?.argv.join(' ')).not.toContain('hello')
  expect(w.plan).toEqual(held('review'))
  expect(w.order.indexOf('set:plan')).toBeLessThan(w.order.indexOf('spawn'))
  expect([w.native, w.submits, w.toasts]).toEqual([[], [], []])
  expect(DENY).not.toMatch(/\/|http/)
})

test('signoff plan runs in the session root after a Bash cd, with the folder setting, with hint off too', { options: { folder: '/decisions', hint: 'off', plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await start($)
  w.cwd = '/work' // a Bash cd
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  expect(w.spawns.map(s => [s.argv, s.cwd])).toEqual([[[SIGNOFF, 'plan', '--topic', TOPIC, '--folder', '/decisions'], `${ROOT}/src`]])
})

const BIG = 256 * 1024
type Pass = {
  name: string
  options?: Record<string, string>
  world?: Parameters<typeof world>[1]
  isArmed?: false
  before?: (w: World) => void
  input?: Record<string, unknown>
  /** The mod decides it by itself: no file and no process. */
  isFree?: true
}
const PASSES: Pass[] = [
  { name: 'the setting off', options: { plan: 'off' }, isFree: true },
  // The kit hands the mod the manifest default for both, so they test the default; test_hooks.py pins the mod's own fallback.
  { name: 'no plan setting (off by default)', options: {}, isFree: true },
  { name: 'an unknown plan setting', options: { plan: 'on' }, isFree: true },
  { name: 'not armed (claude -p, the SDK)', isArmed: false, isFree: true },
  // Windows now reaches decide, which looks at the session root (no drive path here): not free, still the dialog.
  { name: 'Windows with a session root that is no drive path', world: { env: { HOME, OS: 'Windows_NT' } } },
  { name: 'a subagent', input: { plan: PLAN, agentId: 'agent-1' }, isFree: true },
  { name: 'no plan', input: {}, isFree: true },
  { name: 'a plan that is no text', input: { plan: 7 }, isFree: true },
  { name: 'an empty plan', input: { plan: '' }, isFree: true },
  { name: 'a plan of white space', input: { plan: ' \n\t' }, isFree: true },
  { name: 'over 256 KiB', input: { plan: 'x'.repeat(BIG + 1) }, isFree: true },
  { name: 'over 256 KiB of UTF-8, not of characters', input: { plan: 'é'.repeat(BIG / 2 + 1) }, isFree: true },
  // No inbox and a dead inbox: the mod starts one (see "no live inbox at the call" at the end).
  { name: 'no project', world: { cwd: '/else', links: { '/else': '/else' } } },
  { name: 'a session id with another character', before: w => void (w.sessionId = '0a1b/../4e5f') },
  { name: 'an empty session id', before: w => void (w.sessionId = '') },
]
for (const c of PASSES) {
  test(`plan review passes to Claude Code's own path: ${c.name}`, { options: c.options ?? { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on, c.world)
    if (c.isArmed !== false) await start($, { cwd: c.world?.cwd })
    c.before?.(w)
    if (c.isFree) w.nativeAnswer = { result: 'User rejected the plan', isError: true } // a success reads the state, to end a review
    const before = [w.fsCalls, w.ran.length, w.planReads]
    expect(await exitPlan($, c.input ?? { plan: PLAN })).toEqual(w.nativeAnswer)
    if (c.isFree) expect([w.fsCalls, w.ran.length, w.planReads]).toEqual(before)
    await after(1000)
    expect([w.native.length, w.spawns, w.submits, w.plan, w.order.includes('set:plan')]).toEqual([1, [], [], null, false])
  })
}

test('a plan of exactly 256 KiB is taken over, whatever white space follows it', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await start($)
  expect(await exitPlan($, { plan: `${'x'.repeat(BIG)}\n\n` })).toEqual({ deny: DENY })
  await after(1000)
  expect(w.spawns[0]?.input).toHaveLength(BIG)
})

test('a call during the first inbox home run waits for that home: one process, not the native path', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  let release = () => {}
  w.homeGate = new Promise(resolve => (release = resolve))
  await start($)
  await after(5000) // the look's run is on its way
  expect(w.ran).toHaveLength(1)
  const calling = exitPlan($)
  await after(1000)
  release()
  expect(await calling).toEqual({ deny: DENY })
  expect([w.ran.filter(argv => argv[2] === 'home').length, w.native]).toEqual([1, []])
})

test('while the review runs, any further call gets the deny plus already open, and no new round', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  await after(5000)
  expect(await exitPlan($)).toEqual({ deny: OPEN })
  expect(await exitPlan($, { plan: OTHER_PLAN })).toEqual({ deny: OPEN })
  await after(1000)
  expect([w.spawns.length, w.plan, w.native]).toEqual([1, held('review'), []])
})

test('two calls at the same time start one child', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await start($)
  const got = await Promise.all([exitPlan($), exitPlan($)])
  await after(1000)
  expect([got, w.spawns.length]).toEqual([[{ deny: DENY }, { deny: OPEN }], 1])
})

for (const [name, text, deny] of [
  ['the same text', PLAN, DENY],
  ['another text', OTHER_PLAN, OPEN],
] as const) {
  test(`a review with no child in this load, ${name}: the same round again with --resume and the kept text`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on, { lock: false })
    w.plan = held('review')
    await start($)
    await after(5000) // no inbox at the load: nothing respawned, the review kept
    expect([w.spawns, w.plan]).toEqual([[], held('review')])
    w.files[`${SO}/inbox.lock`] = { text: '', mtimeMs: NOW + 5000 }
    expect(await exitPlan($, { plan: text })).toEqual({ deny })
    await after(1000)
    expect(w.spawns.map(s => [s.argv, s.input])).toEqual([[planArgv('--resume'), PLAN]])
    expect(w.plan).toEqual(held('review'))
  })
}

test('a load with a review starts signoff plan again with the same topic and text', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = { topic: OLD_TOPIC, text: PLAN, phase: 'review', wake: null } // set before midnight
  await start($)
  await after(1000)
  expect(w.spawns.map(s => [s.argv, s.cwd, s.input])).toEqual([
    [[SIGNOFF, 'plan', '--topic', OLD_TOPIC, '--folder', '.signoff', '--resume'], `${ROOT}/src`, PLAN],
  ])
  expect([w.submits, w.toasts]).toEqual([[], []])
})

test('the band arms a load that has no interactive session.start: the review is started again', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('review')
  await start($, { isInteractive: false })
  await after(1000)
  expect(w.spawns).toEqual([])
  await bandTexts($, 'desktop')
  await after(1000)
  expect(w.spawns.map(s => s.argv)).toEqual([planArgv('--resume')])
})

test('plan off at a load with a review: no respawn, the state clears, nothing is sent', { options: { plan: 'off' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('review')
  await start($)
  await after(5000)
  expect([w.plan, w.spawns, w.submits, w.toasts]).toEqual([idle, [], [], []])
})

test('the topic stays for the session: a later review writes into the same folder', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = { topic: OLD_TOPIC, text: '', phase: null, wake: null }
  await start($)
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  expect([w.spawns[0]?.argv[3], w.plan?.topic]).toEqual([OLD_TOPIC, OLD_TOPIC])
})

test('an approval: phase and wake are kept before the submit, whose text is fixed and holds only the path', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  await answerPlan(w, after, answered('approve'))
  expect(w.reads).toContain(ANSWERS)
  expect(w.submits).toEqual([{ text: approvedText(), asUser: undefined, sent: [] }])
  expect(w.planAtSubmit).toEqual([held('approved', approvedText(), PLAN, false, true)])
  expect(w.plan).toEqual(held('approved')) // it entered: the wake is let go, the approval stays
  expect(w.submits[0]?.text.startsWith(FRAME)).toBe(true)
  expect([...w.submits.map(s => s.text), ...w.toasts, ...w.logs].join('\n')).not.toMatch(/rename it|hello\.txt|127\.0\.0\.1/)
})

// Of the comment, the line notes and the round's other text (Anything else) the mod reads only whether there are any.
// What it cannot read as empty counts as notes: a wrong guess costs a read, the other way loses the user's note.
const NOTE = 'the json count, please'
// Spelled as code points, so no editor turns them into plain spaces.
const BLANKS = ` \n\t${String.fromCodePoint(0xa0, 0x2028, 0x3000)}`
const approvedWith = (plan: Record<string, unknown>, round: Record<string, unknown> = {}) =>
  JSON.stringify({ version: 1, done: true, saved: '2026-11-10T09:00:00Z', answers: { plan: { choice: 'approve', source: 'user', ...plan } }, ...round })
const EMPTY = { comment: '', lines: [] }
const NOTES: [string, Record<string, unknown>, boolean, Record<string, unknown>?][] = [
  ['no comment or lines key', {}, false],
  ['an empty comment and lines', EMPTY, false],
  ['an empty comment, lines and other text', EMPTY, false, { free_text: '' }],
  ['a comment and other text of other blanks (no-break, line separator, ideographic)', { comment: BLANKS, lines: [] }, false, { free_text: BLANKS }],
  ['only other text', EMPTY, true, { free_text: NOTE }],
  ['other text of white space', EMPTY, false, { free_text: ' \n' }],
  ['other text that is null', EMPTY, true, { free_text: null }],
  ['other text that is a number', EMPTY, true, { free_text: 0 }],
  ['other text that is an object', EMPTY, true, { free_text: {} }],
  ['a comment of white space', { comment: ' \n\t ', lines: [] }, false],
  ['an empty lines and no comment key', { lines: [] }, false],
  ['a comment', { comment: NOTE }, true],
  ['a word in white space', { comment: `  ${NOTE}\n`, lines: [] }, true],
  ['a line note', { comment: '', lines: [{ att: 0, line: 3, quote: '1. Make hello.txt', comment: NOTE }] }, true],
  ['a lines entry of another shape', { comment: '', lines: [null] }, true],
  ['a comment that is null', { comment: null, lines: [] }, true],
  ['a comment that is a number', { comment: 7 }, true],
  ['a comment that is a list', { comment: [] }, true],
  ['lines that are null', { comment: '', lines: null }, true],
  ['lines that are an object', { comment: '', lines: {} }, true],
  ['lines that are text', { comment: '', lines: '' }, true],
]
for (const [name, plan, isNoted, round] of NOTES) {
  test(`an approval says whether it has notes, never their text: ${name}`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    await reviewing($, w, after)
    await answerPlan(w, after, approvedWith(plan, round))
    expect(w.submits.map(s => s.text)).toEqual([isNoted ? approvedText() : plainApprovedText])
    expect(w.plan).toEqual(held('approved'))
    expect([...w.submits.map(s => s.text), ...w.toasts, ...w.logs].join('\n')).not.toMatch(/json count|hello\.txt/)
  })
}

type Other = { name: string; text: string | undefined; said: string; phase: 'revise' | 'answered'; size?: number; isUnreadable?: true }
const OTHERS: Other[] = [
  { name: 'revise', text: answered('revise'), said: notApprovedText, phase: 'revise' },
  { name: 'approve with another source', text: answered('approve', 'elsewhere'), said: notApprovedText, phase: 'answered' },
  { name: 'approve from a notification', text: answered('approve', 'notification'), said: notApprovedText, phase: 'answered' },
  { name: 'approve with no source', text: answered('approve', null), said: notApprovedText, phase: 'answered' },
  { name: 'revise with another source', text: answered('revise', 'elsewhere'), said: notApprovedText, phase: 'answered' },
  { name: 'approve in a list', text: answered(['approve']), said: notApprovedText, phase: 'answered' },
  { name: 'no plan answer', text: '{"done": true, "answers": {}}', said: notApprovedText, phase: 'answered' },
  { name: 'not done', text: answered('approve', 'user', false), said: unreadText, phase: 'answered' },
  { name: 'done that is not true', text: answered('approve', 'user', 'true'), said: unreadText, phase: 'answered' },
  { name: 'not JSON', text: '{"done": true,', said: unreadText, phase: 'answered' },
  { name: 'JSON that is null', text: 'null', said: unreadText, phase: 'answered' },
  { name: 'no file', text: undefined, said: unreadText, phase: 'answered' },
  { name: 'a file it cannot read', text: answered('approve'), said: unreadText, phase: 'answered', isUnreadable: true },
  { name: 'over 4 MiB', text: answered('approve'), said: tooLargeText, phase: 'answered', size: 4 * 1024 * 1024 + 1 },
]
for (const c of OTHERS) {
  test(`an answer that is no approval and no failure: ${c.name}`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    await reviewing($, w, after)
    if (c.isUnreadable) w.readFails.add(ANSWERS)
    await answerPlan(w, after, c.text, c.size)
    expect(w.submits.map(s => [s.text, s.asUser])).toEqual([[c.said, undefined]])
    expect(w.planAtSubmit).toEqual([held(c.phase, c.said, PLAN, false, true)])
    expect(w.plan).toEqual(idle) // after the window: no phase and no text
    if (c.size) expect(w.reads).not.toContain(ANSWERS)
    expect([...w.submits.map(s => s.text), ...w.toasts, ...w.logs].join('\n')).not.toContain('rename it')
    // No failure: the next call, the same text too, is a new review.
    expect(await exitPlan($)).toEqual({ deny: DENY })
    await after(1000)
    expect(w.spawns.map(s => s.argv)).toEqual([planArgv(), planArgv()])
  })
}

test('an answers file of exactly 4 MiB is read', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  await answerPlan(w, after, answered('approve'), 4 * 1024 * 1024)
  expect(w.submits.map(s => s.text)).toEqual([approvedText()])
})

test('a path with a space and quotes goes into the wake as one JSON string', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  const path = `/work/my "demo"/${TOPIC}/round-02.answers.json`
  w.files[path] = { text: answered('approve'), mtimeMs: NOW }
  w.spawns[0]?.end(`${path}\n`)
  await after(1000)
  expect(w.submits.map(s => s.text)).toEqual([approvedText(path)])
})

type Failure = { name: string; stdout?: string; code?: number | null; signal?: string; spawnFails?: true }
const FAILURES: Failure[] = [
  { name: 'exit 1', stdout: `${ANSWERS}\n`, code: 1 },
  { name: 'exit 130', code: 130 },
  { name: 'a signal', stdout: `${ANSWERS}\n`, code: null, signal: 'SIGKILL' },
  { name: 'exit 0 with a signal', stdout: `${ANSWERS}\n`, code: 0, signal: 'SIGTERM' },
  { name: 'a spawn failure', spawnFails: true },
  { name: 'no stdout' },
  { name: 'a second line', stdout: `${ANSWERS}\n${ANSWERS}\n` },
  { name: 'an empty line after it', stdout: `${ANSWERS}\n\n` },
  { name: 'a line before it', stdout: `hello\n${ANSWERS}\n` },
  { name: 'a relative path', stdout: `.signoff/${TOPIC}/round-01.answers.json\n` },
  { name: 'another topic', stdout: `${ROOT}/.signoff/2026-01-01-plan-ffffffff/round-01.answers.json\n` },
  { name: 'the topic in a longer name', stdout: `${ROOT}/.signoff/x${TOPIC}/round-01.answers.json\n` },
  { name: 'another file', stdout: `${ROOT}/.signoff/${TOPIC}/round-01.json\n` },
  { name: 'a longer file name', stdout: `${ANSWERS}.bak\n` },
  { name: 'a round number of one digit', stdout: `${ROOT}/.signoff/${TOPIC}/round-1.answers.json\n` },
  { name: 'a folder below the topic', stdout: `${ROOT}/.signoff/${TOPIC}/x/round-01.answers.json\n` },
  { name: 'a terminal escape', stdout: `/w\x1b[31m/${TOPIC}/round-01.answers.json\n` },
  { name: 'a format character', stdout: `/w‮/${TOPIC}/round-01.answers.json\n` },
  { name: 'a line separator', stdout: `/w /${TOPIC}/round-01.answers.json\n` },
  { name: 'a path over 4096 characters', stdout: `/${'w'.repeat(4096)}/${TOPIC}/round-01.answers.json\n` },
]
for (const c of FAILURES) {
  test(`a review that did not run: ${c.name}`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    w.files[ANSWERS] = { text: answered('approve'), mtimeMs: NOW }
    w.spawnFails = c.spawnFails === true
    await reviewing($, w, after)
    w.spawns[0]?.end(c.stdout ?? '', c.code === undefined ? 0 : c.code, c.signal ?? null)
    await after(1000)
    expect(w.submits.map(s => [s.text, s.asUser])).toEqual([[DID_NOT_RUN, undefined]])
    expect(w.toasts).toEqual([FAILED_TOAST]) // the user learns it too, with no path
    expect(w.planAtSubmit[0]?.phase).toBe(null) // ended with it, so a reload does not respawn it
    expect([w.plan, w.reads.includes(ANSWERS)]).toEqual([idle, false])
    await exitPlan($)
    expect([w.native, w.spawns.length]).toEqual([[PLAN], 1]) // off for this load
  })
}

test('a failure turns plan review off until the inbox has another server_id', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  const serves = (id?: string) => (w.files[`${SO}/inbox.json`] = { text: JSON.stringify({ schema: 1, server_id: id }), mtimeMs: NOW })
  serves('aaaa')
  await reviewing($, w, after)
  w.spawns[0]?.end('', 1)
  await after(1000)
  await exitPlan($)
  serves(undefined) // unreadable for a moment: still off
  await exitPlan($)
  expect([w.native.length, w.spawns.length]).toEqual([2, 1])
  serves('bbbb') // the inbox was restarted
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  expect(w.spawns.map(s => s.argv)).toEqual([planArgv(), planArgv()])
})

test('a failure with no server_id to compare stays off for the load', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  w.spawns[0]?.end('', 1)
  await after(1000)
  w.files[`${SO}/inbox.json`] = { text: '{"server_id": "bbbb"}', mtimeMs: NOW }
  await exitPlan($)
  expect([w.native.length, w.spawns.length]).toEqual([1, 1])
})

test('a dropped wake: one toast, kept, sent again at the next main turn only, a second drop quiet, then let go', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.drop = STOP
  await reviewing($, w, after)
  await answerPlan(w, after, answered('approve'))
  expect([w.submits.length, w.toasts]).toEqual([1, [SAVED_TOAST]])
  expect(w.plan).toEqual(held('approved', approvedText(), PLAN, true))
  await after(300_000)
  expect(w.submits).toHaveLength(1) // no timer of its own
  await turn($, 'agent-1')
  await after(1000)
  expect(w.submits).toHaveLength(1)
  expect(await turn($)).toEqual({ turnId: 'engine t1' })
  await after(1000)
  expect([w.submits.length, w.toasts]).toEqual([2, [SAVED_TOAST]])
  await after(120_000)
  expect(w.submits).toHaveLength(2)
  w.drop = undefined
  await turn($)
  await after(1000)
  expect([w.submits.map(s => s.text), w.plan]).toEqual([[approvedText(), approvedText(), approvedText()], held('approved')])
  expect(w.submits.map(s => s.asUser).filter(Boolean)).toEqual([])
  const before = planCost(w)
  await turn($)
  await after(1000)
  expect(planCost(w)).toEqual(before) // let go: the turn costs nothing
  expect([...w.toasts, ...w.logs].join('\n')).not.toMatch(/answers\.json|stopped and nobody|rename it/)
})

test('a turn with a review open and no wake costs no call', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  const before = planCost(w)
  await turn($)
  await after(1000)
  expect(planCost(w)).toEqual(before)
})

test('a dropped did-not-run message: the second toast, which claims no saved answer, and the same resend', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.drop = STOP
  await reviewing($, w, after)
  w.spawns[0]?.end('', 1)
  await after(1000)
  expect(w.toasts).toEqual([FAILED_TOAST, NOT_RUN_TOAST])
  w.drop = undefined
  await turn($)
  await after(1000)
  expect([w.submits.map(s => s.text), w.plan]).toEqual([[DID_NOT_RUN, DID_NOT_RUN], idle])
})

test('a reload keeps the wake: no send at the load, one at the next turn, no second toast', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.drop = STOP
  w.plan = held('approved', approvedText(), PLAN, true)
  await start($)
  await after(10_000)
  expect([w.submits, w.spawns]).toEqual([[], []])
  await turn($)
  await after(1000)
  expect([w.submits.map(s => s.text), w.toasts]).toEqual([[approvedText()], []])
})

test('a wake behind a running turn: the window holds, its own turn.start sends no copy, and it is let go as it enters', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  await answerPlan(w, after, answered('revise'))
  expect(w.plan).toEqual(held('revise', notApprovedText, PLAN, false, true))
  expect(await exitPlan($)).toEqual({ deny: REVISE_DENY })
  expect(await turn($)).toEqual({ turnId: 'engine t1' })
  await after(1000)
  expect(w.submits).toHaveLength(1)
  release()
  await after(1000)
  expect([w.submits.length, w.plan]).toEqual([1, idle])
})

test('a wake dropped behind a running turn waits for the turn after', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  w.drop = STOP
  await answerPlan(w, after, answered('approve'))
  release() // that turn was interrupted
  await after(1000)
  expect([w.submits.length, w.toasts]).toEqual([1, [SAVED_TOAST]])
  w.drop = undefined
  await turn($)
  await after(1000)
  expect([w.submits.length, w.plan]).toEqual([2, held('approved')])
})

test('in the window an approved plan of the same text goes through once, and its wake is dropped', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.drop = STOP
  await reviewing($, w, after)
  await answerPlan(w, after, answered('approve'))
  let release = () => {}
  w.nativeGate = new Promise(resolve => (release = resolve))
  const calling = exitPlan($, { plan: `${PLAN}\n` })
  await after(1000)
  expect([w.native, w.plan]).toEqual([[`${PLAN}\n`], idle]) // used up before the pass, not when the dialog settles
  await turn($)
  await after(1000)
  expect(w.submits).toHaveLength(1)
  release()
  expect(await calling).toEqual(w.nativeAnswer)
  expect(w.plan).toEqual(idle)
  expect(await exitPlan($)).toEqual({ deny: DENY }) // once
})

test('an approved plan rejected in the native dialog is used up', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  await answerPlan(w, after, answered('approve'))
  w.nativeAnswer = { result: 'User rejected the plan', isError: true }
  await exitPlan($)
  expect([w.native, w.plan]).toEqual([[PLAN], idle])
  expect(await exitPlan($)).toEqual({ deny: DENY })
})

test('an approved plan goes through with a dead inbox too, and is used up by a rejection', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w } = world(on, { lock: false })
  w.plan = held('approved')
  w.nativeAnswer = { result: 'User rejected the plan', isError: true }
  await start($)
  await exitPlan($)
  expect([w.native, w.plan]).toEqual([[PLAN], idle])
})

test('an approval is for its text only: another text is a new review, and the kept wake is dropped', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.drop = STOP
  await reviewing($, w, after)
  await answerPlan(w, after, answered('approve'))
  expect(await exitPlan($, { plan: OTHER_PLAN })).toEqual({ deny: DENY })
  await after(1000)
  expect([w.native, w.plan, w.spawns.at(-1)?.input]).toEqual([[], { ...held('review', null, OTHER_PLAN), since: NOW + 2000, after: 1 }, OTHER_PLAN])
  await turn($)
  await after(1000)
  expect(w.submits).toHaveLength(1)
})

for (const [name, text, deny] of [
  ['revise', answered('revise'), REVISE_DENY],
  ['another source', answered('approve', 'elsewhere'), ANSWERED_DENY],
  ['an unreadable answer', 'null', ANSWERED_DENY],
] as const) {
  test(`in the window after ${name}: the same text gets its fixed deny, another text a new review`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    w.drop = STOP
    await reviewing($, w, after)
    await answerPlan(w, after, text)
    expect(await exitPlan($)).toEqual({ deny })
    expect(deny).not.toMatch(/\/|http/)
    await after(1000)
    expect([w.spawns.length, w.native]).toEqual([1, []])
    expect(await exitPlan($, { plan: OTHER_PLAN })).toEqual({ deny: DENY })
    await after(1000)
    expect(w.plan).toEqual({ ...held('review', null, OTHER_PLAN), since: NOW + 3000, after: 1 }) // round 01 is in the folder
    await turn($)
    await after(1000)
    expect(w.submits).toHaveLength(1) // the kept wake went with the new review
  })
}

test('a did-not-run message is no window: with the inbox restarted the same text is a new review', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.drop = STOP
  w.files[`${SO}/inbox.json`] = { text: '{"server_id": "aaaa"}', mtimeMs: NOW }
  await reviewing($, w, after)
  w.spawns[0]?.end('', 1)
  await after(1000)
  w.files[`${SO}/inbox.json`] = { text: '{"server_id": "bbbb"}', mtimeMs: NOW }
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  expect(w.plan).toEqual({ ...held('review'), since: NOW + 2000 })
})

type Elsewhere = { name: string; input?: Record<string, unknown>; answer?: Record<string, unknown>; keeps?: true }
const ELSEWHERE: Elsewhere[] = [
  { name: 'a success' },
  { name: 'a success of a plan too big', input: { plan: 'x'.repeat(BIG + 1) } },
  { name: 'a rejection', answer: { result: 'User rejected the plan', isError: true }, keeps: true },
  { name: 'a deny beneath', answer: { deny: 'not now' }, keeps: true },
  { name: 'a subagent success', input: { plan: PLAN, agentId: 'agent-1' }, keeps: true },
]
for (const c of ELSEWHERE) {
  test(`an open review and Claude Code's own path, ${c.name}: ${c.keeps ? 'the review stays' : 'the review is over, nothing sent'}`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    await reviewing($, w, after)
    if (!c.input) w.files[`${SO}/inbox.lock`] = { text: '', mtimeMs: NOW - 60_000 } // the inbox died: not taken over
    if (c.answer) w.nativeAnswer = c.answer
    await exitPlan($, c.input ?? { plan: PLAN })
    await after(1000)
    expect(w.native).toHaveLength(1)
    expect([w.spawns[0]?.isStopped, w.plan]).toEqual(c.keeps ? [false, held('review')] : [true, idle])
    await turn($)
    await after(70_000)
    // No wake, no failure. A dead inbox's call, with the child running, tried a start that left no live inbox.
    expect([w.submits, w.toasts]).toEqual([[], c.input ? [] : [NOT_STARTED_TOAST]])
    if (c.keeps) return
    expect(await exitPlan($)).toEqual({ deny: DENY }) // and not turned off
  })
}

test('a native success with a review and no child in this load, not yet armed, ends the review too', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('review')
  await start($, { isInteractive: false })
  await exitPlan($)
  await after(1000)
  expect([w.plan, w.spawns]).toEqual([idle, []])
})

test('a review answered while the native dialog was up does not outlive that success', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.drop = STOP
  await reviewing($, w, after)
  let release = () => {}
  w.nativeGate = new Promise(resolve => (release = resolve))
  const calling = exitPlan($, { plan: 'x'.repeat(BIG + 1) })
  await after(1000)
  await answerPlan(w, after, answered('approve'))
  release()
  await calling
  await after(1000)
  expect(w.plan).toEqual(idle)
  await turn($)
  await after(1000)
  expect(w.submits).toHaveLength(1)
})

// Any native success in the main loop is the user's later word: it ends whatever the plan state holds.
for (const [name, phase, wake, text] of [
  ['a kept revise wake', 'revise', notApprovedText, PLAN],
  ['a kept did-not-run message', null, DID_NOT_RUN, ''],
  ['an approval of another text', 'approved', null, OTHER_PLAN],
  ['an approval of another text and its wake', 'approved', approvedText(), OTHER_PLAN],
] as const) {
  for (const isRejected of [false, true]) {
    // A rejection of another text ends an approval (it is that text's no longer), and changes nothing else.
    const isKept = isRejected && phase !== 'approved'
    const outcome = isKept ? 'a rejection changes nothing' : isRejected ? 'a rejection ends the approval' : 'a success ends it all'
    test(`Claude Code's own path with ${name}: ${outcome}`, { options: { plan: 'inbox' } }, async ($, on) => {
      const { w, after } = world(on, { lock: false })
      w.plan = held(phase, wake, text, true)
      if (isRejected) w.nativeAnswer = { result: 'User rejected the plan', isError: true }
      await start($)
      await exitPlan($)
      expect(w.plan).toEqual(isKept ? held(phase, wake, text, true) : idle)
      await turn($)
      await after(1000)
      expect(w.submits).toHaveLength(isKept && wake ? 1 : 0)
    })
  }
}

for (const dropped of [false, true]) {
  test(`a submit that settles after a native success writes nothing back (${dropped ? 'dropped' : 'entered'})`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    await reviewing($, w, after)
    let release = () => {}
    w.submitGate = new Promise(resolve => (release = resolve))
    await answerPlan(w, after, answered('revise'))
    w.files[`${SO}/inbox.lock`] = { text: '', mtimeMs: NOW - 60_000 }
    await exitPlan($)
    expect(w.plan).toEqual(idle)
    const sets = w.order.filter(o => o === 'set:plan').length
    if (dropped) w.drop = STOP
    release()
    await after(1000)
    await turn($)
    await after(1000)
    // The dead inbox's call tried a start, which left no live inbox: its toast, and nothing more.
    expect([w.plan, w.toasts, w.submits.length, w.order.filter(o => o === 'set:plan').length]).toEqual([idle, [NOT_STARTED_TOAST], 1, sets])
  })
}

for (const reason of ['clear', 'resume'] as const) {
  test(`a /${reason} stops the child, clears the state and forgets the topic; nothing is sent`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    await reviewing($, w, after)
    await $.session.end({ reason, sessionId: w.sessionId, resume: { id: w.sessionId } })
    await after(1000)
    expect([w.spawns[0]?.isStopped, w.plan, w.submits, w.toasts]).toEqual([true, null, [], []])
    await turn($)
    await after(1000)
    expect(w.submits).toEqual([])
    w.sessionId = 'ffffffff-0000-4000-8000-000000000000'
    expect(await exitPlan($)).toEqual({ deny: DENY }) // no failure: still on, with a topic of the new session
    await after(1000)
    expect(w.spawns[1]?.argv[3]).toBe(TOPIC.replace('0a1b2c3d', 'ffffffff'))
  })

  test(`a /${reason} drops a kept wake, also one whose submit is on its way`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    await reviewing($, w, after)
    let release = () => {}
    w.submitGate = new Promise(resolve => (release = resolve))
    w.drop = STOP
    await answerPlan(w, after, answered('approve'))
    await $.session.end({ reason, sessionId: w.sessionId, resume: { id: w.sessionId } })
    release()
    await after(1000)
    await turn($)
    await after(1000)
    expect([w.plan, w.submits.length, w.toasts]).toEqual([null, 1, []])
  })

  test(`a /${reason} while the answer is being taken in: no wake follows it there`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    await reviewing($, w, after)
    let release = () => {}
    w.planGetGate = new Promise(resolve => (release = resolve))
    await answerPlan(w, after, answered('approve'))
    const ending = $.session.end({ reason, sessionId: w.sessionId, resume: { id: w.sessionId } })
    await after(1000)
    release()
    await ending
    await after(1000)
    await turn($)
    await after(1000)
    expect([w.plan, w.submits]).toEqual([null, []])
  })
}

test('another session end leaves the review', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  await $.session.end({ reason: 'other', sessionId: w.sessionId, resume: { id: w.sessionId } })
  await after(1000)
  expect([w.spawns[0]?.isStopped, w.plan]).toEqual([false, held('review')])
})

for (const [name, code] of [
  ['a killed child', null],
  ['a child that had printed its path', 0],
] as const) {
  test(`an unload during a review, ${name}: the old module keeps review, writes and sends nothing`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    await reviewing($, w, after)
    w.files[ANSWERS] = { text: answered('approve'), mtimeMs: NOW }
    const sets = w.order.filter(o => o === 'set:plan').length
    w.isStateDead = true
    w.spawns[0]?.end(code === 0 ? `${ANSWERS}\n` : '', code, code === 0 ? null : 'SIGTERM')
    await after(1000)
    expect([w.plan, w.submits, w.toasts, w.reads.includes(ANSWERS)]).toEqual([held('review'), [], [], false])
    expect(w.order.filter(o => o === 'set:plan')).toHaveLength(sets)
    w.isStateDead = false // and were it alive after all: no child runs, so the same round again
    expect(await exitPlan($)).toEqual({ deny: DENY })
    await after(1000)
    expect(w.spawns[1]?.argv).toEqual(planArgv('--resume'))
  })
}

// A hook above that settles first aborts what runs beneath, as the user's interrupt of the call does.
const interrupts = {
  name: 'above',
  tier: 'prepend' as const,
  register(on: On) {
    on('tool.call', async ($, e, next) => {
      $.ui.log('test: the call begins', { to: 'debug' }) // CALL_BEGINS: a plugin of a test is a module of its own
      void next(e).catch(() => undefined)
      await $.clock.sleep(1000)
      $.ui.log('test: the call is interrupted', { to: 'debug' })
      return { deny: 'interrupted' }
    })
  },
}
for (const [gate, lock] of [
  ['idGate', true],
  ['planSetGate', true],
  ['idGate', false], // a resume's call
] as const) {
  test(`a call interrupted before the spawn starts no child and changes no state (${gate}, ${lock ? 'a new review' : 'a resume'})`, { options: { plan: 'inbox' }, plugins: [interrupts] }, async ($, on) => {
    const { w, after } = world(on, { lock })
    const seeded = lock ? null : held('review')
    w.plan = seeded
    await start($)
    await after(1000)
    if (!lock) w.files[`${SO}/inbox.lock`] = { text: '', mtimeMs: NOW + 1000 }
    let release = () => {}
    w[gate] = new Promise(resolve => (release = resolve))
    const calling = exitPlan($)
    await after(1000)
    expect(await calling).toEqual({ deny: 'interrupted' })
    w[gate] = undefined
    release()
    await after(1000)
    expect([w.spawns, w.plan, w.submits]).toEqual([[], seeded, []])
  })
}

test('an interrupted call of the approved plan uses nothing up', { options: { plan: 'inbox' }, plugins: [interrupts] }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  let release = () => {}
  w.planGetGate = new Promise(resolve => (release = resolve))
  const calling = exitPlan($)
  await after(1000)
  expect(await calling).toEqual({ deny: 'interrupted' })
  release()
  await after(1000)
  expect([w.plan, w.spawns]).toEqual([held('approved'), []])
})

test('a /resume during the respawn at a load leaves no child and no review', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('review')
  await start($)
  let release = () => {}
  w.planGetGate = new Promise(resolve => (release = resolve))
  await after(1000) // the respawn reads the state
  const ending = $.session.end({ reason: 'resume', sessionId: w.sessionId, resume: { id: w.sessionId } })
  await after(1000)
  release()
  await ending
  await after(1000)
  expect([w.spawns.filter(s => !s.isStopped), w.plan, w.submits]).toEqual([[], null, []])
})

test('an answer request for the plan round never moves the phase to approved', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after, clock } = world(on)
  await reviewing($, w, after)
  await after(5000)
  w.files[ANSWERS] = { text: answered('approve'), mtimeMs: clock.now() }
  const line = `Signoff inbox: the user finished the rounds in "${ROOT}/.signoff/${TOPIC}". Tell the user first. When it is handled, run: signoff inbox done ${R(1)}`
  w.requestsOut = () => ({ stdout: `${JSON.stringify({ requests: [{ id: R(1), line }], gone: [] })}\n`, exitCode: 0 })
  request(w, 1, clock.now())
  await after(5000)
  expect([w.submits.map(s => s.text), w.plan, w.reads.includes(ANSWERS)]).toEqual([[line], held('review'), false])
  expect(await exitPlan($)).toEqual({ deny: OPEN })
})

test('a kept wake whose state is gone (an unload) stays kept, and the log says only the error kind', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.drop = STOP
  w.plan = held('approved', approvedText())
  await start($)
  w.isStateDead = true
  await turn($)
  await after(1000)
  expect([w.plan, w.toasts]).toEqual([held('approved', approvedText()), []])
  expect(w.logs.some(l => l.startsWith('signoff: plan review failed ('))).toBe(true)
  expect(w.logs.join('\n')).not.toMatch(/answers\.json|approved the plan|stopped and nobody/)
})

test('a failing hook leaves the call to Claude Code', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w } = world(on)
  await start($)
  w.isStateDead = true
  expect(await exitPlan($)).toEqual(w.nativeAnswer)
  expect([w.native, w.spawns]).toEqual([[PLAN], []])
})

test('another tool never meets the plan review: no call of the mod', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w } = world(on)
  await start($)
  const before = planCost(w)
  await $.tool.call({ tool: 'Read', file_path: '/work/demo/a.md', plan: PLAN } as never)
  expect(planCost(w)).toEqual(before)
})

// One submit of this mod out at a time: two of them queued behind one turn would merge, and the first never settle.
const turnOf = ($: Engine, text: string) => $.turn.start({ text, turnId: 't2' })
const OTHER_ID = 'ffffffff-0000-4000-8000-000000000000'
const texts = (w: World) => w.submits.map(s => s.text)

test('a message and an answer behind one running turn: the answer waits, both settle, and a later message arrives', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after, clock } = world(on)
  await reviewing($, w, after)
  await after(4000)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve)) // a turn runs
  request(w, 1, clock.now())
  await after(5000)
  expect(w.submits).toHaveLength(1)
  await answerPlan(w, after, answered('revise'))
  expect([w.submits.length, w.plan?.wake?.text, !!w.plan?.wake?.isOut]).toEqual([1, notApprovedText, false])
  w.submitGate = undefined
  release() // the turn ended: the message's own turn starts
  await after(1000)
  expect([texts(w), w.plan]).toEqual([[lineOf(R(1), 'message 1'), notApprovedText], idle])
  request(w, 2, clock.now())
  await after(15_000)
  expect(texts(w).slice(2)).toEqual([lineOf(R(2), 'message 2')])
})

test('a message and an answer refused after an Esc: at the next turn both arrive, once each, and the window closes', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after, clock } = world(on)
  await reviewing($, w, after)
  await after(4000)
  w.drop = STOP
  request(w, 1, clock.now())
  await after(5000)
  await answerPlan(w, after, answered('revise'))
  expect(w.submits).toHaveLength(2)
  w.drop = undefined
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve)) // the user's turn runs
  await turn($)
  await after(5000)
  expect([texts(w).slice(2), w.marks?.sent]).toEqual([[notApprovedText], []]) // the message waits, not marked
  w.submitGate = undefined
  release()
  await after(1000)
  expect([texts(w).slice(2), requestRuns(w)]).toEqual([[notApprovedText, lineOf(R(1), 'message 1')], [asked(1)]]) // with no process
  expect(w.plan).toEqual(idle)
  await turn($)
  await after(120_000)
  expect([w.submits.length, w.marks?.sent]).toEqual([4, [R(1)]])
  expect(await exitPlan($)).toEqual({ deny: DENY }) // no REVISE_DENY after the wake entered
})

for (const isRefused of [false, true]) {
  test(`a message that comes while the wake is out waits unmarked, with no process, and goes as it settles (${isRefused ? 'refused' : 'entered'})`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after, clock } = world(on)
    await reviewing($, w, after)
    await after(4000)
    let release = () => {}
    w.submitGate = new Promise(resolve => (release = resolve))
    await answerPlan(w, after, answered('approve'))
    request(w, 1, clock.now())
    await after(10_000)
    expect([w.submits.length, requestRuns(w), w.marks?.sent]).toEqual([1, [], []])
    if (isRefused) w.drop = STOP
    w.submitGate = undefined
    release()
    await after(1000) // no look is due: the wake's end starts it
    expect([texts(w), requestRuns(w)]).toEqual([[approvedText(), lineOf(R(1), 'message 1')], [asked(1)]])
  })
}

test('an answer that comes during inbox requests waits for that hand-over', { options: { plan: 'inbox' }, plugins: [slowRequests] }, async ($, on) => {
  const { w, after, clock } = world(on)
  await reviewing($, w, after)
  await after(4000)
  request(w, 1, clock.now())
  await after(5000) // the command runs
  await answerPlan(w, after, answered('approve'))
  expect(w.submits).toEqual([])
  await after(3000)
  expect(texts(w)).toEqual([lineOf(R(1), 'message 1'), approvedText()])
})

test('a turn during a hand-over: the kept wake goes when that ends', { options: { plan: 'inbox' }, plugins: [slowRequests] }, async ($, on) => {
  const { w, after, clock } = world(on)
  w.drop = STOP
  await reviewing($, w, after)
  await answerPlan(w, after, answered('approve'))
  await after(3000)
  w.drop = undefined
  request(w, 1, clock.now())
  await after(5000) // the command runs
  await turn($)
  await after(1000)
  expect(w.submits).toHaveLength(1)
  await after(2000)
  expect(texts(w).slice(1)).toEqual([lineOf(R(1), 'message 1'), approvedText()])
})

test('a second answer waits for the first wake the engine still holds', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  await answerPlan(w, after, answered('approve'))
  expect(await exitPlan($, { plan: OTHER_PLAN })).toEqual({ deny: DENY })
  await after(1000)
  await answerPlan(w, after, answered('revise'))
  expect(texts(w)).toEqual([approvedText()])
  w.submitGate = undefined
  release()
  await after(1000)
  expect([texts(w), w.plan]).toEqual([[approvedText(), notApprovedText], idle])
})

test('a /clear while the wake is being written as out: it is not submitted', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved', approvedText(), PLAN, true)
  await start($)
  let release = () => {}
  w.planSetGate = new Promise(resolve => (release = resolve))
  await turn($)
  await after(1000)
  const ending = $.session.end({ reason: 'clear', sessionId: w.sessionId, resume: { id: w.sessionId } })
  await after(1000)
  release()
  await ending
  await after(1000)
  expect([w.submits, w.plan]).toEqual([[], null])
})

// A reload while the engine holds the wake: that prompt still runs, and only its turn's text says so.
test('the wake is written as out before its submit, and as not out when it was refused', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.drop = STOP
  await reviewing($, w, after)
  await answerPlan(w, after, answered('approve'))
  expect(w.planAtSubmit[0]?.wake).toEqual({ text: approvedText(), isToasted: false, isOut: true })
  expect(w.plan?.wake).toEqual({ text: approvedText(), isToasted: true, isOut: false })
  await turn($) // refused again
  await after(1000)
  expect([w.planAtSubmit[1]?.wake?.isOut, w.plan?.wake?.isOut]).toEqual([true, false])
})

const leftOut = (): Plan => ({ topic: TOPIC, text: PLAN, phase: 'approved', wake: { text: approvedText(), isToasted: false, isOut: true } })
const merged = () => `The signoff plugin sent a message: ${approvedText()}\n${lineOf(R(1), 'message 1')}`

test('a reload while the engine holds the wake: its own turn lets it go, with no copy', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = leftOut()
  await start($)
  await turnOf($, merged())
  await after(1000)
  expect([w.submits, w.plan]).toEqual([[], { topic: TOPIC, text: PLAN, phase: 'approved', wake: null }])
  await turn($)
  await after(1000)
  expect(w.submits).toEqual([])
})

test('a reload while the engine holds the wake: no copy at the first turn, and its turn after that lets it go', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = leftOut()
  await start($)
  await turn($) // the user's, queued before it
  await after(1000)
  expect(w.submits).toEqual([])
  await turnOf($, merged())
  await after(1000)
  expect([w.submits, w.plan?.wake]).toEqual([[], null])
})

test('a wake left out that never shows goes at the second turn', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = leftOut()
  await start($)
  await turn($)
  await after(1000)
  expect(w.submits).toEqual([])
  await turn($)
  await after(1000)
  expect([texts(w), w.plan?.wake]).toEqual([[approvedText()], null])
})

// An old answer never answers a later review.
for (const [how, choice, native] of [
  ['an approval used by a success', 'approve', { result: { plan: 'shown', isAgent: false } }],
  ['an approval used by a rejection', 'approve', { result: 'User rejected the plan', isError: true }],
  ['a revise', 'revise', undefined],
] as const) {
  test(`${how} never answers a later review killed before its round: one new round, no message`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    await reviewing($, w, after)
    await answerPlan(w, after, answered(choice))
    if (native) {
      w.nativeAnswer = native as never
      await exitPlan($) // used up
      await after(1000)
    }
    const [submits, natives] = [w.submits.length, w.native.length]
    expect(await exitPlan($)).toEqual({ deny: DENY }) // the same text: a new review, whose round is not written yet
    await after(1000)
    w.isStateDead = true // a reload kills its child
    w.spawns[1]?.end('', null, 'SIGTERM')
    await after(1000)
    w.isStateDead = false
    expect(await exitPlan($)).toEqual({ deny: DENY })
    await after(1000)
    expect(w.spawns[2]?.argv).toEqual(planArgv('--resume'))
    w.spawns[2]?.end(`${ANSWERS}\n`) // the newest round is the old one, done, the same bytes
    await after(1000)
    expect([w.submits.length, w.toasts, w.plan?.phase]).toEqual([submits, [], 'review'])
    expect(w.spawns.slice(3).map(s => [s.argv, s.cwd, s.input])).toEqual([[planArgv(), `${ROOT}/src`, PLAN]])
    expect(await exitPlan($)).toEqual({ deny: OPEN })
    expect(w.native).toHaveLength(natives)
  })
}

test('a first child whose file clock is 5 seconds behind still approves, with one round', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  w.files[ANSWERS] = { text: answered('approve'), mtimeMs: NOW - 5000 }
  w.spawns[0]?.end(`${ANSWERS}\n`)
  await after(1000)
  expect([texts(w), w.spawns.length]).toEqual([[approvedText()], 1])
})

test('the round started again is a first child: an old file time does not start a third', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = { ...held('review')!, since: NOW }
  await start($)
  await after(1000)
  w.files[ANSWERS] = { text: answered('approve'), mtimeMs: NOW - 5000 }
  w.spawns[0]?.end(`${ANSWERS}\n`)
  await after(1000)
  expect(w.spawns).toHaveLength(2)
  w.spawns[1]?.end(`${ANSWERS}\n`)
  await after(1000)
  expect([texts(w), w.spawns.length]).toEqual([[approvedText()], 2])
})

for (const [when, offset] of [['as the review began', 0], ['after it began', 3000]] as const) {
  test(`a resumed child's answer written ${when} is that review's answer, with one round`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    w.plan = { ...held('review')!, since: NOW }
    await start($)
    await after(1000)
    expect(w.spawns.map(s => s.argv)).toEqual([planArgv('--resume')])
    w.files[ANSWERS] = { text: answered('approve'), mtimeMs: NOW + offset }
    w.spawns[0]?.end(`${ANSWERS}\n`)
    await after(1000)
    expect([texts(w), w.spawns.length]).toEqual([[approvedText()], 1])
  })
}

for (const since of [undefined, 'yesterday'] as const) {
  test(`a resumed child with no usable since (${since}) takes no answer`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    w.plan = { ...held('review')!, since: since as never }
    await start($)
    await after(1000)
    await answerPlan(w, after, answered('approve'))
    expect([w.submits, w.spawns.map(s => s.argv)]).toEqual([[], [planArgv('--resume'), planArgv()]])
  })
}

test('a respawn keeps the time the review began', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on, { lock: false })
  w.plan = { ...held('review')!, since: NOW - 60_000 }
  await start($)
  await after(5000)
  w.files[`${SO}/inbox.lock`] = { text: '', mtimeMs: NOW + 5000 }
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  expect(w.plan?.since).toBe(NOW - 60_000)
})

// The review's root: a move of the session's root does not move a review to another project's folder.
test('a review keeps its root, and every respawn runs there', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = { ...held('review')!, since: NOW, root: `${ROOT}/src` }
  w.root = '/work' // a /cd, then a reload
  await start($)
  await after(1000)
  expect(w.spawns.map(s => s.cwd)).toEqual([`${ROOT}/src`])
})

test('a take-over keeps the root, and a resume by a later call runs there', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  expect([w.plan?.root, w.plan?.since]).toEqual([`${ROOT}/src`, NOW])
  w.isStateDead = true
  w.spawns[0]?.end('', null, 'SIGTERM')
  await after(1000)
  w.isStateDead = false
  w.root = '/work'
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  expect(w.spawns[1]?.cwd).toBe(`${ROOT}/src`)
  w.files[ANSWERS] = { text: answered('approve'), mtimeMs: NOW - 5000 }
  w.spawns[1]?.end(`${ANSWERS}\n`)
  await after(1000)
  expect(w.spawns[2]?.cwd).toBe(`${ROOT}/src`)
})

// An approval is used up before the pass.
test('two calls of the approved text at the same time give one pass', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  let release = () => {}
  w.nativeGate = new Promise(resolve => (release = resolve))
  const calls = [exitPlan($), exitPlan($)]
  await after(1000)
  const passes = w.native.length
  release()
  await Promise.all(calls)
  expect(passes).toBe(1)
})

test('a rejected pass leaves a newer review alone', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  let release = () => {}
  w.nativeGate = new Promise(resolve => (release = resolve))
  w.nativeAnswer = { result: 'User rejected the plan', isError: true }
  const pass = exitPlan($)
  await after(1000)
  expect(await exitPlan($, { plan: OTHER_PLAN })).toEqual({ deny: DENY })
  release()
  await pass
  await after(1000)
  expect([w.spawns[0]?.isStopped, w.plan?.phase]).toEqual([false, 'review'])
})

test('a pass that succeeds still ends a newer review', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  let release = () => {}
  w.nativeGate = new Promise(resolve => (release = resolve))
  const pass = exitPlan($)
  await after(1000)
  expect(await exitPlan($, { plan: OTHER_PLAN })).toEqual({ deny: DENY })
  release()
  await pass
  await after(1000)
  expect([w.spawns[0]?.isStopped, w.plan]).toEqual([true, idle])
})

test('an interrupt after the use-up loses the approval: it is never restored', { options: { plan: 'inbox' }, plugins: [interrupts] }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved', approvedText(), PLAN, true)
  await start($)
  let release = () => {}
  w.planSetGate = new Promise(resolve => (release = resolve))
  const calling = exitPlan($)
  await after(1000)
  expect(await calling).toEqual({ deny: 'interrupted' })
  release()
  await after(1000)
  await turn($)
  await after(1000)
  expect([w.plan, w.submits]).toEqual([idle, []])
})

test('an interrupted call never restores a wake that entered meanwhile', { options: { plan: 'inbox' }, plugins: [interrupts] }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('revise', notApprovedText, PLAN, true)
  await start($)
  let releaseSubmit = () => {}
  w.submitGate = new Promise(resolve => (releaseSubmit = resolve))
  await turn($)
  await after(1000)
  let release = () => {}
  w.planSetGate = new Promise(resolve => (release = resolve))
  const calling = exitPlan($, { plan: OTHER_PLAN })
  await after(1000)
  releaseSubmit() // the wake entered
  await after(1000)
  expect(await calling).toEqual({ deny: 'interrupted' })
  release()
  await after(1000)
  await turn($)
  await after(1000)
  expect([w.submits.length, w.plan]).toEqual([1, idle])
})

// The approval and the respawn are this session's.
test('an approval of another session id does not pass: a new review with a topic of this session', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  w.sessionId = OTHER_ID
  await start($)
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  expect([w.native, w.spawns.map(s => s.argv[3])]).toEqual([[], [TOPIC.replace('0a1b2c3d', 'ffffffff')]])
})

test('a review of another session id is not respawned, at a load or by a call', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('review')
  w.sessionId = OTHER_ID
  await start($)
  await after(1000)
  expect(w.spawns).toEqual([])
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  const argv = planArgv()
  argv[3] = TOPIC.replace('0a1b2c3d', 'ffffffff')
  expect(w.spawns.map(s => s.argv)).toEqual([argv])
})

test('a /clear while the load reads the kept wake sends it no more', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved', approvedText())
  let release = () => {}
  w.planGetGate = new Promise(resolve => (release = resolve))
  const starting = start($)
  await after(1000)
  const ending = $.session.end({ reason: 'clear', sessionId: w.sessionId, resume: { id: w.sessionId } })
  await after(1000)
  release()
  await starting
  await ending
  w.sessionId = OTHER_ID
  await turn($)
  await after(1000)
  expect([w.submits, w.plan]).toEqual([[], null])
})

// The load's one inbox home run.
test('an interrupted first inbox home is asked again at the next need', { options: { plan: 'inbox' }, plugins: [interrupts] }, async ($, on) => {
  const { w, after } = world(on)
  await start($)
  let release = () => {}
  w.homeGate = new Promise(resolve => (release = resolve))
  const calling = exitPlan($)
  await after(1000)
  await calling
  w.homeGate = undefined
  release()
  await after(10_000)
  const homes = w.ran.filter(a => a[2] === 'home').length
  expect([w.spawns.length, homes, w.looked.some(p => p.includes('/requests'))]).toEqual([0, 2, true])
})

test('an interrupted wait for the timer run asks nothing again', { options: { plan: 'inbox' }, plugins: [interrupts] }, async ($, on) => {
  const { w, after } = world(on)
  let release = () => {}
  w.homeGate = new Promise(resolve => (release = resolve))
  await start($)
  await after(5000) // the timer's run
  const calling = exitPlan($)
  await after(1000)
  await calling
  release()
  await after(10_000)
  expect([w.ran.filter(a => a[2] === 'home').length, w.spawns]).toEqual([1, []])
})

const homeFailsOnce = {
  name: 'homefails',
  tier: 'prepend' as const,
  register(on: On) {
    let runs = 0
    on('process.run', async ($, e, next) => {
      if (e.argv[2] !== 'home') return next(e)
      runs += 1
      $.ui.log(`test: home run ${runs}`, { to: 'debug' })
      return runs === 1 ? { deny: 'ENOENT' } : next(e)
    })
  },
}
test('another failure of inbox home is still asked once per load', { options: { plan: 'inbox' }, plugins: [homeFailsOnce] }, async ($, on) => {
  const { w, after } = world(on)
  await start($)
  await exitPlan($) // not interrupted
  await after(30_000)
  expect(w.logs.filter(l => l.startsWith('test: home run'))).toEqual(['test: home run 1'])
})

for (const [what, cwd, options] of [
  ['a root with a zero-width non-joiner', `${ROOT}/mi‌ravad`, {}],
  ['a folder setting with a joiner', `${ROOT}/src`, { folder: 'fam‍ily' }],
] as const) {
  test(`${what} goes to Claude Code's own path, and no answer is lost`, { options: { plan: 'inbox', ...options } }, async ($, on) => {
    const { w, after } = world(on, { cwd })
    await start($, { cwd })
    expect(await exitPlan($)).toEqual(w.nativeAnswer)
    await after(1000)
    expect([w.spawns, w.submits]).toEqual([[], []])
  })
}

// The general review's race tests.
test('a /clear during the write of the answer', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  let release = () => {}
  w.planSetGate = new Promise(resolve => (release = resolve))
  await answerPlan(w, after, answered('approve'))
  // A decision queued between that write and the /clear's own, so the clear's second stop comes too late to cover it.
  let releaseId = () => {}
  w.idGate = new Promise(resolve => (releaseId = resolve))
  const calling = exitPlan($, { plan: OTHER_PLAN })
  await after(1000)
  const ending = $.session.end({ reason: 'clear', sessionId: w.sessionId, resume: { id: w.sessionId } })
  await after(1000)
  release()
  await after(1000)
  expect(w.submits).toEqual([])
  releaseId()
  await calling
  await ending
  await after(1000)
  expect([w.plan, w.submits]).toEqual([null, []])
})

test('a call before the respawn timer starts the one child', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('review')
  await start($)
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  expect(w.spawns).toHaveLength(1)
})

test('a child started by a decision queued before a native success ends with the plan', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await start($)
  let releaseNative = () => {}
  w.nativeGate = new Promise(resolve => (releaseNative = resolve))
  const native = exitPlan($, { plan: 'x'.repeat(BIG + 1) })
  await after(1000)
  let releaseId = () => {}
  w.idGate = new Promise(resolve => (releaseId = resolve))
  const taken = exitPlan($)
  await after(1000)
  releaseNative()
  await after(1000)
  releaseId()
  await taken
  await native
  await after(1000)
  expect([w.spawns.map(s => s.isStopped), w.plan]).toEqual([[true], idle])
})

test('an answer being taken in while a native success ends the plan', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  let releaseNative = () => {}
  w.nativeGate = new Promise(resolve => (releaseNative = resolve))
  const native = exitPlan($, { plan: 'x'.repeat(BIG + 1) })
  await after(1000)
  let release = () => {}
  w.planGetGate = new Promise(resolve => (release = resolve))
  await answerPlan(w, after, answered('approve'))
  // A decision queued before that success, so endPlan's second stop comes too late to cover it.
  let releaseId = () => {}
  w.idGate = new Promise(resolve => (releaseId = resolve))
  const calling = exitPlan($, { plan: OTHER_PLAN })
  await after(1000)
  releaseNative()
  await after(1000)
  release()
  await after(1000)
  expect(w.submits).toEqual([])
  releaseId()
  await calling
  await native
  await after(1000)
  expect([w.plan, w.submits]).toEqual([idle, []])
})

test('a turn while the wake is out, then refused: no copy until the turn after', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  await answerPlan(w, after, answered('approve'))
  await turn($)
  await after(1000)
  w.drop = STOP
  w.submitGate = undefined
  release()
  await after(10_000)
  expect(w.submits).toHaveLength(1)
  w.drop = undefined
  await turn($)
  await after(1000)
  expect(w.submits).toHaveLength(2)
})

test('a call interrupted while it looks for the project starts no child of a resume', { options: { plan: 'inbox' }, plugins: [interrupts] }, async ($, on) => {
  const { w, after } = world(on, { lock: false })
  w.plan = held('review')
  await start($)
  await after(1000)
  w.files[`${SO}/inbox.lock`] = { text: '', mtimeMs: NOW + 1000 }
  let release = () => {}
  w.rootGate = new Promise(resolve => (release = resolve))
  const calling = exitPlan($)
  await after(1000)
  expect(await calling).toEqual({ deny: 'interrupted' })
  release()
  await after(1000)
  expect([w.spawns, w.plan]).toEqual([[], held('review')])
})

// An answer that waits for a hand-over was never sent: another text does not drop it unseen.
/** An inbox message's submit is out, held by the engine, as the review's answer comes: the wake waits for it. */
async function answerBehindMessage($: Engine, w: World, after: (ms: number) => Promise<void>, now: () => number, text: string) {
  await reviewing($, w, after)
  await after(4000)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  request(w, 1, now())
  await after(5000)
  await answerPlan(w, after, text)
  w.submitGate = undefined
  expect([texts(w), w.plan?.wake?.isOut]).toEqual([[lineOf(R(1), 'message 1')], false])
  return release
}
const wakes = (w: World) => texts(w).filter(t => t.startsWith(FRAME))

for (const [name, text, deny] of [
  ['revise', answered('revise'), REVISE_DENY],
  ['another source', answered('approve', 'elsewhere'), ANSWERED_DENY],
] as const) {
  test(`an answer that waits for a hand-over (${name}): another text gets the fixed deny, and the answer follows`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after, clock } = world(on)
    const release = await answerBehindMessage($, w, after, () => clock.now(), text)
    expect(await exitPlan($, { plan: OTHER_PLAN })).toEqual({ deny })
    release()
    await after(5000)
    expect([wakes(w), w.spawns.length, w.plan]).toEqual([[notApprovedText], 1, idle])
  })
}

test('an answer whose submit is out is still dropped by another text: no wider deny', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  let release = () => {}
  w.submitGate = new Promise(resolve => (release = resolve))
  await answerPlan(w, after, answered('revise')) // the engine holds its submit
  expect(await exitPlan($, { plan: OTHER_PLAN })).toEqual({ deny: DENY })
  release()
})

test('an approval that waits for a hand-over is still dropped by another text', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after, clock } = world(on)
  const release = await answerBehindMessage($, w, after, () => clock.now(), answered('approve'))
  expect(await exitPlan($, { plan: OTHER_PLAN })).toEqual({ deny: DENY })
  release()
  await after(5000)
  expect([wakes(w), w.spawns.length, w.native]).toEqual([[], 2, []])
})

test('an answer that waited, was sent and refused is still dropped by another text', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after, clock } = world(on)
  const release = await answerBehindMessage($, w, after, () => clock.now(), answered('revise'))
  w.drop = STOP
  release()
  await after(1000)
  expect(wakes(w)).toEqual([notApprovedText])
  expect(await exitPlan($, { plan: OTHER_PLAN })).toEqual({ deny: DENY })
  await after(1000)
  w.drop = undefined
  await turn($)
  await after(1000)
  expect([wakes(w).length, w.spawns.length, w.plan?.phase]).toEqual([1, 2, 'review'])
})

test('an answer that waited and went with a /clear leaves nothing of it for the next answer', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after, clock } = world(on)
  const release = await answerBehindMessage($, w, after, () => clock.now(), answered('revise'))
  await $.session.end({ reason: 'clear', sessionId: w.sessionId, resume: { id: w.sessionId } })
  release()
  await after(1000)
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  w.drop = STOP
  await answerPlan(w, after, answered('revise'))
  expect(await exitPlan($, { plan: OTHER_PLAN })).toEqual({ deny: DENY })
  await after(30_000)
  expect(wakes(w)).toHaveLength(1)
})

test('a wake that waited and was refused is not sent again by time', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after, clock } = world(on)
  const release = await answerBehindMessage($, w, after, () => clock.now(), answered('approve'))
  w.drop = STOP
  release()
  await after(1000)
  expect(wakes(w)).toHaveLength(1)
  await after(30_000)
  expect(wakes(w)).toHaveLength(1)
})

test('a left out wake that entered is never sent at a later turn', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved', approvedText(), PLAN, false, true)
  await start($)
  await $.turn.start({ turnId: 't0', text: `queued\n${approvedText()}` })
  await after(1000)
  for (let n = 0; n < 3; n++) {
    await turn($)
    await after(1000)
  }
  expect(w.submits).toEqual([])
})

for (const isOut of [false, true]) {
  test(`another session id gets no wake (${isOut ? 'left out' : 'kept'})`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    w.plan = held('approved', approvedText(), PLAN, false, isOut)
    w.sessionId = OTHER_ID
    await start($)
    for (let n = 0; n < 2; n++) {
      await turn($)
      await after(1000)
    }
    expect(w.submits).toEqual([])
  })
}

// A resumed child's answer also needs `saved`, the inbox's clock: a file's time can be moved.
for (const [why, mtimeMs] of [
  ['the file clock is 4 s ahead', NOW + 4000],
  ['the old file was touched after the take-over', NOW + 60_000],
] as const) {
  test(`an old answer never answers a later review: ${why}`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    await reviewing($, w, after)
    await answerPlan(w, after, answered('approve'))
    w.nativeAnswer = { result: 'User rejected the plan', isError: true } as never
    await exitPlan($) // used up
    await after(1000)
    expect(await exitPlan($)).toEqual({ deny: DENY })
    await after(1000)
    w.files[ANSWERS] = { text: answered('approve'), mtimeMs }
    w.isStateDead = true // a reload kills the new child
    w.spawns[1]?.end('', null, 'SIGTERM')
    await after(1000)
    w.isStateDead = false
    await exitPlan($)
    await after(1000)
    w.spawns[2]?.end(`${ANSWERS}\n`)
    await after(1000)
    expect([texts(w), w.plan?.phase, w.spawns.slice(3).map(s => s.argv)]).toEqual([[approvedText()], 'review', [planArgv()]])
  })
}

for (const [why, since, saved, takes] of [
  ['saved 999 ms before the review began', NOW + 999, '2026-11-10T09:00:00Z', true],
  ['saved 1000 ms before the review began', NOW + 1000, '2026-11-10T09:00:00Z', false],
  ['a current saved', NOW, '2026-11-10T09:00:03Z', true],
  ['no saved', NOW, null, false],
  ['a saved that is no time', NOW, 'yesterday', false],
] as const) {
  test(`a resumed child's answer with ${why}: ${takes ? 'it approves' : 'no answer, a new round'}`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    w.plan = { ...held('review'), since }
    await start($)
    await after(1000)
    w.files[ANSWERS] = { text: answered('approve', 'user', true, saved), mtimeMs: NOW + 5000 }
    w.spawns[0]?.end(`${ANSWERS}\n`)
    await after(1000)
    expect([texts(w), w.spawns.length]).toEqual(takes ? [[approvedText()], 1] : [[], 2])
  })
}

test('a resumed child with a since that is text but reads as a number takes no answer', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = { ...held('review'), since: '0' as unknown as number }
  await start($)
  await after(1000)
  w.files[ANSWERS] = { text: answered('approve'), mtimeMs: NOW + 5000 }
  w.spawns[0]?.end(`${ANSWERS}\n`)
  await after(1000)
  expect([texts(w), w.spawns.length]).toEqual([[], 2])
})

test('a child without --resume is never checked by saved', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  await answerPlan(w, after, answered('approve', 'user', true, '2026-11-09T09:00:00Z'))
  expect([texts(w), w.spawns.length]).toEqual([[approvedText()], 1])
})

// The hook's budget runs in real time, also in the kit, and each stand-in has a budget of its own. Measured in the
// kit with probe plugins: 10 s up to 2.1.337, 40 s from 2.1.339 (not checked in a live session). So the first gate
// holds a fixed time under 10 s, and the gate the lapse lands in holds until the test sees the lapse, at most the
// largest known budget: the order is the same on both, and an engine with 10 s does not wait 40.
const BUDGET_MS = 40_000
declare const setTimeout: (done: () => void, ms: number) => unknown // the mod's types have no timers
const real = (ms: number) => new Promise<void>(resolve => setTimeout(resolve, ms))
/** Real time until `seen()` holds, at most BUDGET_MS. */
const lapse = async (seen: () => boolean) => {
  for (let ms = 0; ms < BUDGET_MS && !seen(); ms += 50) await real(50)
}
test('past the hook budget the .catch still ends the plan state after a native success', { options: { plan: 'inbox' }, timeoutMs: 2 * BUDGET_MS }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  await after(1000)
  let releaseRead = () => {}
  let releaseId = () => {}
  w.planGetGate = new Promise(resolve => (releaseRead = resolve))
  w.idGate = new Promise(resolve => (releaseId = resolve))
  const holding = exitPlan($, { plan: OTHER_PLAN }) // 7 seconds at the read, then at the id until the lapse
  await real(100)
  const waiting = exitPlan($, { plan: 'A third plan' }) // waits on the queue alone, past its budget
  await real(6900)
  w.planGetGate = undefined
  releaseRead()
  await lapse(() => w.native.length > 0)
  expect(w.native).toEqual(['A third plan']) // Claude Code's own path, which succeeded
  w.idGate = undefined
  releaseId()
  await Promise.all([holding, waiting].map(call => call.catch(() => undefined)))
  await after(2000)
  expect([w.plan?.phase ?? null, w.spawns.map(s => s.isStopped)]).toEqual([null, [true]]) // the review the other call began
})

// The approved plan passes Claude Code's dialog: the permission request carries no tool_use_id (measured), so its one
// allow goes to the request that comes while the passing call's next(e) runs.
const PLAN_FILE = `${HOME}/.claude/plans/a-plan.md`
const CALLED = { plan: `${PLAN}\n`, planFilePath: PLAN_FILE } // as Claude Code calls it: the plan's own end of line
const asks = ($: Engine, input: unknown = CALLED, more: Record<string, unknown> = {}) =>
  $.classic.PermissionRequest({
    hook_event_name: 'PermissionRequest',
    session_id: 's',
    transcript_path: '/t',
    cwd: ROOT,
    permission_mode: 'plan',
    tool_name: 'ExitPlanMode',
    tool_input: input,
    ...more,
  } as never)
const ALLOW = { decision: { behavior: 'allow', updatedInput: CALLED } }
const DIALOG = {} // the request went on to Claude Code's own dialog

/** The approved plan's call, held in its next(e): the dialog is up. */
async function inWindow($: Engine, w: World, after: (ms: number) => Promise<void>, input: Record<string, unknown> = CALLED) {
  let release = () => {}
  w.nativeGate = new Promise(resolve => (release = resolve))
  const calling = exitPlan($, input)
  await after(1000)
  return { calling, release }
}

test('an approval from Signoff passes the dialog: one allow with the request own input, no mode', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  await reviewing($, w, after)
  await answerPlan(w, after, answered('approve'))
  expect([texts(w), w.plan]).toEqual([[approvedText()], held('approved')]) // the wake entered
  const { calling, release } = await inWindow($, w, after)
  expect([w.native, w.plan]).toEqual([[CALLED.plan], idle])
  expect(await asks($)).toEqual(ALLOW) // no updatedPermissions: Claude Code picks the mode
  release()
  expect(await calling).toEqual(w.nativeAnswer)
  expect(await asks($)).toEqual(DIALOG) // the window closed with its next(e)
  expect(await exitPlan($, CALLED)).toEqual({ deny: DENY }) // once: the same text is a new review
  expect(await asks($)).toEqual(DIALOG)
})

// The passing call's own request is the window's first main-loop ExitPlanMode one: a rewritten one uses the window up,
// so a later request (another call's) gets no allow. A subagent's or another tool's leaves it.
for (const c of [
  { name: 'another text', input: { plan: OTHER_PLAN, planFilePath: PLAN_FILE } },
  { name: 'no plan', input: { planFilePath: PLAN_FILE } },
  { name: 'a plan that is no text', input: { plan: 5, planFilePath: PLAN_FILE } },
  { name: 'an unknown key', input: { ...CALLED, mode: 'x' } },
  { name: 'another plan file', input: { plan: CALLED.plan, planFilePath: `${HOME}/.claude/plans/b-plan.md` } },
  { name: 'no plan file', input: { plan: CALLED.plan } },
  { name: 'an input that is no object', input: null },
  { name: 'agent_id', more: { agent_id: 'a1b2c3', agent_type: 'general-purpose' }, leaves: true },
  { name: 'another tool', more: { tool_name: 'Bash' }, leaves: true },
]) {
  test(`in the pass window a request with ${c.name} goes to the dialog, and ${c.leaves ? 'leaves' : 'uses up'} the allow`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on)
    w.plan = held('approved')
    await start($)
    const { calling, release } = await inWindow($, w, after)
    expect(await asks($, c.input === undefined ? CALLED : c.input, c.more)).toEqual(DIALOG)
    expect(await asks($)).toEqual(c.leaves ? ALLOW : DIALOG)
    release()
    await calling
  })
}

// Measured on the Mac (2.1.347): the main loop's request carries agent_id and agent_type as keys whose value is
// undefined. That is the main loop's: the window is taken. (Windows' value is PC-2's to measure.)
test('in the pass window a request with agent_id and agent_type present as undefined gets the allow', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  const { calling, release } = await inWindow($, w, after)
  expect(await asks($, CALLED, { agent_id: undefined, agent_type: undefined })).toEqual(ALLOW)
  expect(await asks($)).toEqual(DIALOG)
  release()
  await calling
})

// ExitPlanMode's one declared key, which Claude Code no longer uses: a Bash grant the user never saw in Signoff.
test('an approved plan with allowedPrompts passes once, and the allow carries no allowedPrompts', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  const { calling, release } = await inWindow($, w, after)
  expect(await asks($, { ...CALLED, allowedPrompts: [{ tool: 'Bash', prompt: 'run tests' }] })).toEqual(ALLOW)
  expect(await asks($)).toEqual(DIALOG)
  release()
  await calling
})

test('a hook beneath that decides wins over the allow, and its answer goes back as it is', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  w.permissionBelow = { decision: { behavior: 'deny', message: 'my own rule' } }
  await start($)
  const { calling, release } = await inWindow($, w, after)
  expect(await asks($)).toEqual(w.permissionBelow)
  release()
  await calling
})

test('a rejection of the approved text itself in the dialog ends a kept approval', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  w.nativeAnswer = { result: 'User rejected the plan', isError: true }
  await start($)
  w.sessionId = '0a1b/../4e5f' // so the call takes Claude Code's own path
  await exitPlan($, CALLED)
  await after(1000)
  expect([w.native, w.plan]).toEqual([[CALLED.plan], idle])
})

test('a second request in the same window gets the dialog', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  const { calling, release } = await inWindow($, w, after)
  expect([await asks($), await asks($)]).toEqual([ALLOW, DIALOG])
  release()
  await calling
})

test('no window, no allow: before the pass, in review, with no state, and after the call', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  await after(1000)
  expect(await asks($)).toEqual(DIALOG) // before the pass
  const { calling, release } = await inWindow($, w, after)
  release() // no request came while it waited
  await calling
  expect(await asks($)).toEqual(DIALOG) // after its next(e) settled
  expect(await exitPlan($, CALLED)).toEqual({ deny: DENY })
  expect([w.plan?.phase, await asks($)]).toEqual(['review', DIALOG])
})

test('a call that takes Claude Code own path with no state opens no window', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on, { lock: false })
  await start($)
  const { calling, release } = await inWindow($, w, after)
  expect([w.native, w.plan, await asks($)]).toEqual([[CALLED.plan], null, DIALOG])
  release()
  await calling
})

test('two calls of the approved text whose dialogs overlap: one allow in all', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  const { calling, release } = await inWindow($, w, after)
  w.sessionId = '0a1b/../4e5f' // so the second call takes Claude Code's own path, as one the mod does not take over
  const second = exitPlan($, CALLED)
  await after(1000)
  expect(w.native).toEqual([CALLED.plan, CALLED.plan])
  expect([await asks($), await asks($)]).toEqual([ALLOW, DIALOG])
  release()
  await Promise.all([calling, second])
  expect(await asks($)).toEqual(DIALOG)
})

test('a call interrupted during the use-up write opens no window', { options: { plan: 'inbox' }, plugins: [interrupts] }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  await after(1000)
  let release = () => {}
  w.planSetGate = new Promise(resolve => (release = resolve))
  let open = () => {}
  w.nativeGate = new Promise(resolve => (open = resolve))
  const calling = exitPlan($, CALLED)
  await after(1000)
  expect(await calling).toEqual({ deny: 'interrupted' })
  w.planSetGate = undefined
  release()
  await after(1000)
  expect([w.plan, await asks($)]).toEqual([idle, DIALOG]) // used up, and lost
  open()
  await after(1000)
})

test('a use-up that found the state gone opens no window', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  await after(1000)
  let release = () => {}
  w.planSetGate = new Promise(resolve => (release = resolve))
  const { calling, release: open } = await inWindow($, w, after)
  w.setPlan(null) // another writer emptied it meanwhile
  w.planSetGate = undefined
  release()
  await after(1000)
  expect([w.native, w.plan, await asks($)]).toEqual([[CALLED.plan], null, DIALOG])
  open()
  await calling
})

test('an approved plan file that is not the kept text is no approval', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.drop = STOP // the message waits, so its phase stays
  await reviewing($, w, after)
  w.files[`${ROOT}/.signoff/${TOPIC}/plan-01.md`] = { text: OTHER_PLAN, mtimeMs: NOW } // what the user saw
  await answerPlan(w, after, answered('approve'))
  expect([texts(w), w.plan?.phase]).toEqual([[unreadText], 'answered'])
  expect(await exitPlan($, CALLED)).toEqual({ deny: ANSWERED_DENY })
})

// R1 without a clock: a resumed child's answer from a round the topic folder held at the take-over is older.
test('an old answer whose times look new never answers a resumed review: its round is not above the take-over', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = { ...held('review')!, since: NOW - 60_000, after: 1 } // a clock set back since: the old answer looks newer
  w.files[ANSWERS] = { text: answered('approve'), mtimeMs: NOW }
  await start($)
  await after(1000)
  w.spawns[0]?.end(`${ANSWERS}\n`)
  await after(1000)
  expect([texts(w), w.spawns.map(s => s.argv)]).toEqual([[], [planArgv('--resume'), planArgv()]])
})

test('a resumed child answer from a round above the take-over approves', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  const second = ANSWERS.replace('round-01', 'round-02')
  w.plan = { ...held('review')!, after: 1 }
  w.files[second] = { text: answered('approve'), mtimeMs: NOW }
  await start($)
  await after(1000)
  w.spawns[0]?.end(`${second}\n`)
  await after(1000)
  expect([texts(w), w.spawns.length]).toEqual([[approvedText(second)], 1])
})

test('a resumed review with no round from its take-over (an older build) takes no answer', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  const { after: _, ...older } = held('review')!
  w.plan = older
  await start($)
  await after(1000)
  await answerPlan(w, after, answered('approve'))
  expect([texts(w), w.spawns.map(s => s.argv)]).toEqual([[], [planArgv('--resume'), planArgv()]])
})

test('a take-over notes the highest round or plan number of its topic folder', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.files[`${ROOT}/.signoff/${TOPIC}/round-03.json`] = { text: '{}', mtimeMs: NOW }
  w.files[`${ROOT}/.signoff/${TOPIC}/plan-04.md`] = { text: PLAN, mtimeMs: NOW }
  w.files[`${ROOT}/.signoff/${TOPIC}/notes.md`] = { text: '', mtimeMs: NOW }
  await reviewing($, w, after)
  expect(w.plan?.after).toBe(4)
})

test('a saved whose text cannot be made is no answer and no message', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('review')
  await start($)
  await after(1000)
  w.files[ANSWERS] = {
    text: JSON.stringify({ version: 1, done: true, saved: { toString: 1 }, answers: { plan: { choice: 'approve', source: 'user' } } }),
    mtimeMs: NOW + 5000,
  }
  w.spawns[0]?.end(`${ANSWERS}\n`)
  await after(1000)
  expect([texts(w), w.spawns.length]).toEqual([[], 2])
})

// Expiry of a kept approval.
test('a rejection of another text in the dialog ends a kept approval', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on, { lock: false })
  w.plan = held('approved')
  w.nativeAnswer = { result: 'User rejected the plan', isError: true }
  await start($)
  await exitPlan($, { plan: OTHER_PLAN })
  await after(1000)
  expect([w.native, w.plan]).toEqual([[OTHER_PLAN], idle])
})

test('a prompt outside plan mode ends a kept approval; one in plan mode keeps it, and with none a prompt costs nothing', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  const prompt = (mode: string | undefined) =>
    $.classic.UserPromptSubmit({ hook_event_name: 'UserPromptSubmit', session_id: 's', transcript_path: '/t', cwd: ROOT, permission_mode: mode, prompt: 'go on' } as never)
  await start($)
  await after(1000)
  const reads = w.planReads
  await prompt('default')
  expect(w.planReads).toBe(reads)
  await reviewing($, w, after)
  await answerPlan(w, after, answered('approve'))
  await prompt('plan')
  await prompt(undefined) // a prompt that names no mode says nothing of it
  await after(1000)
  expect(w.plan?.phase).toBe('approved')
  await prompt('default') // the user left plan mode by hand
  await after(1000)
  expect(w.plan).toEqual(idle)
})

test('a prompt outside plan mode ends an open review: the child stops, the state is idle, and a late answer sends nothing', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  const prompt = (mode: string | undefined) =>
    $.classic.UserPromptSubmit({ hook_event_name: 'UserPromptSubmit', session_id: 's', transcript_path: '/t', cwd: ROOT, permission_mode: mode, prompt: 'forget the plan, just do it' } as never)
  await reviewing($, w, after)
  await prompt('plan')
  await prompt(undefined) // a prompt that names no mode says nothing of it
  await after(1000)
  expect([w.spawns[0]?.isStopped, w.plan]).toEqual([false, held('review')])
  await prompt('default') // the user left plan mode by hand
  await after(1000)
  expect([w.spawns[0]?.isStopped, w.plan]).toEqual([true, idle])
  await answerPlan(w, after, answered('approve')) // the user answers the old round much later
  await after(6000)
  expect([w.submits, w.toasts]).toEqual([[], []])
})

test('plan off: a native success, a permission request and a prompt cost the mod nothing', { options: { plan: 'off' } }, async ($, on) => {
  const { w, after } = world(on)
  await start($)
  await after(5000)
  const cost = () => [w.planReads, w.order.filter(o => o === 'set:plan').length, w.spawns.length]
  const before = cost()
  expect(await exitPlan($)).toEqual(w.nativeAnswer) // a success: the plan went through Claude Code's own dialog
  await asks($)
  await $.classic.UserPromptSubmit({ hook_event_name: 'UserPromptSubmit', session_id: 's', transcript_path: '/t', cwd: ROOT, permission_mode: 'default', prompt: 'go on' } as never)
  await after(1000)
  expect(cost()).toEqual(before)
})

test('plan off at a load with an approval: it ends', { options: { plan: 'off' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved', approvedText())
  await start($)
  await after(1000)
  expect([w.plan, w.submits]).toEqual([idle, []])
})

for (const [name, phase, wake, isOut] of [
  ['an approval with its wake kept', 'approved', approvedText(), false],
  ['an approval with its wake left out', 'approved', approvedText(), true],
  ['a revise with its wake kept', 'revise', notApprovedText, false],
  ['another answer with its wake kept', 'answered', unreadText, false],
] as const) {
  test(`plan off at a load with ${name}: no later turn sends it, and no state keeps the plan`, { options: { plan: 'off' } }, async ($, on) => {
    const { w, after } = world(on)
    w.plan = held(phase, wake, PLAN, false, isOut)
    await start($)
    await after(1000)
    await turn($)
    await after(1000)
    await turn($)
    await after(1000)
    expect([w.plan, texts(w)]).toEqual([idle, []])
  })
}

test('an approval is for its root: after a /cd into another project the same text is a new review there', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  w.root = '/work'
  await start($)
  expect(await exitPlan($, CALLED)).toEqual({ deny: DENY })
  await after(1000)
  expect([w.native, w.plan?.phase, w.spawns.map(s => s.cwd)]).toEqual([[], 'review', ['/work']])
})

// As the .catch test: the budget runs in real time, a gate of 7 seconds, then one until the lapse. It pins the
// outcome only: the kit's engine, as the measured one, gives a call past its own budget a next(e) that settles at
// once, so no window of its own lives. The two tests after it pin the guards for another call's lapse.
test('a call of the approved text past its hook budget never gets the allow', { options: { plan: 'inbox' }, timeoutMs: 2 * BUDGET_MS }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  await after(1000)
  let releaseRead = () => {}
  let releaseId = () => {}
  let open = () => {}
  w.planGetGate = new Promise(resolve => (releaseRead = resolve))
  w.idGate = new Promise(resolve => (releaseId = resolve))
  w.nativeGate = new Promise(resolve => (open = resolve))
  const holding = exitPlan($, { plan: OTHER_PLAN }) // 7 seconds at the read, then at the id until the lapse
  await real(100)
  const late = exitPlan($, CALLED) // waits on the queue alone, past its budget
  await real(6900)
  w.planGetGate = undefined
  releaseRead()
  await lapse(() => w.native.length > 0)
  expect(w.native).toEqual([CALLED.plan]) // past the budget: the .catch took Claude Code's own path
  const answers = [await asks($)] // its request
  w.files[`${SO}/inbox.lock`] = { text: '', mtimeMs: NOW - 60_000 } // so the holding call ends on that path too
  w.idGate = undefined
  releaseId()
  await real(500) // then the late call's own decision goes on
  answers.push(await asks($))
  open()
  await Promise.all([holding, late].map(call => call.catch(() => undefined)))
  expect(answers).toEqual([DIALOG, DIALOG])
})

// The two cross-call budget guards, driven in real time (from the security review of this change). A call's own
// clock stops in its $ calls (the gates below) and ticks while it waits on the queue; each stand-in has a budget of
// its own (10 s on 2.1.337; a gate of 33 s held on 2.1.341), so a fixed gate holds under 10 s and the gate the lapse
// lands in holds until the test sees it.
test('another call past its budget during a pass decision: that pass opens no window', { options: { plan: 'inbox' }, timeoutMs: 2 * BUDGET_MS }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  await after(1000)
  let releaseId = () => {}
  let releaseRoot = () => {}
  let open = () => {}
  w.idGate = new Promise(resolve => (releaseId = resolve))
  w.nativeGate = new Promise(resolve => (open = resolve))
  const passing = exitPlan($, CALLED) // held 6 s at the id, then at the root until the lapse: its own clock stopped
  await real(100)
  const late = exitPlan($, { plan: OTHER_PLAN }) // behind it on the queue, past its budget
  await real(5900)
  w.rootGate = new Promise(resolve => (releaseRoot = resolve))
  w.idGate = undefined
  releaseId()
  await lapse(() => w.native.length > 0)
  w.rootGate = undefined
  releaseRoot()
  await real(500)
  expect(w.native).toEqual([OTHER_PLAN, CALLED.plan]) // the late call's .catch, then the pass's next(e)
  expect(await asks($)).toEqual(DIALOG)
  open()
  await Promise.all([passing, late].map(call => call.catch(() => undefined)))
})

test('another call past its budget while a pass window is open closes it', { options: { plan: 'inbox' }, timeoutMs: 2 * BUDGET_MS }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  await after(1000)
  let releaseId = () => {}
  let releaseHolding = () => {}
  let open = () => {}
  w.idGate = new Promise(resolve => (releaseId = resolve))
  w.nativeGate = new Promise(resolve => (open = resolve))
  const passing = exitPlan($, CALLED) // held 5 s at the id
  await real(100)
  const holding = exitPlan($, { plan: 'A third plan' }) // next on the queue, held at its id from about 5 s
  await real(100)
  const late = exitPlan($, { plan: OTHER_PLAN }) // last on the queue, past its budget
  await real(4800)
  const first = releaseId
  w.idGate = new Promise(resolve => (releaseHolding = resolve)) // the holding call's id waits on this one
  first() // the pass opens its window at about 5 s; its native stand-in lasts its own budget, past the late lapse
  await real(500)
  expect(w.native).toEqual([CALLED.plan])
  await lapse(() => w.native.length > 1)
  expect(w.native).toEqual([CALLED.plan, OTHER_PLAN]) // the late call's .catch took Claude Code's own path
  expect(await asks($)).toEqual(DIALOG)
  w.idGate = undefined
  releaseHolding()
  open()
  await Promise.all([passing, holding, late].map(call => call.catch(() => undefined)))
})

test('a hook beneath that blocks (a command hook exit 2) keeps its block: no allow', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  w.permissionBelow = { block: 'my rule' }
  await start($)
  const { calling, release } = await inWindow($, w, after)
  expect(await asks($)).toEqual({ block: 'my rule' })
  release()
  await calling
})

test('a continue: false from beneath stays beside the allow', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  w.permissionBelow = { preventContinuation: true, stopReason: 'stop' }
  await start($)
  const { calling, release } = await inWindow($, w, after)
  expect(await asks($)).toEqual({ ...ALLOW, preventContinuation: true, stopReason: 'stop' })
  release()
  await calling
})

test('the use-up takes only this session own approval: another one written meanwhile opens no window', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.plan = held('approved')
  await start($)
  await after(1000)
  let release = () => {}
  w.planSetGate = new Promise(resolve => (release = resolve))
  const { calling, release: open } = await inWindow($, w, after)
  w.setPlan({ ...held('approved')!, topic: TOPIC.replace(/-plan-.*$/, '-plan-ffffffff') }) // another load's session
  w.planSetGate = undefined
  release()
  await after(1000)
  expect([w.native, await asks($)]).toEqual([[CALLED.plan], DIALOG])
  open()
  await calling
})

test('an Esc at the dialog of another text keeps a kept approval, as the words say', { options: { plan: 'inbox' }, plugins: [interrupts] }, async ($, on) => {
  const { w, after } = world(on, { lock: false })
  w.plan = held('approved')
  w.nativeAnswer = { result: 'The user interrupted', isError: true }
  await start($)
  await after(1000)
  let open = () => {}
  w.nativeGate = new Promise(resolve => (open = resolve))
  const calling = exitPlan($, { plan: OTHER_PLAN })
  await after(1000)
  expect(await calling).toEqual({ deny: 'interrupted' }) // the dialog was up: the Esc
  open()
  await after(1000)
  expect([w.native, w.plan]).toEqual([[OTHER_PLAN], held('approved')])
})

// The mod's copy of project_root(): the .signoff arm, the home folder skipped, and no root.
test('a take-over in a project marked only by its .signoff folder lists the topic there', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  delete w.files[`${ROOT}/.git`] // an entry of the kit's file table, not a file
  w.files['/work/.git'] = { text: '', mtimeMs: NOW } // an outer repository
  w.files[`${ROOT}/.signoff/${TOPIC}/round-02.json`] = { text: '{}', mtimeMs: NOW }
  await reviewing($, w, after)
  expect(w.plan?.after).toBe(2)
})

for (const [why, options] of [
  ['the home folder is never one', { env: { HOME: ROOT, SIGNOFF_INBOX_HOME: SO } }],
  ['no folder up from the root has a marker', {}],
] as const) {
  test(`a take-over with no project root keeps no after (${why})`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on, options as never)
    if (why.startsWith('no folder')) delete w.files[`${ROOT}/.git`]
    await reviewing($, w, after)
    expect(w.plan && 'after' in w.plan).toBe(false)
  })
}

// The mod's projectRoot and project_root() in common.py, on one table: tests/test_hooks.py runs the same cases
// against common.py, so a change on one side alone fails there or here (the top folder's row pins Python only: at
// / the mod would ask the kit for `//.git`). Keep the table strict JSON. A marker is a folder (dir), a file, a link
// to a folder or a link to nothing (dangling); the session folder is `from`, ROOT/src when absent; `root` null: none.
type RootCase = { why: string; home?: string; from?: string; markers: Record<string, 'dir' | 'file' | 'link' | 'dangling'>; root: string | null }
// project_root cases: begin
const PROJECT_ROOT_CASES: RootCase[] = [
  {"why": "a .git folder marks the project", "markers": {"/work/demo/.git": "dir"}, "root": "/work/demo"},
  {"why": "a .git file, as a worktree has, marks it too", "markers": {"/work/demo/.git": "file"}, "root": "/work/demo"},
  {"why": "the nearest marker wins: a .signoff folder under an outer repository", "markers": {"/work/.git": "dir", "/work/demo/.signoff": "dir"}, "root": "/work/demo"},
  {"why": "a .signoff that is a link marks nothing", "markers": {"/work/.git": "dir", "/work/demo/.signoff": "link"}, "root": "/work"},
  {"why": "a .signoff that is a file marks nothing", "markers": {"/work/.git": "dir", "/work/demo/.signoff": "file"}, "root": "/work"},
  {"why": "a .git that is a link marks the project", "markers": {"/work/demo/.git": "link"}, "root": "/work/demo"},
  {"why": "a .git link to nothing marks it too: its target is never looked at", "markers": {"/work/demo/.git": "dangling"}, "root": "/work/demo"},
  {"why": "a .signoff link to nothing marks nothing", "markers": {"/work/.git": "dir", "/work/demo/.signoff": "dangling"}, "root": "/work"},
  {"why": "the session folder itself can be the root", "from": "/work/demo/src", "markers": {"/work/demo/src/.signoff": "dir", "/work/demo/.git": "dir"}, "root": "/work/demo/src"},
  {"why": "the home folder is never one, and the look goes on above it", "home": "/work/demo", "markers": {"/work/demo/.git": "dir", "/work/.git": "file"}, "root": "/work"},
  {"why": "a home folder above the project is skipped too", "home": "/work", "markers": {"/work/.git": "dir"}, "root": null},
  {"why": "no marker up to the top", "markers": {}, "root": null},
  {"why": "the top folder is never one", "markers": {"/.git": "dir"}, "root": null}
]
// project_root cases: end

for (const c of PROJECT_ROOT_CASES) {
  test(`the mod finds the project root as project_root() does: ${c.why}`, { options: { folder: 'notes', plan: 'inbox' } }, async ($, on) => {
    // A relative folder that is no marker, so the round planted at the expected root marks nothing itself.
    const links: Record<string, string> = {}
    for (const [path, kind] of Object.entries(c.markers)) {
      if (kind === 'link') links[path] = '/work/elsewhere'
      if (kind === 'dangling') links[path] = '/work/missing'
    }
    const { w, after } = world(on, { env: { HOME: c.home ?? HOME, SIGNOFF_INBOX_HOME: SO }, cwd: c.from ?? `${ROOT}/src`, links })
    delete w.files[`${ROOT}/.git`]
    for (const [path, kind] of Object.entries(c.markers)) {
      // The kit's file table knows a folder, or a link's target, by what it holds; a dangling link holds nothing.
      if (kind !== 'dangling') w.files[kind === 'file' ? path : `${path}/HEAD`] = { text: '', mtimeMs: NOW }
    }
    if (c.root) w.files[`${c.root}/notes/${TOPIC}/round-03.json`] = { text: '{}', mtimeMs: NOW }
    await reviewing($, w, after)
    if (c.root) expect(w.plan?.after).toBe(3)
    else expect(w.plan && 'after' in w.plan).toBe(false)
  })
}

// No live inbox at the call: the mod starts one with `signoff inbox open --no-open`, once, and reads only its exit
// code. A started inbox takes the plan, and a toast says so; a start that fails leaves the call to Claude Code, and a
// toast says why. An inbox that lives with no project noted for the session starts nothing.
const STARTED_TOAST = 'Signoff: the inbox was not running, so the plan review started it. The plan waits for you there.'
const NOT_STARTED_TOAST = 'Signoff: the inbox did not start for this plan; run signoff inbox open in a terminal. Claude Code asks this time.'
const STARTED_ANSWER_TOAST = 'Signoff: the inbox was not running, so the plan review started it.'
const START =[SIGNOFF, 'inbox', 'open', '--no-open']
const opens = (w: World) => w.ran.filter(argv => argv[2] === 'open')
const deadLock = (w: World) => void (w.files[`${SO}/inbox.lock`] = { text: '', mtimeMs: NOW - 60_000 })
const NO_LIVE_INBOX = [
  { name: 'no inbox', world: { lock: false } },
  { name: 'a dead inbox', world: {}, before: deadLock },
]

for (const c of NO_LIVE_INBOX) {
  test(`no live inbox at the call (${c.name}): it is started once, the plan is taken over, and a toast says so`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on, c.world)
    w.openStarts = true
    await start($)
    c.before?.(w)
    expect(await exitPlan($)).toEqual({ deny: DENY })
    await after(1000)
    expect(opens(w)).toEqual([START])
    expect(w.spawns.map(s => [s.argv, s.input])).toEqual([[planArgv(), PLAN]])
    expect([w.plan, w.native, w.toasts]).toEqual([held('review'), [], [STARTED_TOAST]])
    // The start's stderr holds a start link: nothing the mod shows, logs, keeps or sends has it.
    expect(JSON.stringify([w.toasts, w.logs, w.submits, w.plan, w.spawns.map(s => [s.argv, s.input])])).not.toContain('127.0.0.1')
  })
}

// A plugin of a test is a module of its own: it tells the test the start's time limit through the log.
const startTimesOut = {
  name: 'starttimes',
  tier: 'prepend' as const,
  register(on: On) {
    on('process.run', async ($, e, next) => {
      if (e.argv[2] !== 'open') return next(e)
      $.ui.log(`test: open timeoutMs ${(e as { init?: { timeoutMs?: unknown } }).init?.timeoutMs}`, { to: 'debug' })
      return { deny: 'process.run: timed out' } // as a run past its timeoutMs rejects
    })
  },
}
type StartFailure = { name: string; world?: Parameters<typeof world>[1]; before?: (w: World) => void; plugins?: object[] }
const START_FAILURES: StartFailure[] = [
  { name: 'exit 1', before: w => void (w.openExit = 1) },
  { name: 'a run past its time', plugins: [startTimesOut] },
  { name: 'exit 0 with no live inbox after it', before: w => void (w.openStarts = false) },
]
for (const c of START_FAILURES) {
  test(`a start that fails (${c.name}): Claude Code's own path, a toast that says why, and no review`, { options: { plan: 'inbox' }, plugins: c.plugins ?? [] }, async ($, on) => {
    const { w, after } = world(on, c.world ?? { lock: false })
    w.openStarts = true
    c.before?.(w)
    await start($, { cwd: c.world?.cwd })
    expect(await exitPlan($)).toEqual(w.nativeAnswer)
    await after(1000)
    expect([w.native, w.spawns, w.plan, w.submits, w.toasts]).toEqual([[PLAN], [], null, [], [NOT_STARTED_TOAST]])
    if (!c.plugins) expect(opens(w)).toEqual([START])
    else expect(w.logs.filter(l => l.startsWith('test: open'))).toEqual(['test: open timeoutMs 5000']) // inside a 10 s hook budget
  })
}

test('a live inbox with no project for the session starts nothing and toasts nothing', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on, { cwd: '/else', links: { '/else': '/else' } })
  await start($, { cwd: '/else' })
  await after(5000)
  expect(await exitPlan($)).toEqual(w.nativeAnswer)
  await after(1000)
  expect([opens(w), w.toasts, w.spawns, w.native]).toEqual([[], [], [], [PLAN]])
})

type NoStart = { name: string; options?: Record<string, string>; world?: Parameters<typeof world>[1]; isArmed?: false; input?: Record<string, unknown> }
const NO_STARTS: NoStart[] = [
  { name: 'the setting off', options: { plan: 'off' } },
  { name: 'Windows', world: { lock: false, env: { HOME, OS: 'Windows_NT' } } },
  { name: 'a subagent', input: { plan: PLAN, agentId: 'agent-1' } },
  { name: 'not armed (claude -p, the SDK)', isArmed: false },
]
for (const c of NO_STARTS) {
  test(`no live inbox and ${c.name}: no start`, { options: c.options ?? { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on, c.world ?? { lock: false })
    w.openStarts = true
    if (c.isArmed !== false) await start($)
    await exitPlan($, c.input ?? { plan: PLAN })
    await after(1000)
    expect([opens(w), w.toasts, w.spawns]).toEqual([[], [], []])
  })
}

// The running child waits through the inbox's change (rounds.py's _wait), and the new inbox takes its round in from
// runs/: the call gets the open review's deny.
test('no live inbox with a review child of this load: it is started, and the call gets the open review deny', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.openStarts = true
  await reviewing($, w, after)
  deadLock(w)
  expect(await exitPlan($, { plan: OTHER_PLAN })).toEqual({ deny: OPEN })
  await after(1000)
  // The plan that waits is the older one: the toast says only that the inbox was started.
  expect([opens(w), w.toasts, w.spawns.length, w.plan, w.native]).toEqual([[START], [STARTED_ANSWER_TOAST], 1, held('review'), []])
})

test('no live inbox with a review kept with another text: it is started, and the call gets the open review deny with the short toast', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on, { lock: false })
  w.openStarts = true
  w.plan = held('review')
  await start($)
  await after(1000)
  expect(await exitPlan($, { plan: OTHER_PLAN })).toEqual({ deny: OPEN })
  await after(1000)
  expect(opens(w)).toEqual([START])
  expect(w.spawns.map(s => [s.argv, s.input])).toEqual([[planArgv('--resume'), PLAN]])
  expect([w.toasts, w.plan, w.native]).toEqual([[STARTED_ANSWER_TOAST], held('review'), []])
})

test('no live inbox with a review kept from an earlier load: it is started, and the review is started again', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on, { lock: false })
  w.openStarts = true
  w.plan = held('review')
  await start($)
  await after(1000)
  expect(w.spawns).toEqual([]) // the load's resume found no inbox: kept
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  expect(opens(w)).toEqual([START])
  expect(w.spawns.map(s => [s.argv, s.cwd, s.input])).toEqual([[planArgv('--resume'), `${ROOT}/src`, PLAN]])
  expect([w.toasts, w.plan, w.native]).toEqual([[STARTED_TOAST], held('review'), []])
})

/** No project of the session noted: no projects/ folder (a fresh home), or one with another project only. */
function unnoted(w: World, other?: string) {
  for (const path of Object.keys(w.files)) if (path.startsWith(`${SO}/projects/`)) delete w.files[path] // the kit's memory only
  if (other) w.files[`${SO}/projects/${'a'.repeat(16)}.json`] = { text: JSON.stringify({ schema: 1, id: 'a'.repeat(16), root: other, name: 'x' }), mtimeMs: NOW }
}

// The hooks note a project only while an inbox runs, so a fresh home has no projects/ folder: project_root()'s rule
// finds the session's project. The session is in src, the .git one level up: the review and its pass keep src.
test('a fresh home with no projects/ folder, in a subfolder of the project: started, taken over, then the approved text passes once', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on, { lock: false })
  unnoted(w)
  w.openStarts = true
  await start($)
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  expect([opens(w), w.toasts, w.plan]).toEqual([[START], [STARTED_TOAST], held('review')])
  expect(w.spawns.map(s => [s.argv, s.cwd])).toEqual([[planArgv(), `${ROOT}/src`]])
  await answerPlan(w, after, answered('approve'))
  await turn($)
  await after(1000)
  expect(w.submits.map(s => s.text)).toEqual([approvedText()])
  expect(await exitPlan($)).toEqual(w.nativeAnswer)
  expect(w.native).toEqual([PLAN])
  expect(await exitPlan($)).toEqual({ deny: DENY }) // used up: a new review
  expect([w.native, opens(w).length]).toEqual([[PLAN], 1])
})

test('a live inbox with no project noted for the session takes the plan over by the project rule, with no start', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  unnoted(w, '/elsewhere')
  w.openStarts = true
  await start($)
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  expect([opens(w), w.toasts, w.plan, w.spawns.map(s => s.cwd)]).toEqual([[], [], held('review'), [`${ROOT}/src`]])
})

// A listing that fails is no marker there, as project_root() takes an lstat that fails: the walk goes on up to the
// project's .git, and the review takes the plan in the session root.
test('a listing that fails once at the session folder: the project rule goes on up and the review takes the plan', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  unnoted(w)
  w.openStarts = true
  await start($)
  w.listFails.add(`${ROOT}/src`)
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  expect([w.listFails.size, opens(w), w.toasts, w.plan, w.spawns.map(s => s.cwd)]).toEqual([0, [], [], held('review'), [`${ROOT}/src`]])
})

// The look's session root fails once at the call (the look before it and the one after do not): the inbox lives,
// so nothing starts and no toast says it was not running.
test('a live inbox whose project look throws once at the call: Claude Code\'s own path, no start, no toast', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  unnoted(w)
  w.openStarts = true
  await start($)
  await after(1000)
  w.rootFails = 1
  expect(await exitPlan($)).toEqual(w.nativeAnswer)
  await after(1000)
  expect([w.rootFails, opens(w), w.toasts, w.spawns, w.plan, w.native]).toEqual([0, [], [], [], null, [PLAN]])
})

// The start's own project check passes; the look after the start throws once (armed by the start, so the check
// before it meets no failure): the start did not bring a review, and the toast says so.
test('a start that worked, then a project look that throws once in the look after it: Claude Code\'s own path and the did-not-start toast', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on, { lock: false })
  unnoted(w)
  w.openStarts = true
  w.onOpen = () => void (w.rootFails = 1)
  await start($)
  expect(await exitPlan($)).toEqual(w.nativeAnswer)
  await after(1000)
  expect([w.rootFails, opens(w), w.toasts, w.spawns, w.plan, w.native]).toEqual([0, [START], [NOT_STARTED_TOAST], [], null, [PLAN]])
})

test('a review kept from an earlier load is started again at the load by the project rule', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  unnoted(w, '/elsewhere')
  w.plan = held('review')
  await start($)
  await after(1000)
  expect(w.spawns.map(s => [s.argv, s.cwd])).toEqual([[planArgv('--resume'), `${ROOT}/src`]])
  expect([opens(w), w.toasts]).toEqual([[], []])
})

const NOT_REVIEWABLE = [
  { name: 'a folder that is no project', cwd: '/else', links: { '/else': '/else' } },
  { name: 'a session root with a control character', cwd: `${ROOT}/a\tb`, links: {} },
]
for (const c of NOT_REVIEWABLE) {
  test(`no live inbox in ${c.name}: no start, no toast, Claude Code's own path`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = world(on, { lock: false, cwd: c.cwd, links: c.links })
    w.openStarts = true
    await start($, { cwd: c.cwd })
    expect(await exitPlan($)).toEqual(w.nativeAnswer)
    await after(1000)
    expect([opens(w), w.toasts, w.spawns, w.plan, w.native]).toEqual([[], [], [], null, [PLAN]])
  })
}

test('a start when a revise answer waits: the deny for it, and a toast that says only that the inbox was started', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.drop = STOP
  w.openStarts = true
  await reviewing($, w, after)
  await answerPlan(w, after, answered('revise'))
  const toasts = [...w.toasts]
  deadLock(w)
  expect(await exitPlan($)).toEqual({ deny: REVISE_DENY })
  expect([opens(w), w.toasts]).toEqual([[START], [...toasts, STARTED_ANSWER_TOAST]])
  expect(STARTED_ANSWER_TOAST).not.toContain('waits')
})

test('a start when an answer of another source waits: the deny for it, and a toast that says only that the inbox was started', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.drop = STOP
  w.openStarts = true
  await reviewing($, w, after)
  await answerPlan(w, after, answered('approve', 'elsewhere'))
  const toasts = [...w.toasts]
  deadLock(w)
  expect(await exitPlan($)).toEqual({ deny: ANSWERED_DENY })
  expect([opens(w), w.toasts]).toEqual([[START], [...toasts, STARTED_ANSWER_TOAST]])
})

// The interrupt lands while the call asks `inbox home` (findHome), after the first check of the signal.
test('a call interrupted while it looks for the home starts nothing', { options: { plan: 'inbox' }, plugins: [interrupts] }, async ($, on) => {
  const { w, after } = world(on, { lock: false })
  w.openStarts = true
  await start($) // no inbox.lock: the load asks no home
  deadLock(w)
  let release = () => {}
  w.homeGate = new Promise(resolve => (release = resolve))
  const calling = exitPlan($)
  await after(1000)
  expect(await calling).toEqual({ deny: 'interrupted' })
  w.homeGate = undefined
  release()
  await after(1000)
  expect(w.ran.filter(argv => argv[2] === 'home')).toHaveLength(1)
  expect([opens(w), w.toasts, w.spawns, w.plan]).toEqual([[], [], [], null])
})

test('no live inbox after a failure with no server_id (off for the load): no start', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = world(on)
  w.openStarts = true
  await reviewing($, w, after)
  w.spawns[0]?.end('', 1)
  await after(1000)
  deadLock(w)
  await exitPlan($)
  await after(1000)
  expect([opens(w), w.toasts, w.spawns.length]).toEqual([[], [FAILED_TOAST], 1])
})

test('a call interrupted before the start starts nothing', { options: { plan: 'inbox' }, plugins: [interrupts] }, async ($, on) => {
  const { w, after } = world(on, { lock: false })
  w.openStarts = true
  await start($)
  let release = () => {}
  w.idGate = new Promise(resolve => (release = resolve))
  const calling = exitPlan($)
  await after(1000)
  expect(await calling).toEqual({ deny: 'interrupted' })
  w.idGate = undefined
  release()
  await after(1000)
  expect([opens(w), w.toasts, w.spawns, w.plan]).toEqual([[], [], [], null])
})

test('a call interrupted during the start: no second start, no review, no toast', { options: { plan: 'inbox' }, plugins: [interrupts] }, async ($, on) => {
  const { w, after } = world(on, { lock: false })
  w.openStarts = true
  await start($)
  let release = () => {}
  w.openGate = new Promise(resolve => (release = resolve))
  const calling = exitPlan($)
  await after(1000)
  expect(await calling).toEqual({ deny: 'interrupted' })
  w.openGate = undefined
  release()
  await after(1000)
  expect([opens(w), w.toasts, w.spawns, w.plan, w.submits]).toEqual([[START], [], [], null, []])
})

// As the other budget tests, in real time: the call's own clock stops in its start, and another call waiting on the
// queue behind it lapses meanwhile. A lapse seen after the start takes Claude Code's own path for this call: no state,
// no signoff plan, no toast that the plan waits. The late call goes on as a late call does today.
test('a hook budget lapse during the start: that call writes no review, starts no signoff plan and says nothing', { options: { plan: 'inbox' }, timeoutMs: 2 * BUDGET_MS }, async ($, on) => {
  const { w, after } = world(on, { lock: false })
  w.openStarts = true
  await start($)
  await after(1000)
  let releaseId = () => {}
  let release = () => {}
  w.idGate = new Promise(resolve => (releaseId = resolve))
  const starting = exitPlan($) // held 6 s at the id, then in its start until the lapse
  await real(100)
  const late = exitPlan($, { plan: OTHER_PLAN }) // waits on the queue alone, past its budget
  await real(5900)
  w.openGate = new Promise(resolve => (release = resolve))
  w.idGate = undefined
  releaseId()
  await lapse(() => w.native.length > 0)
  expect(w.native).toEqual([OTHER_PLAN])
  w.openGate = undefined
  release()
  expect(await starting).toEqual(w.nativeAnswer)
  await late.catch(() => undefined)
  await after(1000)
  expect(opens(w)).toEqual([START])
  expect(w.native).toEqual([OTHER_PLAN, PLAN])
  expect(w.toasts).not.toContain(STARTED_TOAST)
  expect(w.spawns.filter(s => s.input === PLAN)).toEqual([])
  expect(w.plan?.text).not.toBe(PLAN)
})

// A lapse before the start: as the .catch test, the first call is held 7 seconds at the read, then at the id until
// the call behind it lapses on the queue. Neither starts an inbox for a call Claude Code's own dialog may have
// answered already.
test('a lapse on the queue before the start: no inbox is started', { options: { plan: 'inbox' }, timeoutMs: 2 * BUDGET_MS }, async ($, on) => {
  const { w, after } = world(on, { lock: false })
  w.openStarts = true
  await start($)
  await after(1000)
  let releaseRead = () => {}
  let releaseId = () => {}
  w.planGetGate = new Promise(resolve => (releaseRead = resolve))
  w.idGate = new Promise(resolve => (releaseId = resolve))
  const first = exitPlan($)
  await real(100)
  const late = exitPlan($, { plan: OTHER_PLAN })
  await real(6900)
  w.planGetGate = undefined
  releaseRead()
  await lapse(() => w.native.length > 0)
  expect(w.native).toEqual([OTHER_PLAN])
  w.idGate = undefined
  releaseId()
  await Promise.all([first, late].map(call => call.catch(() => undefined)))
  await after(1000)
  expect([opens(w), w.toasts, w.spawns]).toEqual([[], [], []])
})

// Plan review on Windows (#145): the same take-over with the inbox's checked python, the home as the child's working
// folder and an absolute --folder under the noted project's root. Every Windows decision is a row here; none of
// them looks for a .git. The mod has not run on real Windows yet: these are the kit's simulated world.
const WIN_FOLDER = `${WIN_ROOT}\\.signoff`
const WIN_TOPIC = `${WIN_FOLDER}\\${TOPIC}`
const WIN_ANSWERS = `${WIN_TOPIC}\\round-01.answers.json`
const NOT_NOTED_TOAST = "Signoff: this session's project is not noted yet, so Claude Code asks. Run signoff inbox open, then send a message."
const winPlanArgv = (folder = WIN_FOLDER, ...more: string[]) => winArgv(PY, 'plan', '--topic', TOPIC, '--folder', folder, ...more)
const WIN_START = winArgv(PY, 'inbox', 'open', '--no-open')
const winOpens = (w: World) => w.ran.filter(argv => argv.includes('open'))
const winDead = (w: World) => void (w.files[`${WIN_HOME}/inbox.lock`] = { text: '', mtimeMs: NOW - 60_000 })
const winHeld = (phase: NonNullable<Plan>['phase']): NonNullable<Plan> => {
  const h = held(phase)
  return 'root' in h ? { ...h, root: WIN_CWD } : h
}

test('Plan review on Windows: a live inbox takes the plan over with the checked python, in the home, with an absolute --folder; Approve passes once', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = winWorld(on)
  await start($, { cwd: WIN_CWD })
  expect(await exitPlan($, { plan: `${PLAN}\r\n` })).toEqual({ deny: DENY })
  await after(1000)
  expect(w.spawns.map(s => [s.argv, s.cwd, s.input])).toEqual([[winPlanArgv(), WIN_HOME, PLAN]])
  expect(w.plan).toEqual(winHeld('review'))
  w.files[WIN_ANSWERS] = { text: answered('approve'), mtimeMs: NOW }
  w.spawns[0]?.end(`${WIN_ANSWERS}\r\n`) // Python's stdout on Windows ends a line with \r\n
  await after(1000)
  await turn($)
  await after(1000)
  expect(w.submits.map(s => s.text)).toEqual([approvedText(WIN_ANSWERS)])
  expect(await exitPlan($)).toEqual(w.nativeAnswer)
  expect(w.native).toEqual([PLAN])
  expect([w.toasts, gitLooks(w)]).toEqual([[], []])
})

// The answers path goes into the model's prompt and is read: on Windows only X:\…\<topic>\round-NN.answers.json.
const WIN_ANSWER_PATHS: { path: string; isGood?: true }[] = [
  { path: `${WIN_TOPIC}\\round-02.answers.json`, isGood: true },
  { path: `${WIN_TOPIC}\\round-0002.answers.json`, isGood: true },
  { path: `\\\\h\\s\\demo\\.signoff\\${TOPIC}\\round-02.answers.json` },
  { path: `\\\\?\\${WIN_TOPIC}\\round-02.answers.json` },
  { path: `\\\\.\\${WIN_TOPIC}\\round-02.answers.json` },
  { path: `C:\\a\\x:y\\${TOPIC}\\round-02.answers.json` },
  { path: `C:/a/.signoff/${TOPIC}/round-02.answers.json` },
  { path: `C:\\a\\.signoff/${TOPIC}\\round-02.answers.json` },
  { path: `/c/a/.signoff/${TOPIC}/round-02.answers.json` },
  { path: `${WIN_FOLDER}\\${OLD_TOPIC}\\round-02.answers.json` },
  { path: `${WIN_TOPIC}\\round-2.answers.json` },
  { path: `${WIN_FOLDER}\\..\\.signoff\\${TOPIC}\\round-02.answers.json` },
]
for (const c of WIN_ANSWER_PATHS) {
  for (const end of ['\n', '\r\n']) {
    test(`Plan review on Windows: the answers path ${JSON.stringify(c.path + end)} is ${c.isGood ? 'taken' : 'refused, and never read'}`, { options: { plan: 'inbox' } }, async ($, on) => {
      const { w, after } = winWorld(on)
      await start($, { cwd: WIN_CWD })
      expect(await exitPlan($)).toEqual({ deny: DENY })
      await after(1000)
      w.files[c.path] = { text: answered('approve'), mtimeMs: NOW }
      w.spawns[0]?.end(`${c.path}${end}`)
      await after(1000)
      await turn($)
      await after(1000)
      expect(w.submits.map(s => s.text)).toEqual([c.isGood ? approvedText(c.path) : DID_NOT_RUN])
      if (!c.isGood) expect([...w.reads, ...w.looked].filter(p => p.includes('round-'))).toEqual([])
    })
  }
}

type WinNoStart = { name: string; world?: WinWorld; isDead?: true; toast: string; before?: (w: World) => void }
const WIN_NO_STARTS: WinNoStart[] = [
  { name: 'a fresh install (no inbox.lock)', world: { lock: false }, toast: NOT_STARTED_TOAST },
  { name: 'a home from SIGNOFF_INBOX_HOME', world: { env: { ...WIN_ENV, SIGNOFF_INBOX_HOME: WIN_HOME } }, isDead: true, toast: NOT_STARTED_TOAST },
  { name: 'no python key', world: { python: null }, isDead: true, toast: NOT_STARTED_TOAST },
  { name: 'a refused key (a relative path)', world: { python: 'python.exe' }, isDead: true, toast: NOT_STARTED_TOAST },
  { name: 'a live-only key (outside the three folders) with the inbox down', world: { python: 'C:\\Python313\\python.exe' }, isDead: true, toast: NOT_STARTED_TOAST },
  { name: 'a startable key, the project not noted', isDead: true, toast: NOT_NOTED_TOAST, before: w => void delete w.files[`${WIN_HOME}/projects/${ID}.json`] },
]
for (const c of WIN_NO_STARTS) {
  test(`Plan review on Windows, no live inbox and ${c.name}: nothing starts, the dialog, and a toast`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = winWorld(on, c.world)
    if (c.isDead) winDead(w)
    c.before?.(w)
    w.openStarts = true
    await start($, { cwd: WIN_CWD })
    expect(await exitPlan($)).toEqual(w.nativeAnswer)
    await after(1000, { isAlive: false })
    expect([winOpens(w), w.spawns, w.toasts, w.native, w.plan]).toEqual([[], [], [c.toast], [PLAN], null])
    expect(gitLooks(w)).toEqual([])
    expect(c.toast.length).toBeLessThanOrEqual(120)
    expect(c.toast).not.toMatch(/[A-Za-z]:\\|\//)
  })
}

test('Plan review on Windows, no live inbox, a startable key and a noted project: the inbox is started through the checked python, in the home, and the plan is taken over', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = winWorld(on)
  winDead(w)
  w.openStarts = true
  await start($, { cwd: WIN_CWD })
  expect(await exitPlan($)).toEqual({ deny: DENY })
  await after(1000)
  expect(winOpens(w)).toEqual([WIN_START])
  expect(w.cwds[w.ran.indexOf(winOpens(w)[0] as string[])]).toBe(WIN_HOME)
  expect(w.spawns.map(s => [s.argv, s.cwd, s.input])).toEqual([[winPlanArgv(), WIN_HOME, PLAN]])
  expect([w.toasts, w.native, gitLooks(w)]).toEqual([[STARTED_TOAST], [], []])
})

// Each test is a fresh load of the mod: the second test is the reload, and says it again.
for (const name of ['a load', 'the next load']) {
  test(`Plan review on Windows, a live inbox and the project not noted (${name}): the dialog, and the toast once in that load`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = winWorld(on)
    delete w.files[`${WIN_HOME}/projects/${ID}.json`]
    await start($, { cwd: WIN_CWD })
    await after(5000)
    expect(await exitPlan($)).toEqual(w.nativeAnswer)
    expect(await exitPlan($)).toEqual(w.nativeAnswer)
    await after(1000)
    expect([winOpens(w), w.spawns, w.toasts, w.native]).toEqual([[], [], [NOT_NOTED_TOAST], [PLAN, PLAN]])
    expect(gitLooks(w)).toEqual([])
  })
}

test('Plan review on Windows, a live inbox whose project look throws at the call: the dialog and the not-noted toast', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = winWorld(on)
  await start($, { cwd: WIN_CWD })
  await after(5000)
  // A new note changes the folder's time, so the call lists it again, and that listing fails.
  w.files[`${WIN_HOME}/projects/${'b'.repeat(16)}.json`] = { text: JSON.stringify({ schema: 1, id: 'b'.repeat(16), root: 'D:\\b', name: 'b' }), mtimeMs: NOW + 10_000 }
  w.listFails.add(`${WIN_HOME}/projects`)
  expect(await exitPlan($)).toEqual(w.nativeAnswer)
  await after(1000)
  expect([winOpens(w), w.spawns, w.toasts, gitLooks(w)]).toEqual([[], [], [NOT_NOTED_TOAST], []])
})

test('Plan review on Windows, a live inbox and a noted project but no usable key at the call: the dialog, and no toast', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = winWorld(on)
  await start($, { cwd: WIN_CWD })
  await after(5000) // the look found the home
  delete w.files[PY] // that Python was removed since
  expect(await exitPlan($)).toEqual(w.nativeAnswer)
  await after(1000)
  expect([w.ran.filter(argv => argv.includes('plan')), w.spawns, w.toasts, w.plan, gitLooks(w)]).toEqual([[], [], [], null, []])
})

test('Plan review on Windows, a live inbox and no key this load (no home): the dialog, and no toast', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = winWorld(on, { python: null })
  await start($, { cwd: WIN_CWD })
  await after(5000)
  expect(await exitPlan($)).toEqual(w.nativeAnswer)
  await after(1000)
  expect([w.ran, w.spawns, w.toasts, gitLooks(w)]).toEqual([[], [], [], []])
})

for (const [name, real] of [
  ['a UNC share', '\\\\host\\share\\demo\\src'],
  ['a \\\\?\\ path', `\\\\?\\${WIN_CWD}`],
  ['a device path', `\\\\.\\${WIN_CWD}`],
] as const) {
  test(`Plan review on Windows, a session root that resolves to ${name}: the dialog, nothing starts, no toast`, { options: { plan: 'inbox' } }, async ($, on) => {
    const { w, after } = winWorld(on, { links: { [WIN_CWD]: real } })
    await start($, { cwd: WIN_CWD })
    await after(5000)
    expect(await exitPlan($)).toEqual(w.nativeAnswer)
    await after(1000)
    expect([winOpens(w), w.spawns, w.toasts, w.plan, gitLooks(w)]).toEqual([[], [], [], null, []])
  })
}

// The plan folder is looked at with $.fs.stat without resolve before the mod lists it: a link or junction anywhere
// below the root (or below the drive, for an absolute setting) is the dialog, and it is never listed or tested.
const WIN_LINKED: { name: string; folder?: string; link: string }[] = [
  { name: 'a .signoff link', link: WIN_FOLDER },
  { name: 'a topic folder link', link: WIN_TOPIC },
  { name: 'a junction in the middle of a two-segment folder setting', folder: '_bmad-output/decisions', link: `${WIN_ROOT}\\_bmad-output` },
  { name: 'a junction as the last segment of that setting', folder: '_bmad-output/decisions', link: `${WIN_ROOT}\\_bmad-output\\decisions` },
  { name: 'an absolute folder setting with a link in it', folder: 'D:\\data\\decisions', link: 'D:\\data' },
]
for (const c of WIN_LINKED) {
  test(`Plan review on Windows, ${c.name}: the dialog, and nothing under it is listed`, { options: { plan: 'inbox', ...(c.folder && { folder: c.folder }) } }, async ($, on) => {
    const { w, after } = winWorld(on, { links: { [c.link]: 'E:\\else' } })
    await start($, { cwd: WIN_CWD })
    await after(5000)
    expect(await exitPlan($)).toEqual(w.nativeAnswer)
    await after(1000)
    expect([w.spawns, w.toasts, w.plan, gitLooks(w)]).toEqual([[], [], null, []])
    const touched = [...w.existed, ...w.looked.filter(p => p.startsWith('list:')).map(p => p.slice(5)), ...w.reads]
    expect(touched.filter(p => p.startsWith(c.link))).toEqual([])
  })
}

for (const [folder, absolute] of [
  ['_bmad-output/decisions', `${WIN_ROOT}\\_bmad-output\\decisions`],
  ['D:\\decisions', 'D:\\decisions'],
  ['D:/decisions', 'D:\\decisions'],
] as const) {
  test(`Plan review on Windows: the folder setting ${JSON.stringify(folder)} goes as --folder ${JSON.stringify(absolute)}`, { options: { plan: 'inbox', folder } }, async ($, on) => {
    const { w, after } = winWorld(on)
    await start($, { cwd: WIN_CWD })
    expect(await exitPlan($)).toEqual({ deny: DENY })
    await after(1000)
    expect(w.spawns.map(s => [s.argv, s.cwd])).toEqual([[winPlanArgv(absolute), WIN_HOME]])
    expect(gitLooks(w)).toEqual([])
  })
}

// \x is under the current drive's root and C:x under that drive's current folder: neither is under the project.
for (const folder of ['\\decisions', 'C:decisions']) {
  test(`Plan review on Windows: the folder setting ${JSON.stringify(folder)} is refused: the dialog, no spawn, no listing`, { options: { plan: 'inbox', folder } }, async ($, on) => {
    const { w, after } = winWorld(on)
    await start($, { cwd: WIN_CWD })
    await after(5000)
    expect(await exitPlan($)).toEqual(w.nativeAnswer)
    await after(1000)
    const touched = [...w.existed, ...w.looked.filter(p => p.startsWith('list:')), ...w.reads].filter(p => p.includes('decisions'))
    expect([w.spawns, w.toasts, w.plan, touched, gitLooks(w)]).toEqual([[], [], null, [], []])
  })
}

test('Plan review on Windows: a load restarts a kept review with --resume through the checked python', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = winWorld(on)
  w.plan = winHeld('review')
  await start($, { cwd: WIN_CWD })
  await after(1000)
  expect(w.spawns.map(s => [s.argv, s.cwd, s.input])).toEqual([[winPlanArgv(WIN_FOLDER, '--resume'), WIN_HOME, PLAN]])
  expect(gitLooks(w)).toEqual([])
})

// A respawn whose key was refused meanwhile is a failed start: the did-not-run message and toast, no second child.
test('Plan review on Windows: a respawn with the key refused meanwhile is the did-not-run path', { options: { plan: 'inbox' } }, async ($, on) => {
  const { w, after } = winWorld(on)
  w.plan = { ...winHeld('review'), after: 1 }
  await start($, { cwd: WIN_CWD })
  await after(1000)
  expect(w.spawns).toHaveLength(1)
  delete w.files[PY]
  w.files[WIN_ANSWERS] = { text: answered('approve'), mtimeMs: NOW }
  w.spawns[0]?.end(`${WIN_ANSWERS}\r\n`) // round 1, not above the take-over's: an older review's, so it respawns
  await after(1000)
  await turn($)
  await after(1000)
  expect([w.spawns.length, w.submits.map(s => s.text), w.toasts]).toEqual([1, [DID_NOT_RUN], [FAILED_TOAST]])
})
