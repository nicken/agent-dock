import {strict as assert} from 'node:assert'
import bridge from '../companion/terminal.js'
const calls = []
const first = {processId:Promise.resolve(50),show(){ throw new Error('wrong tab') }}
const second = {processId:Promise.resolve(51),show(preserve) {
  calls.push(['show',preserve])
  api.window.activeTerminal = this
}}
const api = {
  window:{terminals:[first,second],activeTerminal:first,state:{focused:false}},
  commands:{executeCommand: async name => { calls.push(name); api.window.state.focused = true }}
}
const valid = (pid,tty) => pid===51 && tty==='ttys002'
for (const [pid,tty] of [[50,'ttys002'],[51,'ttys001'],[51,'ttys002;exit']]) {
  assert.equal(await bridge.focus(api,second,pid,tty,valid),'stale')
}
assert.equal(await bridge.focus(api,second,51,'ttys002',valid,()=>false),'stale')
assert.equal(calls.length,0)
assert.equal(await bridge.focus(api,second,51,'ttys002',valid),'focused')
assert.equal(api.window.activeTerminal,second)
assert.deepEqual(calls,['workbench.action.focusWindow',['show',false]])
api.window.terminals = [first]
assert.equal(await bridge.focus(api,second,51,'ttys002',valid),'stale')
assert.equal(calls.length,2)
console.log('VS Code terminal focus, stale device and closed tab OK')
