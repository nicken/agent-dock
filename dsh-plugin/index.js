// Host adapter for the desktop profile. Never register an approval decision.
import fs from 'node:fs'
import path from 'node:path'
import os from 'node:os'
import { randomUUID } from 'node:crypto'

export const inject = ['webServer', 'sessions']
const valid = id => typeof id === 'string' && /^(?:session-)?[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(id)
const token = t => typeof t === 'string' && /^[a-f0-9-]{32,36}$/.test(t)
const ended = new Set(['completed', 'failed', 'interrupted'])

export function apply(ctx) {
  const root = path.join(os.homedir(), '.agent-dock', 'harness')
  const host = randomUUID()
  const sessions = new Map()
  const labels = new Map()
  function clean(value, limit) {
    if (typeof value !== 'string') return ''
    const text = value.replace(/[\s\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]+/gu, ' ').trim()
    return valid(text) ? '' : Array.from(text).slice(0, limit).join('')
  }
  let visible = new Set(), lastClient = 0, lastWrite = 0, previous, enabled = true
  const file = name => path.join(root, name + '.json')
  function safe() {
    try {
      return !fs.lstatSync(path.dirname(root)).isSymbolicLink() && fs.lstatSync(root).isDirectory()
        && fs.lstatSync(file('enabled')).isFile()
    } catch { return false }
  }
  function write(name, data) {
    const tmp = file(randomUUID())
    try {
      fs.writeFileSync(tmp, JSON.stringify(data), {mode:0o600, flag:'wx'})
      fs.renameSync(tmp, file(name))
    } catch { try { fs.unlinkSync(tmp) } catch {} }
  }
  if (safe()) write('host', {host, at:Date.now()})
  function publish() {
    const now = Date.now()
    if (!enabled || now - lastClient > 8000 || !safe()) return
    const rows = []
    for (const [id, row] of sessions) {
      if (ended.has(row.phase) && now - row.stamp > 900000) sessions.delete(id)
      else if (visible.has(id)) rows.push({...row, ...labels.get(id)})
    }
    for (const id of labels.keys()) {
      if (!sessions.has(id) || !visible.has(id)) labels.delete(id)
    }
    const key = JSON.stringify(rows)
    if (previous === key && now - lastWrite < 2500) return
    previous = key
    lastWrite = now
    write('live', {host, at:now, rows})
  }
  ctx.on('session/event', (session, event) => {
    if (!enabled || !valid(session.id) || !['turn/start','turn/end'].includes(event.type)) return
    const id = session.id
    const stamp = Date.now()
    const old = sessions.get(id)
    if (event.type === 'turn/start') {
      sessions.set(id, {id, turn:randomUUID(), phase:'running', stamp})
    } else {
      const kind = event.data?.reason?.kind
      const phase = kind === 'completed' ? 'completed' : kind === 'aborted' ? 'interrupted' : 'failed'
      sessions.set(id, {id, turn:old?.turn ?? randomUUID(), phase, stamp})
    }
    publish()
  })
  function exchange(data) {
    if (!safe() || !enabled || !Array.isArray(data.ids) || !Array.isArray(data.rows)) return {}
    lastClient = Date.now()
    visible = new Set(data.ids.filter(valid))
    const live = new Set()
    for (const {id, phase, notice} of data.rows) {
      if (!visible.has(id) || !['running','approval','input'].includes(phase)) continue
      live.add(id)
      const old = sessions.get(id)
      if (old && ended.has(old.phase)) continue // Only a new turn/start may supersede a terminal event.
      const key = phase !== 'running' && token(notice) ? notice : ''
      if (old?.phase !== phase || old?.notice !== key) {
        sessions.set(id, {id, phase, notice:key, stamp:Date.now(), turn:old?.turn ?? randomUUID()})
      }
    }
    for (const [id, row] of sessions) {
      if (!live.has(id) && !ended.has(row.phase) && lastClient - row.stamp > 3500) sessions.delete(id)
    }
    for (const label of Array.isArray(data.labels) ? data.labels : []) {
      if (!label || !visible.has(label.id) || !sessions.has(label.id)) continue
      const title = clean(label.title, 160)
      const project = clean(label.project, 80)
      labels.set(label.id, {title, project: /[\\/]/.test(project) ? '' : project})
    }
    publish()
    const labelsFor = [...sessions.keys()].filter(id => visible.has(id))
    return {labelsFor, ...pendingCommand(data)}
  }
  function pendingCommand(data) {
    try {
      const stat = fs.lstatSync(file('request'))
      if (!stat.isFile() || stat.size > 1024) return {}
      const {id, nonce, until, instance, turn} = JSON.parse(fs.readFileSync(file('request'), 'utf8'))
      if (instance !== host || !visible.has(id) || !token(nonce) || sessions.get(id)?.turn !== turn
          || !Number.isSafeInteger(until) || until <= lastClient || until > lastClient + 6500) return {}
      if (data.receipt?.nonce === nonce && data.receipt.id === id) {
        write('reply', {id, nonce, host})
        return {}
      }
      return {id, nonce, until}
    } catch { return {} }
  }
  ctx.effect(() => ctx.webServer.register({
    kind:'exact', path:'/agent-dock/v1/status', auth:'required',
    handler: async (req, res, peer) => {
      res.setHeader('cache-control','no-store')
      if (peer?.principal?.kind !== 'owner' || req.method !== 'POST' || req.headers['x-agent-dock'] !== '1'
          || req.headers['content-type'] !== 'application/json'
          || (req.headers['sec-fetch-site'] && req.headers['sec-fetch-site'] !== 'same-origin')) {
        res.writeHead(403).end()
        return
      }
      try {
        let raw = ''
        req.setEncoding('utf8')
        for await (const chunk of req) {
          raw += chunk
          if (raw.length > 524288) throw new Error()
        }
        const result = exchange(JSON.parse(raw))
        res.writeHead(200, {'content-type':'application/json'}).end(JSON.stringify(result))
      } catch { res.writeHead(400).end() }
    }
  }), 'Agent Dock: owner-only status endpoint')
  ctx.effect(() => () => { enabled = false }, 'Agent Dock: stop')
}
