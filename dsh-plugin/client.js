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
      let requested = []
      function labels(wanted) {
        const byId = ctx.sessions.list.getSnapshot().byId
        const result = []
        const leaf = value => typeof value === 'string' ? value.split(/[\\/]/).filter(Boolean).pop() : ''
        for (const workspace of workspaces.getSnapshot().items) {
          for (const id of workspace.sessionIds) {
            if (!wanted.delete(id)) continue
            const session = byId[id]
            const project = leaf(workspace.title?.trim()) || leaf(workspace.path) || leaf(session?.cwd)
            // Never use displayTitle (it may fall back to an ID), messages or full paths.
            result.push({id, title:session?.title?.slice(0, 200), project:project?.slice(0, 96)})
          }
        }
        return result
      }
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
        // The host can request a late title for a short or already completed turn.
        const wanted = new Set(requested.filter(id => current.has(id)))
        for (const item of rows) wanted.add(item.id)
        return {ids:[...current], rows, receipt, labels:labels(wanted)}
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
          requested = Array.isArray(command?.labelsFor) ? command.labelsFor : []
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
