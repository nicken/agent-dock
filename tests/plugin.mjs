import assert from "node:assert/strict"
import {readFileSync, mkdtempSync, readdirSync, rmSync} from "node:fs"
import {tmpdir} from "node:os"
import {join} from "node:path"
import {setImmediate} from "node:timers/promises"

const root = mkdtempSync(join(tmpdir(), "agent-dock-test-"))
try {
  const source = readFileSync("opencode.js", "utf8")
    .replace('import { Plugin } from "@opencode/plugin"', "const Plugin = {define: x => x}")
    .replace("homedir()", JSON.stringify(root))
  const {default: plugin} = await import("data:text/javascript;base64," + Buffer.from(source).toString("base64"))
  const wait = join(root, ".agent-dock", "wait")
  const files = () => readdirSync(wait).sort()
  const data = {sessionID:"ses_test", id:"req_1", message:"do not persist"}
  let signal, done = false
  async function* subscribe(options) {
    signal = options.signal
    yield {type:"permission.asked",data}
    yield {type:"permission.asked",data}
    yield {type:"form.created",data:{form:{...data,id:"f_2"}}}
    assert.deepEqual(files(),["ses_test.approval.req_1","ses_test.input.f_2"])
    yield {type:"permission.replied",data:{sessionID:data.sessionID,requestID:data.id}}
    yield {type:"form.cancelled",data:{...data,id:"f_2"}}
    assert.deepEqual(files(),[])
    done = true
  }
  const stop = await plugin.setup({event:{subscribe}})
  await setImmediate()
  assert.ok(done)
  stop()
  assert.ok(signal.aborted)
  console.log("OpenCode event lifecycle OK")
} finally {
  rmSync(root,{recursive:true,force:true})
}
