// Standalone real-browser test. All decisions belong to a disposable fake project.
const {chromium} = require('playwright')
const {spawn,execFileSync} = require('node:child_process')
const {createInterface} = require('node:readline')
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')

async function test(){
  const cwd=fs.mkdtempSync(require('node:os').tmpdir()+'/factory-browser-')
  const cli=path.resolve('workflow/factory.py')
  const draft=()=>execFileSync('python3',[cli,'draft','demo','負数とゼロを加算','--mode','fake'],{cwd})
  let server,browser
  try {
    for(const dir of ['sample','approved','tasks'])fs.cpSync(dir,path.join(cwd,dir),{recursive:true})
    draft()
    browser=await chromium.launch()
    server=spawn('python3',[cli,'serve','--port','0'],{cwd,stdio:['ignore','pipe','inherit']})
    const lines=createInterface({input:server.stdout})[Symbol.asyncIterator]()
    const url=(await lines.next()).value
    const reviewer=(await lines.next()).value.split(' ')[1]
    const viewer=(await lines.next()).value.split(' ')[1]
    const page=await browser.newPage()
    await page.goto(url)
    async function login(key){
      await page.fill('#key',key)
      await page.click('#login')
    }
    await login(viewer)
    await page.getByText('閲覧専用').waitFor()
    assert.equal(await page.locator('#approve').count(),0)
    await login(reviewer)
    await page.click('#approve')
    await page.locator('#error').getByText(/承認者名/).waitFor()
    for(const op of ['reject','changes']){
      await page.fill('#user','テスト')
      await page.click('#'+op)
      await page.getByText(/仕様修正待ち/).waitFor()
      draft()
      await login(reviewer)
    }
    for(const stage of ['要求整理','要件定義','受入仕様定義']){
      await page.locator('#review').getByText(new RegExp(stage)).waitFor()
      await page.fill('#user','テスト')
      await page.click('#approve')
    }
    await page.locator('#review').getByText(/リリース判定/).waitFor({timeout:1800000})
    await page.fill('#user','テスト')
    await page.click('#approve')
    await page.locator('main small').filter({hasText:'COMPLETED'}).waitFor({timeout:1800000})
    const state=JSON.parse(fs.readFileSync(path.join(cwd,'.factory/projects/demo/project.json')))
    assert.ok(state.history.find(x=>x.packet).packet.mandatory.allowed.includes('src/lib.rs'))
    assert.ok(state.insights.learning.candidates.some(x=>x.topic==='unit'))
    await page.locator('#knowledge input').fill('R1')
    await page.getByRole('button',{name:'Requirement R1',exact:true}).click()
    await page.locator('#knowledge button').filter({hasText:'CONSTRAINS B1'}).first().click()
    await page.locator('#knowledge h3').getByText('B1',{exact:true}).or(page.locator('#knowledge h3').filter({hasText:'B1'})).first().waitFor()
    assert.equal(state.integration.length,7)
    assert.deepEqual(state.verified,['S1'])
    assert.equal(state.history.at(-3).attempts.length,2)
  } finally {
    if(browser)await browser.close()
    if(server)server.kill()
    fs.rmSync(cwd,{recursive:true,force:true})
  }
}
test()
