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
function details(parent, label, data) {
  const section=node(parent,'details','')
  node(section,'summary',label)
  node(section,'pre',JSON.stringify(data,null,2))
}
function evalTable(parent,trials) {
  if(!trials?.length) return
  const section=node(parent,'details','')
  node(section,'summary','Factory Eval ・ '+trials[0].runner+' ・ '+trials.length+' 構成')
  const table=node(section,'table','')
  const header=node(table,'tr','')
  for(const title of ['構成','取得','影響','成功','回帰検出','変異検出','介入','秒'])node(header,'th',title)
  for(const t of trials) {
    const row=node(table,'tr','')
    for(const value of [t.mode,t.recall==null?'—':t.recall*100+'%',t.impact==null?'—':t.impact*100+'%',t.success,t.regression??'—',t.mutation??'—',t.human,t.seconds==null?'—':t.seconds.toFixed(2)])node(row,'td',value)
  }
  details(section,'試行別の利用量と判定',trials)
}
function knowledge(main,s,trials) {
  const graph=s.insights
  const section=node(main,'section','')
  section.id='knowledge'
  node(section,'h2','知識と検証')
  evalTable(section,trials)
  if(!graph) {
    node(section,'p','実装開始後に取得根拠と履歴を表示します。')
    return
  }
  node(section,'small','実装時点の記録 ・ '+(graph.commit||'未コミット')+' ・ '+graph.nodes.length+' / '+graph.total+' 件')
  const packets=s.history.filter(x=>x.packet).map(x=>x.packet)
  details(section,'Context Packet ・ 取得理由と文字数',packets)
  details(section,'変更影響範囲の候補',graph.impact)
  details(section,'過去の失敗',graph.nodes.filter(x=>['Incident','Verification Failure'].includes(x.kind)))
  details(section,'Factory改善案 ・ 未適用',graph.learning)
  node(section,'h3','要求・テスト・コードの関連')
  const search=node(section,'input','')
  search.placeholder='ID・ファイル・種類で絞り込み'
  const list=node(section,'div','')
  const result=node(section,'div','')
  function inspect(id) {
    const current=graph.nodes.find(n=>n.id===id)
    result.replaceChildren()
    node(result,'h3',id)
    if(current)node(result,'pre',JSON.stringify(current,null,2))
    for(const edge of graph.edges.filter(e=>e.src===id||e.dst===id)){
      const other=edge.src===id?edge.dst:edge.src
      const link=node(result,'button',(edge.src===id?'→ ':'← ')+edge.kind+' '+other)
      link.onclick=()=>inspect(other)
      details(result,'関連の根拠',edge)
    }
  }
  search.oninput=()=>{
    list.replaceChildren()
    for(const row of graph.nodes.filter(n=>(n.id+' '+n.kind+' '+n.text).includes(search.value)).slice(0,20)){
      node(list,'button',row.kind+' '+row.id).onclick=()=>inspect(row.id)
    }
  }
  search.oninput()
}
async function load() {
  clearTimeout(timer)
  el('error').textContent=''
  const main=el('main'), nav=el('projects')
  try {
    const {projects,phases,review,trials}=await api({})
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
    if(!s){evalTable(main,trials);return}
    const card=node(main,'section','')
    node(card,'small',selected+' / v'+s.version+' / '+s.mode+' / '+s.status)
    node(card,'h2',s.spec.prd)
    if(s.readonly){
      const r=s.normalReview
      if(r) {
        const box=node(main,'section','');box.id='review'
        node(box,'h2',r.phase+' Review')
        node(box,'pre','対象 '+r.id)
        details(box,'仕様・設計・テスト・審査証跡',{spec:s.spec,design:s.design,cases:s.cases,assessment:s.assessment,config:s.config,candidate:s.candidateHash,actualRisk:s.actualRisk,results:s.results})
        if(review) {
          const user=node(box,'input','');user.placeholder='承認者名'
          const comment=node(box,'input','');comment.placeholder='コメント'
          for(const [label,status] of [['承認','APPROVED'],['修正要求','CHANGES_REQUESTED'],['却下','REJECTED']]) {
            const b=node(box,'button',label)
            b.onclick=async()=>{try {
              await api({project:selected,id:r.id,user:user.value,comment:comment.value,status})
              await load()
            }catch(e){el('error').textContent=e.message}}
          }
        }
      }
      node(card,'p','決裁後は端末で develop --resume を実行してください。')
      knowledge(main,s,trials);details(main,'仕様',s.spec);return
    }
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
      node(box,'pre','対象 '+r.hash+'\n要確認 '+[...s.flags,...(s.actualRisk||[])].join(' / '))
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
    knowledge(main,s,trials)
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
