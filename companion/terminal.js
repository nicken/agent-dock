'use strict'
const fs = require('node:fs')
const path = require('node:path')
const net = require('node:net')
const {execFile} = require('node:child_process')
const {promisify} = require('node:util')
const {setTimeout: delay} = require('node:timers/promises')

async function matchesDevice(pid, device) {
  const {stdout} = await promisify(execFile)('/bin/ps', ['-p', String(pid), '-o', 'tty='],
    {timeout: 800, maxBuffer: 1024})
  return stdout.trim() === device
}

async function focus(api, terminal, pid, device, check = matchesDevice, alive = () => true) {
  const w = api.window
  const present = () => alive() && w.terminals.includes(terminal)
  if (!/^ttys\d+$/.test(device) || !present() || await terminal.processId !== pid ||
      !await check(pid, device) || !present()) return 'stale'
  await api.commands.executeCommand('workbench.action.focusWindow')
  if (!present()) return 'stale'
  terminal.show(false)
  for (let i = 0; i < 25; i++) {
    if (!present()) return 'stale'
    if (w.state.focused && w.activeTerminal === terminal && await terminal.processId === pid) {
      return 'focused'
    }
    await delay(70)
  }
  return w.state.focused ? 'terminal-unconfirmed' : 'background'
}

function register(api, dir, terminal, pid) {
  const endpoint = path.join(dir, process.pid + '-' + pid + '.sock')
  if (Buffer.byteLength(endpoint) >= 104) return
  try {
    if (!fs.lstatSync(endpoint).isSocket()) return
    fs.unlinkSync(endpoint)
  } catch (err) { if (err.code !== 'ENOENT') throw err }
  let busy = false
  const server = net.createServer(socket => {
    socket.setTimeout(4000, () => socket.destroy())
    socket.on('error', () => socket.destroy())
    let raw = ''
    const read = async data => {
      raw += data
      if (raw.length > 32) return socket.destroy()
      if (!raw.includes('\n')) return
      socket.off('data', read)
      if (busy) return socket.end('busy\n')
      busy = true
      try {
        const reply = await focus(api, terminal, pid, raw.trim(), matchesDevice, () => !socket.destroyed)
        if (!socket.destroyed) socket.end(reply + '\n')
      } catch {
        if (!socket.destroyed) socket.end('failed\n')
      } finally { busy = false }
    }
    socket.on('data', read)
  })
  server.on('error', () => console.warn('Agent Dock terminal endpoint unavailable'))
  server.listen(endpoint)
  return server
}

function activate(context, api, dir) {
  const servers = new Map()
  let closed = false
  function remove(terminal) {
    servers.get(terminal)?.server?.close()
    servers.delete(terminal)
  }
  async function update(terminal) {
    try {
      const pid = await terminal.processId
      if (closed || !api.window.terminals.includes(terminal) || !Number.isSafeInteger(pid) || pid < 2) return
      if (servers.get(terminal)?.pid === pid) return
      remove(terminal)
      servers.set(terminal, {pid, server:register(api, dir, terminal, pid)})
    } catch { console.warn('Agent Dock could not register a terminal') }
  }
  context.subscriptions.push(api.window.onDidOpenTerminal(update),
    api.window.onDidCloseTerminal(remove),
    api.window.onDidChangeActiveTerminal(t => { if (t) void update(t) }),
    { dispose() { closed = true; for (const t of servers.keys()) remove(t) } })
  for (const t of api.window.terminals) void update(t)
}
module.exports = {activate, focus}
