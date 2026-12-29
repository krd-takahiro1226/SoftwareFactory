const el = id => document.getElementById(id)
let selected, key, timer
async function api(body) {
  const res = await fetch('/api', {method:'POST',headers:{Authorization:key,'Content-Type':'application/json'},body:JSON.stringify(body)})
  const data = await res.json()
  if (!res.ok) throw Error(data.error)
  return data
}
function node(parent,tag,text) {
  const item=document.createElement(tag)
  item.textContent=text
  parent.append(item)
  return item
}
async function load() {
  clearTimeout(timer)
  el('error').textContent=''
  const main=el('main'), nav=el('projects')
  try {
    const {projects,phases,review}=await api({})
    main.replaceChildren()
    nav.replaceChildren()
    node(nav,'small',review?'承認者':'閲覧専用')
    selected ||= Object.keys(projects)[0]
    for(const [name,s] of Object.entries(projects)) {
      const b=node(nav,'button',name+(s.status==='PENDING_REVIEW'?' ・レビュー待ち':''))
      b.onclick=()=>{selected=name;load()}
      if(name===selected)b.className='active'
    }
    const s=projects[selected]
    if(!s)return
    const card=node(main,'section','')
    node(card,'small',selected+' / v'+s.version+' / '+s.mode+' / '+s.status)
    node(card,'h2',s.spec.prd)
    const progress=node(card,'progress','')
    progress.max=phases.length
    progress.value=s.phase
    node(card,'p',phases.map((p,i)=>i===s.phase?'【'+p+'】':p).join(' → '))
    if(s.error)node(card,'p',s.error)
    if(s.status==='REVISION')node(card,'p','仕様修正待ち。端末で draft を再実行してください。')
    if(s.status==='READY')timer=setTimeout(load,3000)
    if(s.status==='PENDING_REVIEW') {
      const r=s.reviews.at(-1)
      const box=node(main,'section','')
      box.id='review'
      node(box,'h2',r.type+' Review ・ '+phases[r.phase])
      node(box,'pre','対象 '+r.hash+'\n要確認 '+s.flags.join(' / '))
      if(review){
        const form=node(box,'form','')
        for(const [id,label] of [['user','承認者名'],['comment','コメント']]){
          const input=node(form,'input','')
          input.id=id;input.placeholder=label
        }
        for(const [id,label,status] of [['approve','承認','APPROVED'],['changes','修正要求','CHANGES_REQUESTED'],['reject','却下','REJECTED']]){
          const b=node(form,'button',label)
          b.id=id;b.type='button'
          b.onclick=async()=>{
            try {
              await api({project:selected,id:r.id,user:el('user').value,comment:el('comment').value,status})
              await load()
            }catch(e){el('error').textContent=e.message}
          }
        }
        form.onsubmit=e=>e.preventDefault()
      }
    }
    for(const [label,value,open] of [
      ['要求・業務ルール・設計',s.spec,s.phase<2],['Gherkin',s.gherkin,s.phase===2],
      ['タスク',s.spec.tasks],['Behavior Diff ・ 未検証',{...s.diff,実行確認:s.verified,残存リスク:s.residual},s.phase>=11],
      ['独立評価（推測）',s.evaluation],['品質ゲート',{Red:s.red,Verification:s.results,Refactor:s.refactor,統合:s.integration}],
      ['実行設定・入力ハッシュ',{今回:s.config,前回:s.baseline?.config,入力:s.files,前回入力:s.baseline?.files}],['エージェント履歴',s.history],['承認履歴',s.reviews]
    ]) {
      const d=node(main,'details','')
      d.open=!!open
      node(d,'summary',label)
      node(d,'pre',typeof value==='string'?value:JSON.stringify(value??[],null,2))
    }
  }catch(e){main.replaceChildren();nav.replaceChildren();el('error').textContent=e.message}
}
el('access').onsubmit=e=>{e.preventDefault();key=el('key').value;load()}
