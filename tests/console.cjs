const {JSDOM}=require('jsdom')
const {execFileSync}=require('node:child_process')
const fs=require('node:fs'), assert=require('node:assert/strict')
const tmp=fs.mkdtempSync(require('node:os').tmpdir()+'/s2-')
function send(key,input='',origin='http://localhost'){
  const output=execFileSync('python3',['tests/http_bridge.py',tmp,key,origin],{input,encoding:'utf8',maxBuffer:16000000})
  if(key!=='draft')return JSON.parse(output.trim().split('\n').at(-1))
}
async function test(){
  send('draft')
  const dom=new JSDOM(fs.readFileSync('workflow/index.html','utf8'),{runScripts:'outside-only'})
  const w=dom.window
  w.fetch=async(url,opts)=>{
    assert.equal(url,'/api')
    const [status,data]=send(opts.headers.Authorization,opts.body)
    return {ok:status===200,json:async()=>data}
  }
  w.eval(fs.readFileSync('workflow/app.js','utf8'))
  const el=id=>w.document.getElementById(id)
  async function click(id){
    el(id).click()
    await new Promise(r=>setImmediate(r))
  }
  async function connect(token){el('key').value=token;await click('login')}
  assert.equal(send('tester','{}','http://other')[0],403)
  await connect('wrong')
  assert.match(el('error').textContent,/Forbidden/)
  await connect('viewer')
  assert.equal(el('approve'),null)
  assert.equal(w.document.querySelector('main script'),null)
  const state=()=>send('viewer','{}')[1].projects.demo
  const req=JSON.stringify({project:'demo',status:'APPROVED',id:state().reviews.at(-1).id,user:'test',comment:''})
  assert.equal(send('viewer',req)[0],409)
  await connect('tester')
  await click('approve')
  assert.match(el('error').textContent,/承認者/)
  for(const action of ['reject','changes']){
    el('user').value='tester'
    await click(action)
    assert.match(el('main').textContent,/REVISION/)
    send('draft')
    await connect('tester')
  }
  assert.equal(send('tester',req)[0],409)
  for(const stage of ['要求整理','要件定義','受入仕様定義']){
    assert.ok(el('review').textContent.includes(stage))
    assert.equal(state().results.length,0)
    el('user').value='tester'
    await click('approve')
    assert.equal(el('error').textContent,'')
  }
  assert.ok(el("review").textContent.includes("リリース判定"))
  el("user").value="tester"
  await click("approve")
  const s=state()
  assert.equal(s.status,'COMPLETED')
  assert.deepEqual(s.verified,['S1'])
  assert.equal(s.history.at(-3).attempts.length,2)
  assert.equal(s.integration.length,7)
  assert.ok(s.integration.every(g=>g.result.code===0))
  assert.match(el('main').textContent,/COMPLETED/)
  console.log('Console → review → Red → Step 1 repair → White → integration OK')
  dom.window.close()
}
test().finally(()=>fs.rmSync(tmp,{recursive:true,force:true}))
