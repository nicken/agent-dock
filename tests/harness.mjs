import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import {Readable} from 'node:stream'
import {randomUUID, webcrypto} from 'node:crypto'
import {setImmediate as turn} from 'node:timers/promises'
import vm from 'node:vm'
import {apply} from '../dsh-plugin/index.js'

const home = fs.mkdtempSync(path.join(os.tmpdir(),'dock-dsh-'))
process.env.USERPROFILE = process.env.HOME = home
assert.equal(os.homedir(), home)
const dir = path.join(home, '.agent-dock', 'harness')
fs.mkdirSync(dir, {recursive:true})
const file = name => path.join(dir,name+'.json')
const put = (name, data) => fs.writeFileSync(file(name),JSON.stringify(data))
const read = name => JSON.parse(fs.readFileSync(file(name)))
const effects = []
const effect = fn => effects.push(fn())
let route, event, client, tick, publish, selected
try {
  put('enabled',{})
  apply({effect, webServer:{register(r) { route = r }}, on(k, fn) {
    assert.equal(k, 'session/event')
    event = fn
  }})
  assert.equal(route.auth,'required')
  const post = async (body, kind='owner') => {
    const req = Readable.from([body])
    req.method = 'POST'
    req.headers = {'x-agent-dock':'1','content-type':'application/json'}
    let code, result
    await route.handler(req, {setHeader(){},writeHead(c){code = c; return this},end(data){result=data}},
                        {principal:{kind}})
    return {ok:code===200, json:async()=>JSON.parse(result)}
  }
  assert.equal((await post('{}','guest')).ok,false)
  const id = 'session-'+randomUUID(), other = randomUUID()
  const status = new Map()
  let archivedSessionIds = []
  const byId = {[id]:{retainedBy:{},title:'测试标题',cwd:'/hidden/agent',prompt:'not-for-dock'},
                [other]:{title:'idle-history'}}
  const workspace = {sessionIds:[id,other], title:'桌面助手', path:'C:\\hidden\\demo'}
  let sent
  vm.runInNewContext(fs.readFileSync('dsh-plugin/client.js','utf8'), {
    window:{__ModuleLoader__:{load(o){client=o.factory()}}}, document:{hasFocus:()=>true},
    setInterval(fn){ tick=fn }, clearInterval(){}, crypto:webcrypto, AbortSignal, setTimeout,
    fetch(url,options) { assert.equal(url,route.path); sent=options.body; return post(sent) }
  })
  client.apply({effect,
    sessions:{list:{getSnapshot:()=>({byId})},binding:()=>({session:{getSnapshot:()=>({openState:'open'})}})},
    uiWorkspace:{openSession(sid){selected=sid; byId[sid].retainedBy.mainView=1}},
    workspaces:{list:{getSnapshot:()=>({items:[workspace],archivedSessionIds}),subscribe(){return ()=>{}}}},
    uiSession:{sessionStatus:{getSnapshot:()=>status,subscribe(fn){publish=fn;return ()=>{}}}}
  })
  await turn()
  assert.deepEqual(read('live').rows,[])
  const start = () => event({id},{type:'turn/start'})
  const end = kind => event({id},{type:'turn/end',data:{reason:{kind}}})
  start()
  const row = () => read('live').rows[0]
  assert.equal(row().phase,'running')
  const pending = async (kind,key) => {
    status.set(id,{running:true,pendingInteraction:{kind,key,text:'private'}})
    await publish()
  }
  await pending('approval','secret-key')
  assert.equal(row().phase,'approval')
  assert.equal(row().title, '测试标题')
  assert.equal(row().project, '桌面助手')
  assert.doesNotMatch(sent,/not-for-dock|hidden|idle-history/)
  workspace.title = ''
  byId[id].title = '更新\n标题'
  const stamp = row().stamp
  const {notice} = row()
  await tick()
  assert.equal(row().notice, notice)
  assert.equal(row().title,'更新 标题')
  assert.equal(row().stamp,stamp)
  assert.equal(row().project,'demo')
  await pending('approval','second')
  assert.notEqual(row().notice,notice)
  await pending('user-question','another')
  assert.equal(row().phase,'input')
  assert.doesNotMatch(fs.readFileSync(file('live'),'utf8'),/secret-key|private|another/)
  const req = {instance:read('live').host, id, turn:row().turn, nonce:randomUUID(), until:Date.now()+5000}
  for (const bad of [{id:other},{instance:randomUUID()},{turn:randomUUID()},{until:0}]) {
    put('request',{...req,...bad})
    await tick()
    assert.equal(selected,undefined)
  }
  put('request',req)
  await tick()
  await turn()
  assert.equal(selected,id)
  assert.equal(read('reply').nonce,req.nonce)
  status.set(id,{running:true})
  await publish()
  assert.equal(row().phase,'running')
  end('completed')
  assert.equal(row().title,'更新 标题')
  status.clear()
  byId[id].title = '完成后的标题'
  await tick()
  assert.equal(row().title,'完成后的标题')
  assert.equal(row().phase,'completed')
  await tick()
  assert.equal(row().phase,'completed')
  start()
  assert.notEqual(row().turn, req.turn)
  end('aborted')
  assert.equal(row().phase,'interrupted')
  start()
  end('error')
  assert.equal(row().phase,'failed')
  archivedSessionIds=[id]
  await tick()
  assert.deepEqual(read('live').rows,[])
  console.log('Harness real plugin + simulated desktop status, approvals, focus and end events OK')
} finally {
  for (const dispose of effects) dispose?.()
  fs.rmSync(home,{recursive:true,force:true})
}
