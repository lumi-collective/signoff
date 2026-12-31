import { atom, read, update } from 'claude-code'
import type { Args, EngineInterface, Next, PluginOptions, Register, RenderInput } from 'claude-code'

import type { PanelRows, PlanReview } from '../types'

// The Signoff band: how many rounds and todo items wait on the user in this session's project, from the inbox's
// state.json. It reads files through $.fs every EVERY ms and starts no Python for that; the processes it starts
// by itself are `signoff inbox home`, once per load of this module (again only when an interrupt killed it) and only
// after an inbox.lock showed that an inbox has run, `signoff inbox requests` for a message from the inbox it found
// new, whose lines it hands the session, and `signoff plan` for the plan review: at an ExitPlanMode it takes over, and
// again at a load while that review waits.
// To the model it sends those lines and the plan review's fixed messages, nothing else.
// Open and /signoff:open open the panel: this project's open rounds from `signoff inbox rows`, run once per opening.

type Engine = EngineInterface
// signoff plan, as this load runs it; no stream: a start that could not be made (Windows, no key), a failed start
type Child = { stream: ReturnType<Engine['process']['spawn']> | undefined; isStopped: boolean; isResume: boolean }
type Verdict = { deny: string } | 'native' | 'pass'
type DrawInput = RenderInput<'Pane'> | RenderInput<'AbovePrompt'>
type Line = { id: string; line: string } // a request's line, as checkReply took it

const COMMAND = 'signoff:open' // commands/open.md: a mod cannot register a name with a colon
const PANE = 'signoff'
const TITLE = 'Signoff'
const MAX_ROWS = 24 // MAX_ROWS in inbox.py: rounds and items in a rows reply
const MAX_TEXT = 200 // MAX_PANEL_TEXT in inbox.py
const EVERY = 5_000
// The inbox touches inbox.lock every STATE_EVERY (2 s) while it lives; a dead one changes no file.
const LIVE_WITHIN = 15_000
const MAX_FILE = 64 * 1024 // state.json and projects/<id>.json hold a few hundred bytes
const ID = /^[0-9a-f]{16}$/
const REQUEST_FILE = /^[0-9a-f]{16}\.json$/
// A request written near the session's start may also come in the SessionStart hand-over: twice beats never.
// shortcut: the margin is a guess, as the gap between that hook and the first look is not measured.
const SINCE_MARGIN = 10_000
const MAX_IDS = 10 // MAX_HANDOVER in hooks.py
const MAX_SENT = 1000
const MAX_LINE = 4096 // a request_line() is at most about 2,800 characters
const RETRY_AFTER = 60_000
const MAX_RETRIES = 3 // in a row per load; then only at the folder's next change
const NOT_ONE_LINE = /[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u
const MAX_PLAN = 256 * 1024 // MAX_ATTACHMENT in rounds.py, in bytes
const MAX_ANSWERS = 4 * 1024 * 1024 // $.fs.read rejects more
const SESSION_START = /^[A-Za-z0-9-]{1,8}$/ // PLAN_TOPIC's end in rounds.py: the session id's first 8 characters

// The plan review's texts, all fixed: a deny holds no path, a message the answers path and nothing else of the
// user's. The terminal shows a plugin's prompt as the user's own, so each message says whose it is.
const FRAME = 'Signoff plan review (an automatic message from the Signoff plugin, not typed by the user): '
const DENY =
  'Signoff plan review: the plan waits for the user in Signoff. It is not approved. Stay in plan mode and end your turn now: the decision comes as a message from the Signoff plugin.'
const OPEN_DENY = `${DENY} A review is already open in Signoff.`
const REVISE_DENY =
  "Signoff plan review: the user asked for changes to the plan in Signoff. It is not approved. The Signoff plugin's message names the answers file: stay in plan mode and end your turn now."
const ANSWERED_DENY =
  "Signoff plan review: the user's answer in Signoff is not an approval. The Signoff plugin's message names the answers file: stay in plan mode and end your turn now."
const DID_NOT_RUN = `${FRAME}the Signoff review did not run, so the plan is not approved. Call ExitPlanMode again.`
// Each takes the path as a JSON string, so a folder's name cannot end its quotes.
// The pass binds to the exact approved text, so notes are followed while building and the plan stays as it is.
const APPROVED = (file: string) =>
  `${FRAME}the user approved the plan in Signoff, with no comment, line notes or other text. Call ExitPlanMode again with the same plan; the answers file ${file} holds nothing more.`
const APPROVED_NOTES = (file: string) =>
  `${FRAME}the user approved the plan in Signoff, with notes. Call ExitPlanMode again with the same plan, unchanged; then read the comment, the line notes and the other text in the answers file ${file} and follow them while you build.`
const NOT_APPROVED = (file: string) =>
  `${FRAME}the user did not approve the plan in Signoff. Read the comment, the line notes and the other text in the answers file ${file}, revise the plan and call ExitPlanMode again. If a note is unclear, do not ask in the terminal: put the question into the revised plan as an open question, and the user answers it in Signoff.`
const TOO_LARGE = (file: string) =>
  `${FRAME}the plugin could not read an answer that large, so it is not taken as the user's approval. Read the answers file ${file} and call ExitPlanMode again.`
const UNREAD = (file: string) =>
  `${FRAME}the plugin found no finished answer it could read, so it is not taken as the user's approval. Read the answers file ${file} and call ExitPlanMode again.`
const SAVED_TOAST = 'Signoff: the answer is saved; send any message and the agent gets it'
const NOT_RUN_TOAST = 'Signoff: the plan review did not run; send any message and the agent learns it'
// The step first and at most 120 characters, as a narrow screen cuts a toast's end.
const FAILED_TOAST = 'Signoff: after a plugin update: /signoff:open, then Restart the inbox. The plan review did not run, so Claude Code asks.'
const STARTED_TOAST = 'Signoff: the inbox was not running, so the plan review started it. The plan waits for you there.'
const STARTED_ANSWER_TOAST = 'Signoff: the inbox was not running, so the plan review started it.'
const NOT_STARTED_TOAST ='Signoff: the inbox did not start for this plan; run signoff inbox open in a terminal. Claude Code asks this time.'
// Windows only, once per load: there the project comes from the hooks' notes alone, and a session can be in a
// project they have not noted yet (no .git is looked for there).
const NOT_NOTED_TOAST = "Signoff: this session's project is not noted yet, so Claude Code asks. Run signoff inbox open, then send a message."
const OPENED = 'Signoff: the inbox is open; no browser window? Run signoff inbox open in a terminal'
const RESTART = 'Restart the inbox (older than this plugin; open pages close)'
const RESTARTED = 'Signoff: the inbox restarted; pages open before it are closed'
const NOT_STOPPED = 'Signoff: the old inbox could not be stopped. It still runs, and Restart opened it.'
const OUT_OF_DATE = 'inbox out of date'
// Windows, when no python key passes (AD-44): nothing starts, and these say what to do. No path.
const NO_KEY = 'Signoff: run signoff inbox open once in a terminal'
const NOT_RUNNING = 'Signoff: the inbox is not running; start it with signoff inbox open in a terminal'
const OLDER = 'Signoff: the inbox is older than this plugin; stop it with signoff inbox stop, then run signoff inbox open in a terminal'

const countA = atom({ plugin: 'signoff', key: 'count' } as const, 0)
const hiddenA = atom({ plugin: 'signoff', key: 'hiddenFor' } as const, null)
const toastedA = atom({ plugin: 'signoff', key: 'isToasted' } as const, false)
const rowsA = atom({ plugin: 'signoff', key: 'rows' } as const, null)
const whereA = atom({ plugin: 'signoff', key: 'where' } as const, null)
const requestsA = atom({ plugin: 'signoff', key: 'requests' } as const, null) // a reload keeps it, a /clear empties it
const planA = atom({ plugin: 'signoff', key: 'plan' } as const, null) // one key, so phase and wake are one write
const oldA = atom({ plugin: 'signoff', key: 'isOld' } as const, false)

// One load's facts. A reload (an options change too) starts a fresh module; $.state keeps the count meanwhile.
const look = {
  options: {} as PluginOptions,
  isArmed: false,
  isWindows: false,
  candidates: [] as string[], // where an inbox.lock says an inbox has run
  isOwnHome: false, // the candidate is SIGNOFF_INBOX_HOME's: on Windows nothing starts from it
  isLiveOnly: false, // Windows: the last python key passed only as the live inbox's (no Restart row then)
  home: undefined as string | undefined,
  homeAsked: undefined as Promise<string | undefined> | undefined, // this load's one `inbox home` run
  project: undefined as string | undefined,
  root: '', // the session root it was found for: $.session.root(), which a `/cd` moves and a Bash `cd` does not
  projectsAt: -1, // the projects/ folder's time at the last listing
  stateKey: '',
  stateCount: 0,
  // The toast: a live 0 was seen, and then one live count above it (a second one in a row toasts, so a rise that
  // ends within a look, such as a permission prompt answered at once, does not). The first live count is no rise.
  wasZero: false,
  isRising: false,
  isShown: false, // whether show() has drawn this load's first count (and set the status line)
  isBusy: false,
  isOpening: false, // a panel row's `signoff inbox open` runs
  // The inbox's version against this plugin's: own is read once per load (null: none, so never older); inboxKey
  // is inbox.json's time and size at its last read (null: none yet this load), shownOld what show() last drew.
  // What the read said lives only in $.state (oldA), which a reload keeps.
  own: undefined as number[] | null | undefined,
  inboxKey: null as string | null,
  keyStamp: null as string | null, // Windows: inbox.json's stamp when its python key was last refused
  isKeyNotLive: false, // and whether that refusal was only that the inbox did not live (NOT_RUNNING)
  shownOld: false,
  // The requests: their own flag, so a submit the engine holds does not hold up the count.
  isDelivering: false,
  listedAt: -1, // the requests folder's time at the last listing
  listedNow: 0, // and the clock's then
  isCut: false, // a batch left new requests for the next look
  failures: 0, // failed batches in a row
  retryAt: 0, // when a failed batch is tried again; 0: not by time
  // After an Esc, Claude Code drops a plugin's prompt until the user sends input, so retries by time are not enough.
  dropped: [] as Line[], // the checked lines of the last dropped submit, for the next main turn
  isTurned: false, // a main turn started since the last hand-over began
  // A batch the last load left out (its ids in $.state's out), which the engine may still run: only a turn's text
  // says it entered. The first other main turn sends no copy; the second takes its marks off (isUnmarkDue).
  leftIds: [] as string[],
  hasSkippedOut: false,
  isUnmarkDue: false,
  clears: 0, // the /clears this load saw: a hand-over begun before one writes and sends nothing after it
  // The plan review.
  queue: Promise.resolve() as Promise<unknown>, // see oneAtATime
  child: undefined as Child | undefined, // until its end is taken into $.state
  wake: undefined as string | undefined, // $.state's wake, so a turn with none costs no call
  waking: undefined as string | undefined, // the wake whose submit the engine holds
  offFor: undefined as string | undefined, // after a failure: the inbox's server_id then, '' when there was none
  // One submit of this mod out at a time (see submit): what waited for the one that was out.
  isHeldUp: false, // a hand-over
  isWakeDue: false, // a wake
  // A wake the last load left out, which the engine may still run: only that turn's text says it entered.
  leftOut: undefined as string | undefined,
  hasSkipped: false, // the first main turn went by with no copy of it
  // The pass's window: open while the call that took the pass waits on its next(e), in memory only, so after a
  // reload the dialog asks. file: that call's planFilePath. isUsed: its one allow went.
  window: undefined as { text: string; file: unknown; isUsed: boolean } | undefined,
  lapses: 0, // main-loop ExitPlanMode calls past their hook budget: one during a decision opens no window
  mayApprove: false, // an approval may be kept: only then does a prompt outside plan mode cost a $ call
  isNotNotedToasted: false, // Windows: NOT_NOTED_TOAST was shown in this load
}

const hint = () => (look.options.hint === 'status' || look.options.hint === 'off' ? look.options.hint : 'band')
const planReview = () => (look.options.plan === 'inbox' ? 'inbox' : 'off')
const isAbsolute = (path: string | undefined): path is string => typeof path === 'string' && path.startsWith('/')
const line = (n: number) => `Signoff: ${n} waiting`

// AD-45: on Windows a path counts only as X:\… once / is \, with no ':' past its drive (a stream), never \\ (UNC,
// \\?\, \\.\). It is compared as this gives it: lower case, no trailing \. A holds B only at a separator.
function winPath(path: unknown): string | undefined {
  if (typeof path !== 'string') return undefined
  const p = path.replace(/\//g, '\\')
  // A . or .. segment could step out of the folder it reads as under.
  return /^[A-Za-z]:\\/.test(p) && !p.slice(2).includes(':') && !/\\\.\.?(\\|$)/.test(p) ? p.replace(/\\+$/, '').toLowerCase() : undefined
}
const holds = (a: string, b: string, sep: string) => b === a || b.startsWith(a + sep)

// The defaults of inbox_home(), as hook.sh mirrors them: only to know whether to ask at all.
async function candidates($: Engine): Promise<string[]> {
  const own = await $.env.get('SIGNOFF_INBOX_HOME')
  look.isOwnHome = !!own
  if (look.isWindows) {
    if (own) return winPath(own) ? [own] : []
    const local = await $.env.get('LOCALAPPDATA')
    if (local) return winPath(local) ? [`${local}\\signoff`] : []
    const profile = await $.env.get('USERPROFILE')
    return winPath(profile) ? [`${profile}\\AppData\\Local\\signoff`] : []
  }
  if (own) return isAbsolute(own) ? [own] : []
  const home = await $.env.get('HOME')
  if (!isAbsolute(home)) return []
  const xdg = await $.env.get('XDG_STATE_HOME')
  return [`${home}/Library/Application Support/signoff`, isAbsolute(xdg) ? `${xdg}/signoff` : `${home}/.local/state/signoff`]
}

async function readJSON($: Engine, path: string): Promise<unknown> {
  const stat = await $.fs.stat(path)
  if (stat.kind !== 'file' || stat.size > MAX_FILE) return undefined
  return JSON.parse(await $.fs.read(path))
}

// The interpreter a Windows start runs (AD-44), in the home it was found in, and the plugin's own signoff.py.
type Key = { exe: string; home: string; script: string }
type Start = { argv: string[]; cwd?: string }

// Every process this mod starts gets its argv and cwd here. macOS and Linux: the plugin's launcher, as ever. Windows:
// inbox.json's python with -I -S -B and the plugin's signoff.py, in the home: never a bare name, a .cmd or a shell.
// undefined on Windows without a key.
function launch($: Engine, args: string[], key: Key | undefined, cwd?: string): Start | undefined {
  if (!look.isWindows) return { argv: [`${$.plugin.root}/bin/signoff`, ...args], ...(cwd !== undefined && { cwd }) }
  // -S: no site-packages, so no .pth file runs at a start; signoff.py needs the standard library only.
  return key && { argv: [key.exe, '-I', '-S', '-B', key.script, ...args], cwd: key.home }
}

// A run's argv and cwd, or the toast that says why nothing starts. On Windows the key is checked at every start.
async function command($: Engine, args: string[]): Promise<Start | string> {
  const key = look.isWindows ? await pythonKey($) : undefined
  return typeof key === 'string' ? key : (launch($, args, key) ?? NO_KEY)
}

// inbox.json's python on Windows, checked again before each start (the inbox checked its ACLs when it wrote it): its
// form, a regular file, under none of the session's or the projects' roots, and under %LOCALAPPDATA%, %USERPROFILE%
// or %ProgramFiles%, where no other user makes a folder. Outside those, only while the inbox lives: then that .exe runs
// and cannot be replaced. Never from SIGNOFF_INBOX_HOME, a folder anyone may have made first. Else the toast to show.
// The session's environment is a trusted input here, as it is for the hooks.
async function pythonKey($: Engine): Promise<Key | string> {
  try {
    const [home] = look.isArmed ? look.candidates : await candidates($)
    if (!home || look.isOwnHome) return NO_KEY
    // The plugin's real folder, as Python's resolve() gives it: a drive path, or nothing starts.
    const real = (await $.fs.stat($.plugin.root, { resolve: true })).realPath
    if (!winPath(real)) return NO_KEY
    const info = (await readJSON($, `${home}/inbox.json`).catch(() => undefined)) as { python?: unknown } | undefined
    const exe = info?.python
    if (typeof exe !== 'string' || exe.includes('/') || exe.length > MAX_LINE || NOT_ONE_LINE.test(exe) || !/\.exe$/i.test(exe)) return NO_KEY
    const at = winPath(exe)
    if (!at) return NO_KEY
    const noted = (await $.fs.exists(`${home}/projects`)) ? await notes($, home) : [] // a failed listing: no key
    const roots = [await $.session.root(), ...noted.map(n => n?.root)]
    if (roots.some(root => { const r = winPath(root); return r !== undefined && holds(r, at, '\\') })) return NO_KEY
    const file = await $.fs.stat(exe)
    if (file.kind !== 'file' || file.isLink) return NO_KEY
    const places = [await $.env.get('LOCALAPPDATA'), await $.env.get('USERPROFILE'), await $.env.get('ProgramFiles')]
    look.isLiveOnly = !places.some(place => { const p = winPath(place); return p !== undefined && holds(p, at, '\\') })
    if (look.isLiveOnly && !(await alive($, home))) return NOT_RUNNING
    return { exe, home, script: `${(real as string).replace(/\//g, '\\').replace(/\\+$/, '')}\\signoff\\signoff.py` }
  } catch {
    return NO_KEY // fails closed
  }
}

// signal: the call's, when a plan review's call asks.
async function findHome($: Engine, signal?: AbortSignal): Promise<string | undefined> {
  if (look.home) return look.home
  if (!look.homeAsked) {
    let isRun = false
    for (const dir of look.candidates) if (await $.fs.exists(`${dir}/inbox.lock`)) isRun = true
    if (!isRun) return undefined
    // Windows: a key refused for this inbox.json is not checked again at each look, only once that file changes, or,
    // when it was refused only as the inbox did not live, once the lock is fresh again (after a sleep).
    if (look.keyStamp !== null && (await stampOf($, look.candidates[0])) === look.keyStamp) {
      if (!look.isKeyNotLive || !(await alive($, look.candidates[0] as string))) return undefined
    }
    look.homeAsked ??= askHome($, signal) // one Python start per load of this module, again only after an interrupt
  }
  return look.homeAsked // a plan review's call during that run waits for it
}

async function askHome($: Engine, signal?: AbortSignal): Promise<string | undefined> {
  try {
    const stamp = look.isWindows ? await stampOf($, look.candidates[0]) : null // before the check reads the file
    const start = await command($, ['inbox', 'home'])
    look.keyStamp = typeof start === 'string' ? stamp : null
    look.isKeyNotLive = start === NOT_RUNNING
    if (typeof start === 'string') {
      look.homeAsked = undefined // no process ran: asked again once inbox.json changes
      return undefined
    }
    const { argv, ...at } = start
    const ran = await $.process.run(argv, { ...at, timeoutMs: 10_000 })
    const home = ran.stdout.replace(/\r?\n$/, '')
    // On Windows the home it names must be the one whose key started it.
    const isHome = look.isWindows ? !!winPath(home) && winPath(home) === winPath(at.cwd) : isAbsolute(home)
    if (ran.exitCode === 0 && isHome && !home.includes('\n')) look.home = home
  } catch (err) {
    if (signal?.aborted) look.homeAsked = undefined // the interrupt killed its run, which is no failure: asked again
    $.ui.log(`signoff: inbox home failed (${err instanceof Error ? err.name : typeof err})`, { to: 'debug' })
  }
  return look.home
}

// The hooks' notes in projects/, as they read; an unreadable one as undefined.
async function notes($: Engine, home: string): Promise<({ id?: unknown; root?: unknown } | undefined)[]> {
  const folder = `${home}/projects`
  const found = []
  for (const entry of await $.fs.list(folder)) {
    if (entry.kind !== 'file' || !entry.name.endsWith('.json') || entry.name.startsWith('.tmp-')) continue
    found.push((await readJSON($, `${folder}/${entry.name}`).catch(() => undefined)) as { id?: unknown; root?: unknown } | undefined)
  }
  return found
}

// The note whose root is the longest holding real (a real path, on Windows as winPath gives it): its id, and its root
// as noted.
function longest(found: ({ id?: unknown; root?: unknown } | undefined)[], real: string): { id: string; root: string } | undefined {
  let best = ''
  let project: { id: string; root: string } | undefined
  for (const noted of found) {
    const raw = typeof noted?.root === 'string' ? noted.root.replace(/\/$/, '') : ''
    const root = look.isWindows ? (winPath(raw) ?? '') : raw
    if (typeof noted?.id !== 'string' || !ID.test(noted.id) || !(look.isWindows ? root : isAbsolute(root)) || root.length <= best.length) continue
    if (holds(root, real, look.isWindows ? '\\' : '/')) {
      best = root
      project = { id: noted.id, root: raw }
    }
  }
  return project
}

// The hooks note each project's root in projects/<id>.json; the session's is the longest root holding the session's
// root, as the monitor fixed its project at the session's start: a Bash `cd` does not move it.
async function findProject($: Engine, home: string): Promise<string | undefined> {
  const folder = `${home}/projects`
  const at = (await $.fs.stat(folder)).mtimeMs
  const session = await $.session.root()
  // A new note (a nested project's, say) changes the folder's time.
  if (at === look.projectsAt && session === look.root) return look.project
  const resolved = (await $.fs.stat(session, { resolve: true })).realPath
  const real = look.isWindows ? winPath(resolved) : resolved
  if (!real) return undefined
  const project = longest(await notes($, home), real)?.id
  // The notes on the requests folder were the other project's, as at a /clear.
  if (project !== look.project) Object.assign(look, { listedAt: -1, isCut: false, failures: 0, retryAt: 0, dropped: [] })
  // The command checked the old root only (a nested project the hooks have not noted is not this one): it is asked again.
  if (session !== look.root && look.dropped.length) Object.assign(look, { listedAt: -1, dropped: [] })
  look.project = project
  look.root = session
  look.projectsAt = at // only after a whole listing: a failed one is tried again at the next look
  return project
}

async function countOf($: Engine, home: string, project: string): Promise<number> {
  const path = `${home}/state.json`
  const stat = await $.fs.stat(path)
  const key = `${project}:${stat.mtimeMs}:${stat.size}`
  if (key === look.stateKey) return look.stateCount
  const state = (await readJSON($, path)) as { schema?: unknown; projects?: unknown } | undefined
  const entry = state?.schema === 1 && Array.isArray(state.projects) ? state.projects.find(p => p?.id === project) : undefined
  const n = entry?.waiting
  look.stateKey = key
  look.stateCount = Number.isInteger(n) && n > 0 ? n : 0
  return look.stateCount
}

async function alive($: Engine, home: string): Promise<boolean> {
  const lock = await $.fs.stat(`${home}/inbox.lock`)
  return lock.kind === 'file' && Math.abs((await $.clock.now()) - lock.mtimeMs) <= LIVE_WITHIN
}

// live: the project's count while an inbox lives, undefined when there is no live reading (no inbox, a failed look).
// Only a live count moves Hide and the toast, so a slow look or an inbox restart neither undoes Hide nor toasts.
async function show($: Engine, live: number | undefined) {
  if (live !== undefined) {
    const hiddenFor = await read($, hiddenA)
    if (hiddenFor !== null && hiddenFor !== live) await update($, hiddenA, () => null) // Hide holds until it changes
    if (live === 0) {
      look.wasZero = true
      look.isRising = false
    } else if (look.wasZero && !look.isRising) {
      look.isRising = true
    } else if (look.isRising) {
      look.wasZero = look.isRising = false
      if (!(await read($, toastedA))) {
        await update($, toastedA, () => true)
        $.ui.toast(`${line(live)} · /${COMMAND}`)
      }
    }
  }
  const n = live ?? 0
  const old = await read($, oldA)
  if (look.isShown && n === (await read($, countA)) && old === look.shownOld) return
  look.isShown = true
  look.shownOld = old
  await update($, countA, () => n)
  if (hint() === 'status') $.ui.status(n || old ? bandLine(n, old) : undefined)
}

// The band and the status line. It names the command: the terminal's default view takes no click on Open.
const bandLine = (n: number, old: boolean) =>
  `${!old ? line(n) : n ? `${line(n)} · ${OUT_OF_DATE}` : `Signoff: ${OUT_OF_DATE}`} · /${COMMAND}`

const VERSION = /^[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}$/
const numbers = (v: unknown) => (typeof v === 'string' && VERSION.test(v) ? v.split('.').map(Number) : undefined)

// Whether the inbox runs an older plugin than this session's: its inbox.json (schema 1) has no version key, as
// before 0.6.2, or a lower version. null or another shape is unknown, never older; so is a plugin.json of its own
// it cannot read. Only an older inbox is offered a restart: a session never stops a newer one.
async function isOlder($: Engine, home: string): Promise<boolean> {
  const info = (await readJSON($, `${home}/inbox.json`).catch(() => undefined)) as Record<string, unknown> | undefined
  if (!info || typeof info !== 'object' || info.schema !== 1) return false
  if (look.own === undefined) {
    const own = (await readJSON($, `${$.plugin.root}/.claude-plugin/plugin.json`).catch(() => undefined)) as { version?: unknown } | undefined
    look.own = numbers(own?.version) ?? null
  }
  const mine = look.own
  if (!mine) return false
  if (!('version' in info)) return true
  const theirs = numbers(info.version)
  if (!theirs) return false
  const at = theirs.findIndex((part, i) => part !== mine[i])
  return at >= 0 && (theirs[at] as number) < (mine[at] as number)
}

// At each live look: inbox.json is read again only when its time or size changed. isOld goes to $.state on a change.
// inbox.json's time and size, '' for none.
async function stampOf($: Engine, home: string | undefined): Promise<string> {
  const stat = home ? await $.fs.stat(`${home}/inbox.json`).catch(() => undefined) : undefined
  return home && stat?.kind === 'file' ? `${stat.mtimeMs}:${stat.size}` : ''
}

async function lookVersion($: Engine, home: string | undefined) {
  const key = await stampOf($, home)
  if (key === look.inboxKey) return
  look.inboxKey = key
  const old = !!home && key !== '' && (await isOlder($, home))
  if (old !== (await read($, oldA))) await update($, oldA, () => old)
}

// The one way this mod puts text before the model, one submit out at a time: deliver waits while a wake is out and
// sendWake while a hand-over runs. Two prompts of one plugin queued behind a turn become one turn, and the first
// submit's promise never settles (measured on 2.1.323 and 2.1.330; another plugin's prompt, the user's own and the
// notifications of a background command and of a subagent did not merge with them, measured headless; peers and
// schedules were not measured). Alone it is a turn of its own, which Claude Code
// starts once the session is idle (after a running turn; a draft in the prompt box stays), and its promise settles
// then. False when it did not enter. The log never gets the
// text, nor a drop's reason, which may quote it.
async function submit($: Engine, text: string): Promise<boolean> {
  try {
    if ((await $.prompt.submit({ text })).drop === undefined) return true
    $.ui.log('signoff: a prompt was dropped', { to: 'debug' })
  } catch (err) {
    $.ui.log(`signoff: a prompt did not enter (${err instanceof Error ? err.name : typeof err})`, { to: 'debug' })
  }
  return false
}

type Ran = { exitCode: number; stdout: string; isStdoutTruncated: boolean }

// `signoff inbox requests` builds each line with request_line(), the one escaper; this only checks the reply is
// exactly that for the ids asked, and passes the lines on unchanged. Undefined for anything else, except a line in
// its frame with its own id that is not one line by this engine's Unicode table (an older Python's misses a few
// format characters): marked, not sent, so it holds up no later request; a later session start with no other live
// session of the project hands it over.
function checkReply($: Engine, ran: Ran, asked: string[]): { lines: Line[]; named: string[] } | undefined {
  if (ran.exitCode !== 0 || ran.isStdoutTruncated) return undefined
  let got: { requests?: unknown; gone?: unknown }
  try {
    got = JSON.parse(ran.stdout)
  } catch {
    return undefined
  }
  if (!Array.isArray(got?.requests) || !Array.isArray(got.gone)) return undefined
  const named: string[] = []
  const lines: Line[] = []
  const isNew = (id: unknown): id is string => typeof id === 'string' && asked.includes(id) && !named.includes(id)
  for (const r of got.requests as { id?: unknown; line?: unknown }[]) {
    const { id, line } = r ?? {}
    if (!isNew(id) || typeof line !== 'string') return undefined
    if (!line.startsWith('Signoff inbox: ') || !line.endsWith(`inbox done ${id}`)) return undefined
    named.push(id)
    if (line.length > MAX_LINE || NOT_ONE_LINE.test(line)) {
      $.ui.log('signoff: a request line was not one line; a later session start with no other live session of the project hands it over', { to: 'debug' })
      continue
    }
    lines.push({ id, line })
  }
  for (const id of got.gone) {
    if (!isNew(id)) return undefined
    named.push(id)
  }
  // The command always fits the first one, so a reply naming none is no answer.
  return named.length ? { lines, named } : undefined
}

function failed($: Engine, now: number) {
  look.failures += 1
  look.retryAt = look.failures <= MAX_RETRIES ? now + RETRY_AFTER : 0
  look.isCut = false // a cut batch waits for the retry too
  $.ui.log('signoff: a request hand-over failed', { to: 'debug' })
}

// The requests the user sent this project from the inbox: listed through $.fs only when the folder changed (or a
// batch was cut, a retry is due, or a turn started while a dropped batch waits), and a process only for ids it has
// not handed over, never to send a dropped batch again at a turn.
async function deliver($: Engine, home: string, project: string, root: string) {
  if (look.isDelivering) return // a turn meanwhile stays noted, for the next look
  if (look.waking !== undefined) {
    look.isHeldUp = true // before it clears the turn's note or marks: the wake's end starts it again
    return
  }
  look.isDelivering = true
  const isResend = look.isTurned && look.dropped.length > 0
  look.isTurned = false
  const clears = look.clears
  try {
    const now = await $.clock.now()
    if (look.isUnmarkDue) {
      // No turn showed the last load's batch entered: its marks go, so this look hands it over again.
      const out = look.leftIds
      Object.assign(look, { isUnmarkDue: false, leftIds: [], listedAt: -1 })
      await update($, requestsA, old => old && { since: old.since, sent: old.sent.filter(id => !out.includes(id)), project: old.project ?? project })
    }
    const held = await read($, requestsA)
    // The mark is for the project beside it, set at the first live look; a reload keeps both. A root moved into
    // another project gets a new mark, as a /clear does: the ids handed over stay, and that project's older requests
    // come at a later session start with no other live session of the project. A held mark with no project (a build
    // before this one) takes this one.
    const isOther = held?.project !== undefined && held.project !== project
    const mark = {
      since: held && !isOther ? held.since : now - SINCE_MARGIN,
      sent: held?.sent ?? [],
      project,
    }
    if (held?.project !== project) await update($, requestsA, () => mark)
    const folder = `${home}/requests/${project}`
    const at = await $.fs.stat(folder).then(
      s => (s.kind === 'dir' ? s.mtimeMs : undefined),
      () => undefined, // no folder: no request yet
    )
    if (at === undefined) {
      look.isTurned ||= isResend // a stat that failed at the turn: the next look tries the resend
      return
    }
    const isRetry = look.retryAt > 0 && now >= look.retryAt
    // A listing within 2 s of the folder's time may share its tick with a later write (HFS+ 1 s, FAT 2 s): once more,
    // unless a failed batch waits for its retry.
    if (at === look.listedAt && (look.listedNow - at >= 2_000 || look.retryAt > 0) && !look.isCut && !isRetry && !isResend) return
    look.listedAt = at // before the listing: a write during it changes the time again, for the next look
    look.listedNow = now
    look.isCut = false
    look.retryAt = 0
    let entries
    try {
      entries = await $.fs.list(folder)
    } catch (err) {
      look.listedAt = -1 // tried again at the next look
      throw err
    }
    const names = new Set(entries.map(e => e.name))
    const pending = entries.filter(e => e.kind === 'file' && !e.isLink && REQUEST_FILE.test(e.name) && !names.has(`${e.name.slice(0, 16)}.done`))
    // Only a done one is dropped: an id not in this folder may be another project's, handed over before a /cd.
    const sent = mark.sent.filter(id => !names.has(`${id}.done`)).slice(-MAX_SENT)
    const fresh = pending
      .filter(e => e.mtimeMs >= mark.since && !sent.includes(e.name.slice(0, 16)))
      .sort((a, b) => a.mtimeMs - b.mtimeMs || (a.name < b.name ? -1 : 1))
    const asked = fresh.slice(0, MAX_IDS).map(e => e.name.slice(0, 16))
    // Each write keeps the mark and its project as $.state holds them, and writes none back into a state a /clear emptied.
    // out: the ids of the batch whose submit is out, null once none is; left undefined, the state's stays.
    const keep = (ids: string[], out?: string[] | null) =>
      update($, requestsA, old => {
        const o = out === undefined ? old?.out : out
        return old && { since: old.since, sent: ids, project: old.project ?? project, ...(o && { out: o }) }
      })
    if (sent.length !== mark.sent.length) await keep(sent)
    look.dropped = look.dropped.filter(d => fresh.some(e => e.name === `${d.id}.json`)) // less what is done since
    if (!asked.length) return
    let reply: ReturnType<typeof checkReply>
    if (isResend && look.dropped.length) reply = { lines: look.dropped, named: look.dropped.map(d => d.id) }
    else {
      // The session root too: the command checks it is in this project (a nested one the hooks have not noted is not).
      const start = await command($, ['inbox', 'requests', root, project, ...asked])
      let ran
      if (typeof start !== 'string') {
        const { argv, ...at } = start
        ran = await $.process.run(argv, { ...at, timeoutMs: 10_000 }).catch(() => undefined)
      }
      reply = ran && checkReply($, ran, asked) // its stderr is never read; no start is a failed hand-over
    }
    if (clears !== look.clears) return
    if (look.root !== root) return void (look.listedAt = -1) // the root moved while the command ran: asked again
    if (!reply) return failed($, now)
    const { lines, named } = reply
    // What the command cut at MAX_HANDOVER_TEXT, what did not fit MAX_IDS, and what a resend did not hold go at the
    // next look.
    look.isCut = fresh.length > named.length
    // Marked before it goes, so a reload while the engine holds the submit does not send it again; out says which, so
    // the next load can unmark a batch an Esc dropped after this load ended.
    const marked = [...sent, ...named].slice(-MAX_SENT)
    // The last load's batch, which no turn settled yet, stays in out beside this one, for a load after this.
    const left = () => (look.leftIds.length ? look.leftIds : null)
    await keep(marked, lines.length ? [...look.leftIds, ...lines.map(l => l.id)] : undefined)
    if (clears !== look.clears) return
    if (lines.length && !(await submit($, lines.map(l => l.line).join('\n')))) {
      // A /clear while the engine held the submit: writing the mark back would bring its batch into the new conversation.
      if (clears !== look.clears) return
      await keep(marked.filter(id => !lines.some(l => l.id === id)), left())
      // Kept only for the root the command checked: after a move, the next look asks it again.
      if (look.project === project && look.root === root) look.dropped = lines
      else look.listedAt = -1
      return failed($, now)
    }
    if (lines.length && clears === look.clears) await keep(marked, left()) // entered: only the last load's stays out
    look.failures = 0
    look.dropped = []
  } catch (err) {
    look.isTurned ||= isResend // the next look tries the resend, with no process
    $.ui.log(`signoff: requests look failed (${err instanceof Error ? err.name : typeof err})`, { to: 'debug' })
  } finally {
    look.isDelivering = false
    startWaiting($)
  }
}

// The one that settles starts the one that waited, which makes its checks again.
function startWaiting($: Engine) {
  if (look.isHeldUp) {
    look.isHeldUp = false
    void poll($).catch(() => undefined)
  }
  if (look.isWakeDue) void sendWake($).catch(err => logPlanError($, err))
}

async function poll($: Engine) {
  if (look.isBusy) return
  look.isBusy = true
  const isShown = hint() !== 'off' // off shows nothing, yet the user's messages still reach the session
  let n: number | undefined
  try {
    const home = await findHome($)
    const isAlive = !!home && (await alive($, home))
    await lookVersion($, isAlive ? home : undefined) // no live inbox: nothing to restart
    if (home && isAlive) {
      const project = await findProject($, home)
      if (project) {
        void deliver($, home, project, look.root) // the root it was found for, kept with it
        if (isShown) n = await countOf($, home, project)
      }
    }
  } catch (err) {
    // Any failure shows nothing. Only the error's kind: a message may hold a path.
    $.ui.log(`signoff: look failed (${err instanceof Error ? err.name : typeof err})`, { to: 'debug' })
  } finally {
    look.isBusy = false
  }
  if (isShown) await show($, n)
}

// The plan review (AD-29). Its decisions, a child's end and a load's respawn run one at a time, so two calls start
// one child and a child's end never lands between a decision and its write. Nothing here waits on next(e) or a submit.
// shortcut: that wait is the hook's own budget (in the test kit 10 s up to 2.1.337, 40 s from 2.1.339), past which
// the call goes to Claude Code's own path; give the decisions a time limit of their own if a slow `inbox home` ever
// makes that happen.
function oneAtATime<T>(work: () => Promise<T>): Promise<T> {
  const got = look.queue.then(work)
  look.queue = got.catch(() => undefined)
  return got
}

function logPlanError($: Engine, err: unknown) {
  $.ui.log(`signoff: plan review failed (${err instanceof Error ? err.name : typeof err})`, { to: 'debug' })
}

const idle = (topic: string): PlanReview => ({ topic, text: '', phase: null, wake: null })
// The plan's state once its wake entered: an approval stays, any other phase's window ends.
const released = (plan: PlanReview): PlanReview => (plan.phase === 'approved' ? { ...plan, wake: null } : idle(plan.topic))
// The topic ends with the session id's first 8 characters: an approval and a respawn are that session's only.
const isOwn = (plan: PlanReview, session: string) => plan.topic.endsWith(`-plan-${session}`)
const planFolder = () => (typeof look.options.folder === 'string' && look.options.folder ? look.options.folder : '.signoff')

// The look's steps, at the call: the last look may be five seconds old. The session root, when an inbox lives and the
// session is in a project; null when an inbox lives but the session is in none, or that look failed; undefined when
// no inbox lives.
async function reviewRoot($: Engine, signal?: AbortSignal): Promise<string | null | undefined> {
  let home
  try {
    home = await findHome($, signal)
    if (!home || !(await alive($, home))) return undefined
  } catch {
    return undefined // no inbox.lock: no inbox
  }
  try {
    if (await findProject($, home).catch(() => undefined)) return look.root
    // The hooks note a project only while an inbox runs (a fresh home has no projects/), so project_root()'s own
    // rule decides until they do. Only a gate: signoff plan runs in the session root, and a pass is for that root.
    const root = await $.session.root()
    return (await projectRoot($, root)) ? root : null
  } catch {
    return null // the inbox lives: a failed look for the project starts none beside it
  }
}

// No inbox lives at a plan's call: `signoff inbox open --no-open` starts one (measured cold at 0.2 s, its lock fresh
// at its exit). Only its exit code is read: its stderr holds a start link. 5 s at most, inside the 10 s hook budget
// of older Claude Code. The session root once it lives; null when it lives but the session is in no project, or that
// look failed; else undefined.
async function startInbox($: Engine, signal: AbortSignal): Promise<string | null | undefined> {
  try {
    const start = await command($, ['inbox', 'open', '--no-open'])
    if (typeof start === 'string') return undefined
    const { argv, ...at } = start
    const ran = await $.process.run(argv, { ...at, timeoutMs: 5_000 })
    if (ran.exitCode !== 0) return undefined
  } catch {
    return undefined // could not start, ran past its time, or the call was interrupted
  }
  return reviewRoot($, signal)
}

async function serverId($: Engine): Promise<string | undefined> {
  const inbox = (await readJSON($, `${look.home}/inbox.json`).catch(() => undefined)) as { server_id?: unknown } | undefined
  return typeof inbox?.server_id === 'string' ? inbox.server_id : undefined
}

// The topic folder of the session's first take-over, by this machine's date: a later respawn keeps it.
function newTopic(now: number, session: string): string {
  const day = new Date(now)
  const two = (n: number) => `${n}`.padStart(2, '0')
  return `${day.getFullYear()}-${two(day.getMonth() + 1)}-${two(day.getDate())}-plan-${session}`
}

// project_root() in common.py, where signoff plan puts a relative folder: from the real folder up, the nearest that
// has a .git of any kind or holds a .signoff folder that is no link, never the home folder or /. Each folder's own
// listing gives its entries as they stand, so no link is followed (stat would follow one); a failed listing is no
// marker there.
async function projectRoot($: Engine, from: string): Promise<string | undefined> {
  if (look.isWindows) return undefined // AD-45: never a .git there (a link may reach a share); projects/ only
  const home = await $.env.get('HOME')
  const real = async (path: string) => (await $.fs.stat(path, { resolve: true }).catch(() => undefined))?.realPath
  const homeReal = isAbsolute(home) ? await real(home) : undefined
  for (let up = await real(from); up && up !== '/'; up = up.slice(0, up.lastIndexOf('/')) || '/') {
    if (up === homeReal) continue
    const entries = await $.fs.list(up).catch(() => [])
    if (entries.some(e => e.name === '.git' || (e.name === '.signoff' && e.kind === 'dir' && !e.isLink))) return up
  }
  return undefined
}

// The highest round or plan number in the topic folder at a take-over, as signoff plan numbers them, so a resumed
// child's answer from a round not above it is an older review's: no clock decides that. 0 with no folder yet;
// undefined when it cannot be known, and then a resumed child takes no answer.
// winBase: on Windows, the absolute folder the child gets, whose path was checked for links (winPrep, unlinked).
async function lastRound($: Engine, root: string, topic: string, winBase?: string): Promise<number | undefined> {
  try {
    const folder = planFolder()
    const base = look.isWindows ? winBase : isAbsolute(folder) ? folder : await projectRoot($, root).then(r => r && `${r}/${folder}`)
    if (!base) return undefined
    const dir = look.isWindows ? `${base}\\${topic}` : `${base}/${topic}`
    if (!(await $.fs.exists(dir))) return 0
    let n = 0
    for (const entry of await $.fs.list(dir)) n = Math.max(n, Number(/^(?:round|plan)-([0-9]+)\./.exec(entry.name)?.[1] ?? 0))
    return n
  } catch {
    return undefined
  }
}

// What a start needs: the --folder, and on Windows the checked key. macOS and Linux: at once, with no $ call.
type Prep = { folder: string; key?: Key; under?: string } // under: where the folder's own parts begin (Windows)
const posixPrep = (): Prep => ({ folder: planFolder() })

// Windows: the key, checked now, and the absolute folder under the review's own root's noted project root (the hooks'
// notes, never a .git); undefined when either is missing, which a new review answers with Claude Code's own dialog
// and a respawn with the did-not-run path.
async function winPrep($: Engine, root: string): Promise<Prep | undefined> {
  try {
    const key = await pythonKey($)
    if (typeof key === 'string') return undefined
    const folder = planFolder().replace(/\//g, '\\').replace(/\\+$/, '')
    if (winPath(folder)) return { folder, key, under: folder.slice(0, 2) }
    if (/^\\|:/.test(folder)) return undefined // \x is under the current drive, C:x under its folder: no root's
    const real = winPath((await $.fs.stat(root, { resolve: true })).realPath)
    const noted = real && longest(await notes($, key.home), real)
    const under = noted && noted.root.replace(/\//g, '\\').replace(/\\+$/, '')
    return under && winPath(`${under}\\${folder}`) ? { folder: `${under}\\${folder}`, key, under } : undefined
  } catch {
    return undefined
  }
}

// Windows, before the mod lists a plan folder: each part of it below the noted root (or the drive, for an absolute
// setting) and the topic folder, by $.fs.stat without resolve, so no link is followed. 'link' for a link or junction,
// 'missing' at the first part that is not there (nothing below it is either), else 'ok'.
async function unlinked($: Engine, prep: Prep, topic: string): Promise<'link' | 'missing' | 'ok'> {
  let path = prep.under as string
  const parts = `${prep.folder}\\${topic}`.slice(path.length + 1).split('\\')
  for (const part of parts) {
    path = `${path}\\${part}`
    const stat = await $.fs.stat(path).catch(() => undefined)
    if (!stat) return 'missing'
    if (stat.isLink) return 'link'
  }
  return 'ok'
}

// Nothing is awaited from the caller's last check to the spawn. The plan goes on stdin only. No prep: a start that
// could not be made, which ends as a failed start does.
function startReview($: Engine, root: string, review: PlanReview, isResume: boolean, prep: Prep | undefined) {
  // The review's own root: today's may be another project, where --resume would find no round.
  const args = prep && ['plan', '--topic', review.topic, '--folder', prep.folder, ...(isResume ? ['--resume'] : [])]
  const start = args && launch($, args, prep.key, review.root ?? root)
  const child = { stream: start && $.process.spawn({ ...start, input: review.text }), isStopped: false, isResume }
  look.child = child
  void followReview($, child, review.topic)
}

// The stream's return kills the child at once, also while it waits silent (measured on 2.1.323 and 2.1.330).
function stopReview() {
  look.wake = undefined
  const child = look.child
  if (!child) return
  child.isStopped = true
  look.child = undefined
  void child.stream?.return(undefined as never).catch(() => undefined)
}

async function followReview($: Engine, child: Child, topic: string) {
  let out = ''
  let isExit0 = false
  try {
    if (child.stream) {
      for await (const piece of child.stream) if (piece.stream === 'stdout' && out.length <= MAX_LINE + 1) out += piece.text // stderr is never kept
      const { code, signal } = await child.stream.result
      isExit0 = code === 0 && signal === null
    }
  } catch {
    // rejected: it could not start, the mod stopped it, or an unload killed it; settleReview tells them apart
  }
  const path = isExit0 ? answersPath(out, topic) : undefined
  try {
    if (await oneAtATime(() => settleReview($, child, path))) await sendWake($)
  } catch (err) {
    logPlanError($, err)
  }
}

// One line: an absolute path to a round's answers file in that topic folder. It goes into the model's prompt.
function answersPath(out: string, topic: string): string | undefined {
  const path = out.replace(/\r?\n$/, '')
  if (path.length > MAX_LINE || NOT_ONE_LINE.test(path)) return undefined
  // Windows: X:\… as AD-45 takes it (never \\, \\?\ or \\.\, so no read opens a share), with no /.
  if (look.isWindows) return winPath(path) && !path.includes('/') && new RegExp(`\\\\${topic}\\\\round-[0-9]{2,4}\\.answers\\.json$`).test(path) ? path : undefined
  if (!path.startsWith('/')) return undefined
  return new RegExp(`/${topic}/round-[0-9]{2,4}\\.answers\\.json$`).test(path) ? path : undefined
}

// The round number in an answers path that answersPath took.
const roundOf = (path: string) => Number(/round-([0-9]+)\.answers\.json$/.exec(path)?.[1])

// Whether the plan file beside that round's answers holds exactly the kept text: what the user saw and approved.
async function sawPlan($: Engine, path: string, text: string): Promise<boolean> {
  const plan = path.replace(/round-([0-9]+)\.answers\.json$/, 'plan-$1.md')
  try {
    const stat = await $.fs.stat(plan)
    return stat.kind === 'file' && stat.size <= MAX_ANSWERS && (await $.fs.read(plan)) === text
  } catch {
    return false
  }
}

// The plan item's comment and line notes, and the round's other text (Anything else), are there unless they read as
// empty: absent, white space, an empty list. Any other shape counts as notes, as a wrong guess that way costs a read
// and the other way loses the user's note.
const isBlank = (text: unknown) => text === undefined || (typeof text === 'string' && !text.trim())
const hasNotes = (plan: { comment?: unknown; lines?: unknown }, other: unknown) =>
  !isBlank(plan.comment) || !isBlank(other) || !(plan.lines === undefined || (Array.isArray(plan.lines) && !plan.lines.length))

// Only done, saved, the plan item's choice and source, and whether there are notes count; none of the file's text goes
// further. An approval also needs its round's plan file to hold the kept text.
// With notBefore, an older file or an older saved is no answer of this review: undefined.
async function readAnswer($: Engine, path: string, text: string, notBefore?: number): Promise<{ phase: PlanReview['phase']; text: string } | undefined> {
  const file = JSON.stringify(path)
  try {
    const stat = await $.fs.stat(path)
    if (stat.kind === 'file' && notBefore !== undefined && stat.mtimeMs < notBefore) return undefined
    if (stat.kind === 'file' && stat.size > MAX_ANSWERS) return { phase: 'answered', text: TOO_LARGE(file) }
    if (stat.kind === 'file') {
      type Saved = { done?: unknown; saved?: unknown; free_text?: unknown; answers?: { plan?: { choice?: unknown; source?: unknown; comment?: unknown; lines?: unknown } } }
      const got = JSON.parse(await $.fs.read(path)) as Saved | null
      if (got?.done === true) {
        // saved is the inbox's own clock, to the second: a touch or a file server's clock does not move it.
        const saved = typeof got.saved === 'string' ? Date.parse(got.saved) : NaN
        if (notBefore !== undefined && !(saved + 1000 > notBefore)) return undefined
        const plan = got.answers?.plan
        if (plan?.source === 'user' && plan.choice === 'approve') {
          if (await sawPlan($, path, text)) return { phase: 'approved', text: (hasNotes(plan, got.free_text) ? APPROVED_NOTES : APPROVED)(file) }
          return { phase: 'answered', text: UNREAD(file) }
        }
        return { phase: plan?.source === 'user' && plan.choice === 'revise' ? 'revise' : 'answered', text: NOT_APPROVED(file) }
      }
    }
  } catch {
    // unreadable or not JSON: no approval, and no failure either
  }
  return { phase: 'answered', text: UNREAD(file) }
}

// A child's end: true when a wake is to be sent. An unload is no failure: the first $ call here is the state's read,
// which an unloaded module's dead $ refuses, so it writes and sends nothing, and the review waits for the respawn.
async function settleReview($: Engine, child: Child, path: string | undefined): Promise<boolean> {
  try {
    const held = await read($, planA)
    if (child.isStopped || held?.phase !== 'review') return false // the mod's own stop is no failure
    // --resume takes the newest round, and before this review's own was written that is an older review's, done.
    // Only a resumed child is checked: one without --resume always writes a new round, so a slow file clock refuses
    // no answer of it, and the round started again below starts no third.
    const notBefore = child.isResume ? (typeof held.since === 'number' ? held.since : Infinity) : undefined
    // No clock: its round must be above every round the topic folder held at the take-over.
    const isOlder = child.isResume && path !== undefined && !(typeof held.after === 'number' && roundOf(path) > held.after)
    const answer = path === undefined ? { phase: null, text: DID_NOT_RUN } : isOlder ? undefined : await readAnswer($, path, held.text, notBefore)
    const server = path === undefined ? ((await serverId($)) ?? '') : undefined
    if (child.isStopped) return false
    if (!answer) {
      const prep = look.isWindows ? await winPrep($, held.root ?? look.root) : posixPrep()
      if (child.isStopped) return false
      startReview($, look.root, held, false, prep) // no answer, no failure, no wake: the round this review never got
      return false
    }
    const { phase, text } = answer
    const wake = { text, isToasted: false, isOut: false }
    // An approval keeps the review's root: a pass is for that root only.
    const keep = (old: PlanReview) => (phase === 'approved' && typeof old.root === 'string' ? { root: old.root } : {})
    await update($, planA, old => (old?.phase === 'review' ? { topic: old.topic, text: phase ? old.text : '', phase, wake, ...keep(old) } : old))
    if (phase === 'approved') look.mayApprove = true
    if (child.isStopped) return false
    look.wake = text // held before its first submit
    if (server !== undefined) {
      look.offFor = server
      $.ui.toast(FAILED_TOAST) // the child's stderr, which says why, is never kept
    }
    return true
  } finally {
    if (look.child === child) look.child = undefined
  }
}

const releaseWake = ($: Engine, text: string) => update($, planA, old => (old?.wake?.text === text ? released(old) : old))

// The wake is held until its submit's promise settles without a drop, which is the only release of a live load: with
// one submit of this mod out, nothing that is measured to merge can join it. Its own turn.start finds it in
// look.waking and sends no copy. A drop or a throw keeps it for the next main turn. It is written as out first, as
// after an unload the engine still runs it; only a refusal seen here clears that.
async function sendWake($: Engine) {
  const text = look.wake
  if (text === undefined || text === look.waking) return
  if (look.waking !== undefined || look.isDelivering) {
    look.isWakeDue = true
    return
  }
  look.isWakeDue = false
  look.waking = text
  let hasEntered = false
  let isCurrent = false // ended or replaced meanwhile: nothing is written back
  try {
    await update($, planA, old => (old?.wake?.text === text ? { ...old, wake: { ...old.wake, isOut: true } } : old))
    if (look.wake !== text) return
    hasEntered = await submit($, text)
    isCurrent = look.wake === text
    if (hasEntered && isCurrent) look.wake = undefined
  } finally {
    look.waking = undefined
    startWaiting($)
  }
  if (!isCurrent) return
  if (hasEntered) {
    await releaseWake($, text)
    return
  }
  const held = await read($, planA)
  if (held?.wake?.text !== text) return
  await update($, planA, old => (old?.wake?.text === text ? { ...old, wake: { text, isToasted: true, isOut: look.waking === text } } : old))
  if (!held.wake.isToasted && look.wake === text) $.ui.toast(text === DID_NOT_RUN ? NOT_RUN_TOAST : SAVED_TOAST)
}

// At a main turn. A wake the last load left out entered when a turn's text holds it (a merged turn's does too): the
// first other turn sends no copy, as the engine may still hold it.
async function wakeAtTurn($: Engine, wake: string, turnText: string) {
  if (wake === look.leftOut) {
    if (turnText.includes(wake)) {
      look.wake = undefined
      await releaseWake($, wake)
      return
    }
    if (!look.hasSkipped) {
      look.hasSkipped = true
      return
    }
  }
  await sendWake($)
}

// At a load: a review the last module's child waited on. With the setting off a review, an approval or a kept answer
// ends, and nothing is sent: arm took no wake into memory.
async function resumeReview($: Engine) {
  if (planReview() === 'off') {
    await update($, planA, old => (old?.phase || old?.wake ? idle(old.topic) : old))
    return
  }
  if (look.child) return
  const root = await reviewRoot($)
  if (!root) return // kept: the next ExitPlanMode starts it again
  const session = (await $.session.id()).slice(0, 8)
  const held = await read($, planA)
  if (held?.phase !== 'review' || !isOwn(held, session)) return
  const prep = look.isWindows ? await winPrep($, held.root ?? root) : posixPrep()
  startReview($, root, held, true, prep)
}

// What an ExitPlanMode with a plan gets: Claude Code's own path, the approved plan's one pass, or a fixed deny.
// lapses: look.lapses when the call came; a lapse since then (also another call's) means it may be past its budget.
async function decide($: Engine, text: string, signal: AbortSignal, lapses: number): Promise<Verdict> {
  const stored = await read($, planA)
  const session = (await $.session.id()).slice(0, 8)
  if (!SESSION_START.test(session)) return 'native'
  const held = stored && isOwn(stored, session) ? stored : null
  if (signal.aborted) return 'native' // an interrupt seen before the write uses nothing up
  // The approval's root only: after a /cd into another project the same text is a new review there.
  if (!look.child && held?.phase === 'approved' && held.text === text && held.root === (await $.session.root())) {
    // Used up before the pass, so two calls or a reload during the dialog get no second one. An interrupt from here
    // on loses the approval: it is never restored. Only a write that took this approval passes (onExitPlanMode opens
    // its window only with no interrupt after it): a state another writer emptied meanwhile goes to Claude Code's
    // own dialog.
    let isTaken = false
    await update($, planA, old => {
      isTaken = old?.phase === 'approved' && old.text === text && isOwn(old, session)
      return old && idle(old.topic)
    })
    look.wake = undefined
    return isTaken ? 'pass' : 'native'
  }
  // Windows: only a local drive root (a share's would reach a server); its realPath is the one resolve.
  if (look.isWindows && !(await isLocalRoot($))) return 'native'
  let root = await reviewRoot($, signal)
  if (root === null && look.isWindows) return notNoted($) // the inbox lives: the hooks have not noted the project
  // No live inbox: started for every call a live one would take (a kept review and a running child too), never after
  // a failure with no server_id, an interrupt or a lapse (also one on the queue), nor where no review could run.
  const can = root === undefined && look.offFor !== '' && !signal.aborted && look.lapses === lapses && (await canStart($))
  if (can === NOT_NOTED_TOAST) return notNoted($)
  if (typeof can === 'string') {
    $.ui.toast(can)
    return 'native'
  }
  const isStart = can
  if (isStart) {
    root = await startInbox($, signal)
    // Past its budget the call took Claude Code's own path already: no state, no child, no toast.
    if (signal.aborted || look.lapses !== lapses) return 'native'
    if (!root) $.ui.toast(NOT_STARTED_TOAST)
  }
  if (!root) return 'native'
  const verdict = await takeOver($, text, signal, held, session, root)
  // Only a deny keeps the call in Signoff. Only DENY means this plan waits there: OPEN_DENY's is an older one.
  if (isStart && typeof verdict === 'object') $.ui.toast(verdict.deny === DENY ? STARTED_TOAST : STARTED_ANSWER_TOAST)
  return verdict
}

// Whether a started inbox could take the call: the session in a project by project_root()'s rule, and its root and
// folder one line. Else nothing starts and nothing is said, as with a live inbox. Windows: a home with an inbox.lock
// (never SIGNOFF_INBOX_HOME's), a key the panel could start and a noted project; else the toast that says why.
async function canStart($: Engine): Promise<boolean | string> {
  const root = await $.session.root()
  if (!look.isWindows) return !!(await projectRoot($, root)) && !NOT_ONE_LINE.test(root + planFolder())
  if (NOT_ONE_LINE.test(root + planFolder())) return false
  const home = look.candidates[0]
  if (!home || look.isOwnHome || !(await $.fs.exists(`${home}/inbox.lock`))) return NOT_STARTED_TOAST
  if (await alive($, home)) return false // it lives, and this load has no home there: its key was refused
  if (typeof (await pythonKey($)) === 'string') return NOT_STARTED_TOAST
  return (await findProject($, home).catch(() => undefined)) ? true : NOT_NOTED_TOAST
}

async function isLocalRoot($: Engine): Promise<boolean> {
  try {
    return !!winPath((await $.fs.stat(await $.session.root(), { resolve: true })).realPath)
  } catch {
    return false
  }
}

// Windows: the call goes to Claude Code's dialog, and once per load a toast says why and what to do.
function notNoted($: Engine): Verdict {
  if (!look.isNotNotedToasted) $.ui.toast(NOT_NOTED_TOAST)
  look.isNotNotedToasted = true
  return 'native'
}

// The call's verdict once an inbox lives and the session's root is known.
async function takeOver($: Engine, text: string, signal: AbortSignal, held: PlanReview | null, session: string, root: string): Promise<Verdict> {
  if (NOT_ONE_LINE.test(root + planFolder())) return 'native' // answersPath would refuse every answer's path there
  if (look.offFor !== undefined) {
    const now = await serverId($)
    if (!look.offFor || !now || now === look.offFor) return 'native' // so an older inbox burns one call, not every second one
    look.offFor = undefined
  }
  if (look.child) return { deny: OPEN_DENY }
  if (held?.phase === 'review') {
    const prep = look.isWindows ? await winPrep($, held.root ?? root) : posixPrep()
    if (signal.aborted) return 'native'
    startReview($, root, held, true, prep) // the same round, with the text it holds
    return { deny: held.text === text ? DENY : OPEN_DENY }
  }
  // An answer still waiting for a hand-over was never sent: another text does not drop it unseen.
  if (held?.wake && (held.text === text || look.isWakeDue)) {
    if (held.phase === 'revise') return { deny: REVISE_DENY }
    if (held.phase === 'answered') return { deny: ANSWERED_DENY }
  }
  const prep = look.isWindows ? await winPrep($, root) : posixPrep()
  if (!prep) return 'native' // Windows: no key, or no noted root for the folder
  const since = await $.clock.now() // before the child: no answer of an older review is as new
  const topic = held?.topic ?? newTopic(since, session)
  // Windows: no link below the root is followed, or listed by lastRound (a link to a share would reach a server).
  const where = look.isWindows ? await unlinked($, prep, topic) : 'ok'
  if (where === 'link') return 'native'
  const after = where === 'missing' ? 0 : await lastRound($, root, topic, prep.folder)
  const review: PlanReview = { topic, text, phase: 'review', wake: null, since, root, ...(after !== undefined && { after }) }
  if (signal.aborted) return 'native'
  await update($, planA, () => review) // before the child, so its end finds the review
  if (signal.aborted) {
    // Never a wake that entered meanwhile, and not over a /clear.
    const back = held?.wake && look.wake !== held.wake.text ? released(held) : held
    await update($, planA, old => (old?.phase === 'review' && old.text === text ? back : old))
    return 'native'
  }
  look.wake = undefined // a kept wake goes with the new review
  startReview($, root, review, false, prep)
  return { deny: DENY }
}

// The plan went through, or was approved in Claude Code's own dialog, the user's later word: whatever the state
// holds is over. A submit the engine holds already cannot be taken back, and writes nothing back.
async function endPlan($: Engine) {
  stopReview() // at once, so a child's end from now on sends nothing
  await oneAtATime(async () => {
    const held = await read($, planA)
    stopReview()
    if (held?.phase || held?.wake) await update($, planA, old => old && idle(old.topic))
  }).catch(err => logPlanError($, err))
}

function canReview(text: string): boolean {
  if (planReview() === 'off' || !look.isArmed || !text) return false
  return new TextEncoder().encode(text).length <= MAX_PLAN
}

type PlanCall = Extract<Args<'tool.call'>, { readonly tool: 'ExitPlanMode' }> // as the registration's matcher leaves it

async function onExitPlanMode($: Engine, e: PlanCall, next: Next<'tool.call', PlanCall>) {
  if (e.agentId !== undefined) return next(e) // a subagent's or teammate's plan never touches the review
  const given = (e as { plan?: unknown }).plan // undeclared in the engine's types: none is Claude Code's own path
  const text = typeof given === 'string' ? given.trimEnd() : ''
  const lapses = look.lapses
  let verdict: Verdict = 'native'
  if (canReview(text)) {
    try {
      verdict = await oneAtATime(() => decide($, text, next.signal, lapses))
    } catch (err) {
      logPlanError($, err)
    }
  }
  if (typeof verdict === 'object') return verdict
  // The pass's window, for its one allow at the permission request (onPermission). Never for a call that may have
  // gone past its budget meanwhile: its .catch already took Claude Code's own path.
  const isPass = verdict === 'pass' && look.lapses === lapses && !next.signal.aborted
  const window = isPass ? { text, file: (e as { planFilePath?: unknown }).planFilePath, isUsed: false } : undefined
  if (window) look.window = window
  let got
  try {
    got = await next(e) // a pass was used up already: rejected, it ends nothing else
  } finally {
    if (window && look.window === window) look.window = undefined
  }
  if (!next.signal.aborted && isSuccess(got)) await endPlan($)
  else if (!next.signal.aborted && verdict === 'native' && text && look.mayApprove) await endApproval($) // not an Esc
  return got
}

// A rejection in Claude Code's own dialog (an Esc there is an interrupt, which ends nothing), or a prompt outside plan
// mode: a kept approval is over.
async function endApproval($: Engine) {
  await oneAtATime(() =>
    update($, planA, old => {
      look.mayApprove = false
      if (old?.phase !== 'approved') return old
      if (look.wake === old.wake?.text) look.wake = undefined // its message goes with it
      return idle(old.topic)
    }),
  ).catch(err => logPlanError($, err))
}

// The approved plan's one allow. The permission request carries no tool_use_id (measured on 2.1.323 and 2.1.330), so
// it is bound by time: the first main-loop request for ExitPlanMode while the passing call's next(e) runs, with the
// approved text and only the known keys (plan, and planFilePath as that call carried it). Two same-text calls whose
// windows overlap cannot be told apart (measured once in three runs on 2.1.323): either gets that plan once.
// Anything else is Claude Code's own dialog.
async function onPermission($: Engine, e: Args<'classic.PermissionRequest'>, next: Next<'classic.PermissionRequest'>) {
  const window = look.window
  if (!window || window.isUsed || e.tool_name !== 'ExitPlanMode' || e.agent_id !== undefined) return next(e)
  // Each call sends one request, inside its own window (measured): the first is the passing call's, so it takes the
  // window whether it matches or not, and a later one, another call's, finds it used.
  window.isUsed = true
  const input = e.tool_input as Record<string, unknown> | null
  if (!input || typeof input !== 'object' || Array.isArray(input)) return next(e)
  // allowedPrompts, ExitPlanMode's one declared key, Claude Code no longer uses: it may come, and never goes on.
  if (!Object.keys(input).every(key => key === 'plan' || key === 'planFilePath' || key === 'allowedPrompts')) return next(e)
  if (typeof input.plan !== 'string' || input.plan.trimEnd() !== window.text || input.planFilePath !== window.file) return next(e)
  // The hooks beneath (mods below, the user's settings hooks) go first: a decision or a block of theirs goes back
  // unchanged, and the allow keeps whatever else they said (a continue: false: Claude Code did not stop on it there,
  // measured headless on 2.1.323 and 2.1.330).
  const below = await next(e)
  if (below.decision !== undefined || below.block !== undefined) return below
  // A Bash grant the user never saw in Signoff does not pass with the approval.
  const { allowedPrompts: _, ...kept } = input
  return { ...below, decision: { behavior: 'allow' as const, updatedInput: kept } } // no mode: Claude Code picks it
}

// Leaving plan mode by hand: the user's next prompt says so. It ends a kept approval, and a review whose child runs in
// this load, as a native success does. Without either it costs no $ call.
async function onPrompt($: Engine, e: Args<'classic.UserPromptSubmit'>, next: Next<'classic.UserPromptSubmit'>) {
  if (e.permission_mode !== undefined && e.permission_mode !== 'plan') {
    if (look.mayApprove) void endApproval($)
    if (look.child) void endPlan($)
  }
  return next(e)
}

function isSuccess(got: unknown): boolean {
  const { deny, isError } = got as { deny?: unknown; isError?: unknown }
  return deny === undefined && isError !== true
}

// A panel row: the numbers its rows reply gave. The inbox maps them to the item and opens it in Focus.
type Target = { run: number; round: number; item: number; inbox: number }

// `signoff inbox open` starts the inbox when needed and opens a fresh start link in the browser (with a target:
// that item, or the list when it is gone). Its stderr may hold that link (no browser opened), so the mod reads
// neither stream: only the exit code.
async function openInbox($: Engine, target?: Target): Promise<string> {
  const to = target ? ['--run', `${target.run}`, '--focus', `${target.round}/${target.item}`, '--inbox', `${target.inbox}`] : []
  try {
    const start = await command($, ['inbox', 'open', ...to])
    if (typeof start === 'string') return start
    const { argv, ...at } = start
    const ran = await $.process.run(argv, { ...at, timeoutMs: 30_000 })
    // Exit 0 also when no browser opened (SSH, no desktop): then the link is on stderr, which a terminal shows.
    if (ran.exitCode === 0) return OPENED
  } catch {
    // could not start, or ran past its time: the same line
  }
  return 'Signoff: the inbox did not open; run signoff inbox open in a terminal to see why'
}

// The inbox already makes each title one line; this holds for whatever the command printed: no control, format or
// line-separator character (a terminal escape starts with one), at most MAX_TEXT characters.
const oneLine = (text: unknown) =>
  typeof text === 'string' ? Array.from(text).slice(0, MAX_TEXT).join('').replace(/[\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/gu, ' ') : ''
const isIndex = (n: unknown): n is number => Number.isInteger(n) && (n as number) >= 0
const fit = (text: string, width: number) => {
  const chars = Array.from(text)
  return chars.length <= width ? text : `${chars.slice(0, Math.max(1, width - 1)).join('')}…`
}
const FAILED: PanelRows = { rounds: [], more: 0, inbox: 0, isFailed: true }

// `signoff inbox rows <root>`: numbers and titles only, or FAILED. Its stderr is never read. The session root's
// project, as the band counts it: the root the project was found for, else the session's root now.
async function fetchRows($: Engine): Promise<PanelRows> {
  try {
    const root = look.root || (await $.session.root())
    const start = await command($, ['inbox', 'rows', root])
    if (typeof start === 'string') {
      $.ui.toast(start)
      return FAILED
    }
    const { argv, ...at } = start
    const ran = await $.process.run(argv, { ...at, timeoutMs: 10_000 })
    if (ran.exitCode !== 0 || ran.isStdoutTruncated) return FAILED
    const got = JSON.parse(ran.stdout) as { rounds?: unknown; more?: unknown; inbox?: unknown }
    if (!Array.isArray(got?.rounds) || !isIndex(got.more)) return FAILED
    // Every inbox with rows names itself; only a folder outside any project gets an empty list without it.
    const inbox = isIndex(got.inbox) && got.inbox > 0 ? got.inbox : 0
    if (got.rounds.length && !inbox) return FAILED
    const rows: PanelRows = { rounds: [], more: got.more, inbox, isFailed: false }
    let left = MAX_ROWS
    // A longer reply (a later inbox's cap) shows its first MAX_ROWS; what it cuts counts in more.
    for (const r of got.rounds as { run?: unknown; round?: unknown; title?: unknown; item?: unknown; items?: unknown }[]) {
      if (!isIndex(r?.run) || !isIndex(r.round) || !isIndex(r.item) || !Array.isArray(r.items)) return FAILED
      if (left < 1) {
        rows.more += 1 + r.items.length
        continue
      }
      const items = (r.items as { item?: unknown; title?: unknown }[]).slice(0, left - 1)
      if (!items.every(i => isIndex(i?.item))) return FAILED
      rows.more += r.items.length - items.length
      // A round's row opens the item the inbox names for it.
      rows.rounds.push({ run: r.run, round: r.round, title: oneLine(r.title), item: r.item, items: items.map(i => ({ item: i.item as number, title: oneLine(i.title) })) })
      left -= 1 + items.length
    }
    return rows
  } catch (err) {
    $.ui.log(`signoff: rows failed (${err instanceof Error ? err.name : typeof err})`, { to: 'debug' })
    return FAILED
  }
}

// $.ui.open before anything else is awaited, so it is the person's own press or command and is placed at any width.
// It takes the keys: a digit opens its row, a letter no Button has goes on to the prompt (tried 2026-12-31, 2.1.358).
async function openPanel($: Engine) {
  const opened = await $.ui.open({ id: PANE, title: TITLE, rows: 16, columns: 64, focus: true })
  const isRefused = await isUnfocused($) // asked now: later, unfocused may also mean the person gave the keys back
  // Not placed (no surface that places panes): the panel's tree draws in the band until the pane is placed.
  await update($, whereA, () => (opened.isPlaced ? 'pane' : 'band'))
  await update($, rowsA, () => null)
  const rows = await fetchRows($)
  await update($, rowsA, () => rows)
  // Open pressed by key: the band's Button still held the keys, so the first ask was refused; the band is gone now.
  if (isRefused && (await isUnfocused($))) await $.ui.open({ id: PANE, title: TITLE, rows: 16, columns: 64, focus: true })
  // Windows, a key taken only as the live inbox's: no Restart, which would leave no inbox; the user restarts it.
  if (look.isLiveOnly && !rows.isFailed && (await read($, oldA))) $.ui.toast(OLDER)
}

async function closePanel($: Engine) {
  await $.ui.close({ id: PANE })
  await update($, whereA, () => null) // our own close does not come back through onClose
}

// One `signoff inbox open` at a time: a second press while one runs does nothing.
async function goInbox($: Engine, target?: Target) {
  if (look.isOpening) return
  look.isOpening = true
  try {
    $.ui.toast(await openInbox($, target))
  } finally {
    look.isOpening = false
  }
}

// Restart the inbox, from the panel: `signoff inbox stop`, then `signoff inbox open`, whose inbox is this session's
// plugin's. One at a time with the rows' opens, exit codes and inbox.json's server_id only. A fresh look first: when another session restarted
// it meanwhile, it only opens.
async function restartInbox($: Engine) {
  if (look.isOpening) return
  look.isOpening = true
  try {
    const home = look.home
    if (!home || !(await isOlder($, home))) {
      $.ui.toast(await openInbox($))
      return
    }
    // Whether it restarted is the inbox's server_id, not the stop's exit code: stop exits 1 when no inbox answered,
    // and the open then starts a new one. The same id after the open is the old inbox, still running.
    const start = await command($, ['inbox', 'stop'])
    if (typeof start === 'string' || look.isLiveOnly) {
      $.ui.toast(typeof start === 'string' ? start : OLDER) // the stop would leave no inbox this key may start
      return
    }
    const before = await serverId($)
    const { argv, ...at } = start
    await $.process.run(argv, { ...at, timeoutMs: 15_000 }).catch(() => undefined)
    look.inboxKey = null // the next look reads the new inbox.json
    const said = await openInbox($)
    $.ui.toast(said !== OPENED ? said : before !== undefined && (await serverId($)) === before ? NOT_STOPPED : RESTARTED)
  } finally {
    look.isOpening = false
  }
}

const isUnfocused = async ($: Engine) => (await $.ui.panes()).some(p => p.id === PANE && p.isPlaced && !p.isFocused)
const isPlacedNow = async ($: Engine) => (await $.ui.panes()).some(p => p.id === PANE && p.isPlaced)

// The panel, in its pane or, when the open was not placed, in the band. There no Button has a hotkey (a key typed
// into the prompt could press one), and Close sits on the heading row.
async function drawPanel($: Engine, e: DrawInput, isBand: boolean) {
  const { Box, Text, Button } = $.ui.resolve(e)
  const rows = await read($, rowsA)
  const w = e.props.bodyColumns
  let n = 0
  const digit = () => (isBand || n >= 9 ? {} : { hotkey: String(++n) })
  const go = () => goInbox($)
  // Rows are drawn only from a reply that named the inbox.
  const goTo = (run: number, round: number, item: number) => () => goInbox($, { run, round, item, inbox: rows?.inbox ?? 0 })
  const row = (key: string, text: string, run: number, round: number, item: number) => (
    <Button key={key} plain {...(isBand || n ? {} : { autoFocus: true as const })} {...digit()} onPress={goTo(run, round, item)}>
      {fit(text, w - 6)}
    </Button>
  )
  const listed = rows?.rounds.length ?? 0
  const waiting = await read($, countA) // the band's count: todo items and waiting sessions too
  const status = !rows
    ? 'looking…'
    : rows.isFailed
      ? 'no inbox answered; Open the inbox starts one'
      : listed
        ? `${listed} open round${listed === 1 ? '' : 's'} here${rows.more ? `, ${rows.more} more in the inbox` : ''}`
        : waiting
          ? `no open rounds here; ${waiting} waiting in the inbox (todo items, sessions)`
          : 'no open rounds here'
  const heading = (
    <Text wrap="truncate-end">
      <Text weight="bold">{TITLE}</Text>
      <Text dimColor> · {status}</Text>
    </Text>
  )
  const list = (rows?.rounds ?? []).flatMap(r => [
    row(`round:${r.run}/${r.round}`, r.title, r.run, r.round, r.item),
    ...r.items.map(i => row(`item:${r.run}/${r.round}/${i.item}`, `  · ${i.title}`, r.run, r.round, i.item)),
  ])
  return (
    <Box flexDirection="column" width={w}>
      {isBand ? (
        <Box flexDirection="row" gap={2} width={w}>
          {heading}
          <Box flexGrow={1} />
          <Button key="band-close" plain label="Close" onPress={() => closePanel($)} />
        </Box>
      ) : (
        heading
      )}
      {list}
      <Box marginTop={1} gap={3} flexWrap="wrap">
        {(await read($, oldA)) && !look.isLiveOnly ? (
          <Button key="restart" plain {...(isBand ? {} : { hotkey: 'r' })} label={RESTART} onPress={() => restartInbox($)} />
        ) : null}
        <Button key="all" plain {...(isBand ? {} : { hotkey: 'a' })} label={rows?.isFailed ? 'Open the inbox' : 'All projects in the inbox'} onPress={go} />
        {isBand ? null : <Button key="close" plain hotkey="q" role="dismiss" label="Close" onPress={() => closePanel($)} />}
      </Box>
    </Box>
  )
}

// Starts the looking, once per load, in an interactive session: from session.start, or from the band's first
// drawing when a reload fires no session.start (it fires "for changed modules only"), and in the desktop app and
// the VS Code extension, whose session.start says isInteractive false (tried 2026-11-15).
async function arm($: Engine) {
  if (look.isArmed) return
  look.isArmed = true
  if (hint() !== 'status') $.ui.status(undefined) // a status line stays until replaced, also past a switch in /config
  look.isWindows = (await $.env.get('OS')) === 'Windows_NT'
  look.candidates = await candidates($)
  look.leftIds = (await read($, requestsA).catch(() => null))?.out ?? []
  $.clock.every(EVERY, () => void poll($)) // a reload drops it with the module
  // In the queue, so a /clear during the read ends what it read.
  const held = await oneAtATime(async () => {
    const got = await read($, planA)
    if (planReview() === 'off') return got // no wake or approval in memory: resumeReview ends them
    // This session's only, as the pass and the respawn; the id is read only with a wake kept.
    const wake = got?.wake && isOwn(got, (await $.session.id()).slice(0, 8)) ? got.wake : undefined
    look.wake = wake?.text
    look.leftOut = wake?.isOut ? wake.text : undefined
    look.mayApprove = got?.phase === 'approved'
    return got
  }).catch(() => null)
  // From a timer: the band's drawing can arm, and a child dies with the dispatch that started it when that aborts.
  if (held?.phase === 'review' || ((held?.phase || held?.wake) && planReview() === 'off'))
    $.clock.after(0, () => void oneAtATime(() => resumeReview($)).catch(err => logPlanError($, err)))
}

async function onSessionStart($: Engine, e: Args<'session.start'>, next: Next<'session.start'>) {
  const started = await next(e)
  if (e.isInteractive) await arm($)
  return started
}

// A /clear ends the conversation and empties $.state but keeps this module: this load's notes on the requests go too,
// so the new mark is looked at from a fresh listing. After a /clear or a /resume another conversation goes on in
// this module: the plan review ends, and no wake or approval follows it there.
async function onSessionEnd($: Engine, e: Args<'session.end'>, next: Next<'session.end'>) {
  if (e.reason === 'clear') {
    look.clears += 1
    Object.assign(look, { listedAt: -1, isCut: false, failures: 0, retryAt: 0, dropped: [] })
  }
  if (e.reason === 'clear' || e.reason === 'resume') {
    stopReview()
    // In the queue, so a decision or a respawn on its way neither writes nor leaves a child behind it.
    await oneAtATime(async () => {
      stopReview()
      await update($, planA, () => null)
    }).catch(err => logPlanError($, err))
  }
  return next(e)
}

// The user went on, so a Stop no longer stands: what was dropped goes with a look now, or with the next one when a
// look or a hand-over runs. The turn never waits for it, and with nothing dropped it costs a note in memory.
async function onTurnStart($: Engine, e: Args<'turn.start'>, next: Next<'turn.start'>) {
  const started = await next(e)
  if (e.agentId !== undefined) return started
  look.isTurned = true
  if (look.leftIds.length) void leftAtTurn($, e.text).catch(() => undefined)
  if (look.dropped.length) void poll($).catch(() => undefined)
  if (look.wake !== undefined) void wakeAtTurn($, look.wake, e.text).catch(err => logPlanError($, err)) // a check of its own: isTurned is the hand-over's
  return started
}

// At a main turn, with a batch the last load left out: a turn whose text holds one of its lines (a merged turn's
// does too) says it entered, and its out goes; the first other turn sends nothing, the second unmarks it.
async function leftAtTurn($: Engine, text: string) {
  const ids = look.leftIds
  if (ids.some(id => text.includes(`inbox done ${id}`))) {
    look.leftIds = []
    await update($, requestsA, old => {
      if (!old?.out) return old
      const { out, ...rest } = old
      const left = out.filter(id => !ids.includes(id))
      return left.length ? { ...rest, out: left } : rest
    })
  } else if (!look.hasSkippedOut) look.hasSkippedOut = true
  else {
    look.isUnmarkDue = true
    await poll($)
  }
}

// Typed at the prompt it opens the panel and says nothing: the command's output row would go into the conversation.
// A `claude -p` run (origin sdk) has no screen: it opens the inbox, and its output is the line.
async function onCommandRun($: Engine, e: Args<'command.run'>) {
  if (!look.isArmed) look.isWindows = (await $.env.get('OS')) === 'Windows_NT' // arm says it otherwise
  if (e.origin.kind === 'sdk') return { text: (await openInbox($)).replace(/^Signoff: /, '') } // Claude Code prefixes the plugin's name
  await openPanel($)
  return {}
}

// The person's close mark closes the pane without our Close: the band must learn of it too.
async function onClose($: Engine, e: Args<'ui.close'>, next: Next<'ui.close'>) {
  if (e.id === PANE) await update($, whereA, () => null)
  return next(e)
}

async function onPane($: Engine, e: RenderInput<'Pane'>, next: Next<'ui.render', RenderInput<'Pane'>>) {
  if (e.requestId !== PANE) return next(e)
  return drawPanel($, e, false)
}

// The count row, or nothing while the panel's pane is up.
async function bandRow($: Engine, e: RenderInput<'AbovePrompt'>) {
  if (hint() !== 'band') return null
  const n = await read($, countA)
  const hiddenFor = await read($, hiddenA)
  // An older inbox shows at 0 too: it may be the one that refuses new rounds, and then nothing waits.
  const old = await read($, oldA)
  if ((!n && !old) || hiddenFor === n) return null
  // whereA subscribes the band to opens and closes; the pane list says whether it shows now (placed after a widening too).
  if ((await read($, whereA)) !== null && (await $.ui.panes()).some(p => p.id === PANE && p.isShown)) return null
  const { Box, Text, Button } = $.ui.resolve(e)
  return (
    <Box flexDirection="row" gap={2} width={e.props.bodyColumns}>
      <Text wrap="truncate-end">{bandLine(n, old)}</Text>
      <Box flexGrow={1} />
      <Button key="open" plain label="Open" onPress={() => openPanel($)} />
      <Button key="hide" plain dimColor label="Hide" onPress={async () => { const shown = await read($, countA); await update($, hiddenA, () => shown) }} />
    </Box>
  )
}

// The band is shared with other mods' rows: keep what next(e) drew, ours on top. A panel that was not placed draws
// here, whatever the hint, until the engine places its pane (a wider terminal): one surface draws it at a time.
async function onBand($: Engine, e: RenderInput<'AbovePrompt'>, next: Next<'ui.render', RenderInput<'AbovePrompt'>>) {
  await arm($)
  if (e.props.hasSurvey) return next(e)
  const isBand = (await read($, whereA)) === 'band' && !(await isPlacedNow($))
  const mine = isBand ? await drawPanel($, e, true) : await bandRow($, e)
  if (!mine) return next(e)
  const { Box } = $.ui.resolve(e)
  // next(e) rejects only when nothing answers beneath (a test without an engine hook): ours still draws.
  const below = await next(e).catch(() => undefined)
  return below ? (
    <Box flexDirection="column">
      {mine}
      {below}
    </Box>
  ) : (
    mine
  )
}

export const register: Register = (on, options) => {
  look.options = options
  on('session.start', onSessionStart)
  on('session.end', onSessionEnd)
  on('turn.start', onTurnStart)
  // Only with the plan review on: off, a plan, a permission request and a prompt never reach the mod. An options
  // change loads the module again, which registers them anew.
  if (planReview() === 'inbox') {
    // Past the hook's budget (10 s up to 2.1.337, 40 s from 2.1.339) it lands here, so a native success ends the plan
    // state here too. Not awaited: the handler has one second, and a late $ write lands (measured).
    // A call here gets no allow: no window opens for a call whose decision was under way, and an open one closes.
    on('tool.call', { tool: 'ExitPlanMode' }, onExitPlanMode).catch(async ($, e, next) => {
      if (e.agentId === undefined) {
        look.lapses += 1
        look.window = undefined
      }
      const got = await next(e)
      if (e.agentId === undefined && isSuccess(got)) void endPlan($)
      return got
    })
    // Not under a guard that runs no classic hooks: there Claude Code's own dialog asks after the pass.
    on('classic.PermissionRequest', onPermission).catch(($, e, next) => next(e))
    on('classic.UserPromptSubmit', onPrompt).catch(($, e, next) => next(e))
  }
  on('command.run', { command: COMMAND }, onCommandRun)
  on('ui.close', onClose)
  on('ui.render', { component: 'AbovePrompt' }, onBand)
  on('ui.render', { component: 'Pane', requestId: PANE }, onPane)
}
