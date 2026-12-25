'use strict'
const fs = require('node:fs')
const path = require('node:path')
const os = require('node:os')
const net = require('node:net')
const { execFile } = require('node:child_process')
const { promisify } = require('node:util')
const { setTimeout: delay } = require('node:timers/promises')

const UUID = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/
const view = tab => /^(?:mainThreadWebview-)?claudeVSCodePanel$/.test(tab?.input?.viewType || '')

// Only an interactive, live Claude process owned by this exact extension host.
async function owner(pid, id) {
  const dir = process.env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), '.claude')
  const file = path.join(dir, 'sessions', pid + '.json')
  const meta = JSON.parse(await fs.promises.readFile(file, 'utf8'))
  if (meta.sessionId !== id || meta.pid !== pid || meta.kind !== 'interactive' ||
      meta.entrypoint !== 'claude-vscode') return false
  const { stdout } = await promisify(execFile)('/bin/ps', ['-p', String(pid), '-o', 'ppid=,comm='],
    { timeout: 1000, maxBuffer: 4096 })
  const match = stdout.trim().match(/^(\d+)\s+(.+)$/)
  return !!match && Number(match[1]) === process.pid && /^claude(?:\.exe)?$/.test(path.basename(match[2]))
}

async function focus(api, req, check = owner, alive = () => true) {
  if (!req || req.host !== process.pid || !Number.isSafeInteger(req.pid) || req.pid < 2 ||
      typeof req.session !== 'string' || !UUID.test(req.session) || req.session.length !== 36 ||
      !await check(req.pid, req.session)) return 'stale'
  if (!alive()) return 'expired'
  if (!api.extensions.getExtension('anthropic.claude-code')?.isActive) return 'inactive'
  await api.commands.executeCommand('workbench.action.focusWindow')
  if (!alive()) return 'expired'
  // Fixed command and a validated session ID. No prompt or arbitrary command input.
  await api.commands.executeCommand('claude-vscode.editor.open', req.session)
  for (let i = 0; i < 24 && alive(); i++) {
    const w = api.window
    if (w.state.focused && view(w.tabGroups.activeTabGroup.activeTab)) {
      return 'focused'
    }
    await delay(75)
  }
  return api.window.state.focused ? 'tab-unconfirmed' : 'background'
}

function activate(context, vscode, dir) {
  const endpoint = path.join(dir, process.pid + '.sock')
  if (Buffer.byteLength(endpoint) >= 104) return
  try {
    if (!fs.lstatSync(endpoint).isSocket()) return
    fs.unlinkSync(endpoint)
  } catch (err) { if (err.code !== 'ENOENT') return }
  let busy = false
  const server = net.createServer(socket => {
    socket.setTimeout(5000, () => socket.destroy())
    socket.on('error', () => socket.destroy())
    if (busy) return socket.end('busy\n')
    let raw = ''
    const read = async chunk => {
      raw += chunk
      if (raw.length > 256) return socket.destroy()
      if (!raw.includes('\n')) return
      socket.off('data', read)
      if (busy) return socket.end('busy\n')
      busy = true
      try {
        const result = await focus(vscode, JSON.parse(raw), owner, () => !socket.destroyed)
        if (!socket.destroyed) socket.end(result + '\n')
      } catch {
        if (!socket.destroyed) socket.end('failed\n')
      } finally { busy = false }
    }
    socket.on('data', read)
  })
  server.on('error', () => console.warn('Agent Dock: local window bridge unavailable'))
  server.listen(endpoint)
  context.subscriptions.push({ dispose() { server.close() } })
}

module.exports = {activate, focus}
