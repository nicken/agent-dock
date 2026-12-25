window.__ModuleLoader__.load({
  id: 'dsh-agent-dock',
  factory: () => {
    // Observe the same status model as the desktop sidebar. No approval handler.
    const inject = ['sessions', 'workspaces', 'uiWorkspace', 'uiSession', 'uiSession.sessionStatus']

    function apply(ctx) {
      const status = ctx.uiSession.sessionStatus
      const workspaces = ctx.workspaces.list
      const pending = new Map()
      let active = true, busy = false, dirty = false, receipt, opening
      const ids = () => {
        const snapshot = workspaces.getSnapshot()
        const set = new Set(snapshot.items.flatMap(item => item.sessionIds))
        for (const id of snapshot.archivedSessionIds) set.delete(id)
        return set
      }
      function snapshot() {
        const states = status.getSnapshot()
        const rows = []
        const current = ids()
        for (const id of current) {
          const row = states.get(id)
          const request = row?.pendingInteraction
          if (!request) pending.delete(id)
          if (request && pending.get(id)?.key !== request.key) {
            pending.set(id, {key:request.key, notice: crypto.randomUUID()})
          }
          const phase = request ? (request.kind === 'approval' ? 'approval' : 'input')
            : row?.running ? 'running' : ''
          if (phase) rows.push({id, phase, notice:pending.get(id)?.notice})
        }
        for (const id of pending.keys()) if (!current.has(id)) pending.delete(id)
        return {ids:[...current], rows, receipt}
      }
      async function select({id, nonce, until}) {
        if (!ids().has(id) || Date.now() >= until || opening === nonce) return
        opening = nonce
        ctx.uiWorkspace.openSession(id)
        while (active && opening === nonce && Date.now() < until && ids().has(id)) {
          const row = ctx.sessions.list.getSnapshot().byId[id]
          if (row?.retainedBy?.mainView > 0 && ctx.sessions.binding(id)?.session.getSnapshot().openState === 'open'
              && document.hasFocus()) {
            receipt = {id, nonce}
            sync()
            return
          }
          await new Promise(resolve => setTimeout(resolve, 75))
        }
      }
      async function sync() {
        if (!active) return
        if (busy) { dirty = true; return }
        busy = true
        try {
          const response = await fetch('/agent-dock/v1/status', {
            method:'POST', credentials:'same-origin', redirect:'error', signal:AbortSignal.timeout(3500),
            headers:{'Content-Type':'application/json', 'X-Agent-Dock':'1'},
            body:JSON.stringify(snapshot())
          })
          if (!response.ok || !active) return
          const command = await response.json()
          if (command?.nonce && active) void select(command).catch(() => {})
        } catch { /* A host reload must not affect the session. */ }
        finally {
          busy = false
          if (dirty) { dirty = false; void sync() }
        }
      }
      ctx.effect(() => {
        const off = [status.subscribe(sync), workspaces.subscribe(sync)]
        const timer = setInterval(sync, 900)
        void sync()
        return () => { active = false; clearInterval(timer); off.forEach(fn => fn()) }
      }, 'Agent Dock: local session status')
    }
    return {inject, apply}
  }
})
