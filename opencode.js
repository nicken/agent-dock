// Agent Dock v2. Only persist pending request identifiers, never request payloads.
import { Plugin } from "@opencode/plugin"
import { mkdirSync, writeFileSync, rmSync } from "node:fs"
import { homedir } from "node:os"
import { join } from "node:path"

const wait = join(homedir(), ".agent-dock", "wait")
const types = ["permission.asked", "permission.replied", "form.created", "form.replied", "form.cancelled"]
function observe({type, data}) {
  const src = data?.form ?? data
  const sid = src?.sessionID
  const id = src?.requestID ?? src?.id
  if (![sid, id].every(x => typeof x === "string" && /^[a-zA-Z0-9_-]{1,128}$/.test(x))) return
  const phase = type.startsWith("permission.") ? "approval" : "input"
  const path = join(wait, [sid, phase, id].join("."))
  if (type === "permission.asked" || type === "form.created") {
    mkdirSync(wait, {recursive: true, mode: 0o700})
    writeFileSync(path, "", {flag: "wx", mode: 0o600})
  } else {
    rmSync(path, {force: true})
  }
}

export default Plugin.define({
  id: "local.agent-dock",
  async setup(ctx) {
    const controller = new AbortController()
    void (async () => {
      for await (const event of ctx.event.subscribe({types, signal: controller.signal})) {
        try { observe(event) } catch { /* duplicate or unavailable local storage */ }
      }
    })().catch(() => {})
    return () => controller.abort()
  }
})
