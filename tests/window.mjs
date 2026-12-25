import {strict as assert} from 'node:assert'
import bridge from '../companion/window.js'
const req = {session:'06914eae-d6c9-4ee0-94a9-d2aafb859d32', pid:20,host:process.pid}
const calls = []
const api = {
  extensions:{getExtension: () => ({isActive:true})},
  commands:{executeCommand: async (...args) => calls.push(args)},
  window:{state:{focused:true},tabGroups:{activeTabGroup:{activeTab:{input:{viewType:'mainThreadWebview-claudeVSCodePanel'}}}}}
}
for (const change of [{host:1},{pid:0},{session:req.session+'&prompt=foo'},{session:3}]) {
  assert.equal(await bridge.focus(api,{...req,...change},()=>true),'stale')
}
assert.equal(await bridge.focus(api,req,()=>false),'stale')
assert.equal(await bridge.focus(api,req,()=>true,()=>false),'expired')
assert.equal(calls.length,0)
assert.equal(await bridge.focus(api,req,()=>true),'focused')
assert.deepEqual(calls,[['workbench.action.focusWindow'],['claude-vscode.editor.open',req.session]])
api.window.state.focused=false
assert.equal(await bridge.focus(api,req,()=>true),'background')
api.window.state.focused=true
api.window.tabGroups.activeTabGroup.activeTab=undefined
assert.equal(await bridge.focus(api,req,()=>true),'tab-unconfirmed')
console.log('VS Code focus and tab validation OK')
