'use strict'
const fs = require('node:fs')
const path = require('node:path')
const os = require('node:os')
const editor = require('./window')
const terminal = require('./terminal')

function activate(context) {
  if (process.platform !== 'darwin') return
  const api = require('vscode')
  if (!api.workspace.isTrusted || api.env.remoteName) return
  const dir = path.join(os.homedir(), '.agent-dock', 'companion')
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 })
  const attrs = fs.lstatSync(dir)
  if (!attrs.isDirectory() || attrs.uid !== process.getuid() || attrs.mode & 0o077) return
  editor.activate(context, api, dir)
  terminal.activate(context, api, dir)
}
module.exports = {activate}
