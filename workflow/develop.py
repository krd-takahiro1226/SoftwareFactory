"""Step 2.6. One active delivery per checkout."""
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys

import engine as e
import project
import governance as governance
import budget
from spec import digest, require

ROOT = Path(".factory/development")
STATE = ROOT / "current.json"
SAMPLE = dict(
    requirements={"R1": "項目を登録"},
    rules={"B1": "空白のみは登録不可"},
    nonfunctional={"N1": "ローカル保存"},
    acceptance={"A1": dict(text="登録後再読込しても項目がある", refs=["R1", "B1", "N1"])},
    ui=True,
    highRisk=False,
)


def validate(spec):
    ids = set()
    for key, prefix in zip(SAMPLE, "RBNA"):
        rows = spec[key]
        require(isinstance(rows, dict) and rows, key)
        for name, value in rows.items():
            require(re.fullmatch(prefix + r"[1-9]\d*", name), name)
            text = value["text"] if prefix == "A" else value
            require(isinstance(text, str) and text.strip(), name)
        if prefix != "A":
            ids.update(rows)
    linked = set()
    for row in spec["acceptance"].values():
        refs = row["refs"]
        require(
            isinstance(refs, list) and any(x.startswith("R") for x in refs), "要求リンク不足"
        )
        linked.update(refs)
    require(
        ids == linked and all(type(spec[k]) is bool for k in ("ui", "highRisk")),
        "仕様参照不足",
    )


def snapshot(cfg):
    source, approved = [
        project.relative(cfg["task"][k]) for k in ("source", "approved")
    ]
    require(
        not source.is_relative_to(approved) and not approved.is_relative_to(source),
        "入力重複",
    )
    for path in (source, approved):
        project.check_tree(path, inputs=True)
    import context

    commit = context.head()
    entries = context.entries(cfg)
    if isinstance(entries, tuple):
        require(entries[0] == commit, "Knowledgeと入力コミット不一致")
        knowledge = digest(entries[1])
    else:
        knowledge = digest(entries)
    result = dict(
        config=digest(cfg), commit=commit, knowledge=knowledge, **e.inputs(cfg["task"])
    )
    require(context.head() == commit, "入力取得中にHEAD変更")
    return result


def draft(cfg, request, split, old):
    suites = list(old.get("suites", []))
    if old.get("status") == "COMPLETED":
        suites.append(
            dict(
                version=old["version"],
                folder=old["config"]["approved"],
                tests=old["tests"],
            )
        )
    state = dict(
        suites=suites,
        policy=governance.VERSION,
        policyFingerprint=governance.FINGERPRINT,
        schemas=governance.SCHEMAS,
        budgetKey=(old.get("budgetKey") if old.get("status") != "COMPLETED" else None)
        or digest([cfg["project"], request, old.get("version", 0)]),
        mode="codex",
        version=old.get("version", 0) + 1,
        history=[],
        results=[],
        request=request,
        baseline=snapshot(cfg),
        approvals=[],
        status="REVIEW",
    )
    if old:
        e.write(ROOT / f'v{old["version"]}.json', old)
    state.update(status="DRAFTING", pending=[])
    e.write(STATE, state)
    try:
        spec = e.session(
            state,
            "Planner",
            "日本語で要求分析、業務規則、非機能、検証可能な受入条件を定義。設計や実装はしない。"
            "Use stable R1 B1 N1 A1 style IDs. Each A references at least one R. Cover every R B N via refs. UI includes all browser apps.",
            [request, cfg["stack"], e.tree(cfg["task"]["source"]), old.get("spec")],
            SAMPLE,
        )
        validate(spec)
        require(
            spec["ui"]
            or not re.search(r"HTML|Webアプリ|ブラウザ|browser|web app", request, re.I),
            "UIの受入検証不足",
        )
    except Exception as error:
        state.update(status="BLOCKED", reason=str(error))
        e.write(STATE, state)
        raise
    state.update(
        spec=spec,
        split=split,
        seal=digest(spec),
        inputs=digest(
            [
                request,
                state["version"],
                state["baseline"],
                split,
                suites,
                state["budgetKey"],
            ]
        ),
        pending=[],
    )
    state["pending"] = governance.normal_initial(state)
    state["status"] = "REVIEW"
    e.write(STATE, state)
    return state


def show(s):
    print(s["status"], "v", s["version"], s["request"], s.get("reason", ""))
    if "spec" not in s:
        return
    print(json.dumps(s["spec"], ensure_ascii=False, indent=2))
    print("レビュー待ち", s["pending"], "証跡", STATE)
    if "coverage" not in s:
        coverage(s, {})
    print("検証", s["coverage"])
    for result in s.get("results", []):
        print("実装証跡", Path(".factory") / result["run"] / "report.json")
    if "assessment" in s:
        print("独立評価", s["assessment"])
    if "integration" in s:
        print(
            "統合",
            s["candidateHash"],
            [(g["name"], g["result"]["code"]) for g in s["integration"]],
        )


def main(args, cfg):
    ROOT.mkdir(exist_ok=True)
    recover_delivery()
    old = e.read(STATE) if STATE.exists() else {}
    if args.request or args.revise:
        request = args.request or old["request"] + "\n修正要求 " + args.revise
        require(request.strip(), "要求が必要")
        return show(
            draft(
                cfg,
                request,
                args.split or (bool(args.revise) and old.get("split", False)),
                old,
            )
        )
    require(old, "要求を指定してください")
    if "spec" not in old:
        show(old)
        require(not args.resume, "仕様生成を再提案してください")
        return
    if old["status"] == "COMPLETED":
        old = checked_view(old, cfg)
    if old["status"] not in ("COMPLETED", "REVISION"):
        try:
            guard(old, cfg)
        except ValueError as error:
            old.update(
                status="REVISION",
                reason=str(error),
                invalidated=old["approvals"],
                approvals=[],
            )
            e.write(STATE, old)
    show(old)
    if args.resume or args.pause:
        proceed(old, cfg, args)


STEPS = r"""
const {Given, When, Then, After, setDefaultTimeout} = require('@cucumber/cucumber')
const {cases, ui, entry} = require('./delivery.json')
const fs = require('node:fs')
const path = require('node:path')
const http = require('node:http')
const {execFileSync} = require('node:child_process')
setDefaultTimeout(30000)
Given(/^case (A\d+)$/, async function(id) {
  this.steps = cases[id]
  if (!ui) return
  this.errors = []
  this.trace = []
  this.browsers = []
  this.http = []
  const mime = {'.html':'text/html; charset=utf-8','.css':'text/css','.js':'text/javascript',
                '.mjs':'text/javascript','.svg':'image/svg+xml','.png':'image/png','.jpg':'image/jpeg'}
  this.server = http.createServer((req,res)=>{
    const headers = Object.keys(req.headers)
    this.http.push({method:req.method,url:req.url,headers})
    if (headers.some(h=>!['host','connection','user-agent','accept','accept-encoding','accept-language','cache-control','pragma','referer','upgrade-insecure-requests','origin'].includes(h) && !h.startsWith('sec-')) || req.headers.cookie || req.method!=='GET' || req.url.includes('?')) this.errors.push('Unexpected HTTP request '+req.url)
    const file = path.resolve('.'+new URL(req.url,'http://localhost').pathname)
    const type = mime[path.extname(file)]
    if (!file.startsWith(process.cwd()+path.sep) || !type || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
      res.writeHead(404); res.end(); return
    }
    res.setHeader('Content-Type',type)
    res.end(fs.readFileSync(file))
  })
  await new Promise((ok,fail)=>this.server.on('error',fail).listen(0,'127.0.0.1',ok))
  this.origin='http://127.0.0.1:'+this.server.address().port
  await openBrowser.call(this,fs.existsSync(entry) ? this.origin+'/'+entry : 'about:blank')
})
async function openBrowser(url, failure) {
  const browser = await require('playwright').chromium.launch()
  this.browsers.push(browser)
  const page = this.page = await browser.newPage({viewport:{width:1280,height:800}})
  page.setDefaultTimeout(4000)
  const record = {chromium:browser.version(), viewport:page.viewportSize(),requests:[]}
  this.trace.push(record)
  page.on('pageerror', e => this.errors.push(e.message))
  page.on('requestfailed', r => this.errors.push(r.url()))
  page.on('websocket', ws => this.errors.push(ws.url()))
  page.context().on('request', r => {
    record.requests.push([r.method(),r.url()])
    if (/^(https?|wss?):/.test(r.url()) && (new URL(r.url()).origin!==this.origin || r.method()!=='GET' || new URL(r.url()).search)) this.errors.push(r.url())
  })
  page.on('dialog', d => d.accept())
  if (failure) {
    record.storageFailure=failure
    await page.addInitScript(method=>{
      Storage.prototype[method]=()=>{ throw new DOMException('Storage unavailable','SecurityError') }
    },failure)
  }
  await page.goto(url)
  record.url = page.url()
}
async function step(i) {
  const [op, key, value] = this.steps[i]
  if (op === 'run') {
    this.output = execFileSync(key[0], key.slice(1), {input:value,encoding:'utf8',timeout:10000})
    return
  }
  if (op === 'stdout') {
    if (this.output.trim() !== key) throw Error('UNMET: ' + this.output)
    return
  }
  if (op === 'reload') return this.page.reload()
  if (op === 'storageError') return openBrowser.call(this,this.page.url(),key)
  if (op === 'fresh') {
    return openBrowser.call(this,this.page.url())
  }
  if (op === 'japanese') {
    const labels = [await this.page.locator('body').innerText(),await this.page.title()]
    labels.push(...await this.page.locator('input[placeholder]').evaluateAll(els=>els.map(el=>el.placeholder)))
    labels.push(...await this.page.locator('[aria-label]').evaluateAll(els=>els.map(el=>el.getAttribute('aria-label'))))
    const texts = labels.map(x=>x.trim()).filter(x=>/[a-zぁ-んァ-ヶ一-龠]/i.test(x))
    if (!texts.length || texts.some(x=>/[a-z]/i.test(x))) throw Error('UNMET: Japanese labels '+texts)
    ;(this.trace.at(-1).screens ??= []).push(labels)
    return
  }
  const el = this.page.locator(key)
  const count = await el.count()
  if (op === 'count') {
    if (count !== value) throw Error('UNMET: count ' + key + ' actual ' + count)
    return
  }
  if (!count) throw Error('UNMET: missing ' + key)
  if (op === 'exact') {
    if ((await el.innerText()) !== value) throw Error('UNMET: exact text ' + key)
    return
  }
  if (op === 'click') return el.click()
  if (op === 'fill') return el.fill(value)
  if (op === 'text') {
    if (!(await el.innerText()).includes(value)) throw Error('UNMET: text ' + key)
    return
  }
  if (op === 'visible' && !(await el.isVisible())) throw Error('UNMET: invisible ' + key)
  if (op !== 'visible') throw Error('unknown action')
}
When(/^action (\d+) .+$/, step)
Then(/^expectation (\d+) .+$/, step)
After(async function() {
  for (const browser of this.browsers || []) await browser.close()
  if (this.server) this.server.close()
  if (this.http) this.attach(JSON.stringify({http:this.http}),'application/json')
  if (this.trace) this.attach(JSON.stringify(this.trace),'application/json')
  if (this.errors?.length) throw Error(JSON.stringify(this.errors))
})
"""


def setup(ui, state):
    def run(command):
        seconds = min(240, int(budget.available(state, e.settings, "seconds")))
        require(seconds > 0, "BLOCKED: 検証環境の準備時間不足")
        ticket = budget.reserve(state, e.settings, dict(seconds=seconds))
        started = e.time.monotonic()
        try:
            subprocess.run(command, check=True, timeout=seconds)
        finally:
            budget.settle(ticket, dict(seconds=e.time.monotonic() - started))

    deps = project.COMMON / "verification"
    modules = deps / "node_modules"
    cli = modules / ".bin/cucumber-js"
    if not cli.exists() or (ui and not (modules / "playwright").exists()):
        run(
            [
                "npm",
                "install",
                "--prefix",
                str(deps),
                "--ignore-scripts",
                "@cucumber/cucumber@12.9.0",
                "playwright@1.66.1",
            ]
        )
    if ui:
        run([modules / ".bin/playwright", "install", "chromium", "--only-shell"])
    return str(cli), str(modules)


def harness(folder, spec, plan):
    ui = spec["ui"]
    cases = plan["cases"]
    require(cases.keys() == spec["acceptance"].keys(), "受入条件の不足")
    lines = ["Feature: Approved acceptance"]
    for name, actions in cases.items():
        text = spec["acceptance"][name]["text"]
        lines.extend(
            [f"  Scenario: {name} {' '.join(text.split())}", f"    Given case {name}"]
        )
        performed = False
        for i, action in enumerate(actions):
            op = action[0]
            checks = (
                ("visible", "count", "text", "japanese", "exact") if ui else ("stdout",)
            )
            moves = (
                ("click", "fill", "reload", "fresh", "storageError") if ui else ("run",)
            )
            if op == "storageError":
                require(action[1] in ("getItem", "setItem"), "Storage method")
            require(op in moves + checks and isinstance(action, list), "検証操作不正")
            performed |= op in ("click", "fill", "run")
            if op == "run":
                require(
                    len(action) == 3
                    and isinstance(action[1], list)
                    and len(action[1]) == 2
                    and action[1][0] in ("python3", "node")
                    and isinstance(action[2], str),
                    "CLI検証はpython3/nodeとスクリプト名、標準入力を指定",
                )
                script = project.relative(action[1][1])
                require(
                    not str(script).startswith("-")
                    and script.suffix in (".py", ".js", ".cjs", ".mjs"),
                    "CLI名不正",
                )
            if op == "count":
                require(type(action[2]) is int and action[2] >= 0, "件数不正")
            if op in ("text", "exact", "visible", "count", "click", "fill"):
                require(action[1].strip(), "selector")
            if op == "text":
                require(action[2].strip(), "空の期待値")
            keyword = "Then expectation" if op in checks else "When action"
            lines.append(f"    {keyword} {i} {json.dumps(action,ensure_ascii=False)}")
        require(performed and actions[-1][0] in checks, "操作と期待値が必要")
    for name in ("delivery.feature", "delivery.cjs", "delivery.json"):
        require(not (folder / name).exists(), "テスト名衝突")
    (folder / "delivery.feature").write_text("\n".join(lines) + "\n")
    (folder / "delivery.cjs").write_text(STEPS)
    e.write(folder / "delivery.json", dict(cases=cases, ui=ui, entry=plan["entry"]))


def regressions(s, folder, cli, modules):
    gates = []
    for suite in s.get("suites", []):
        original = Path(suite["folder"])
        require(e.candidate_hash(original) == suite["tests"], "旧版の受入試験変更")
        name = "regression-v" + str(suite["version"])
        destination = folder / name
        destination.mkdir()
        for file in ("delivery.feature", "delivery.json", "delivery.cjs"):
            shutil.copy2(original / file, destination / file)
        gates.append(
            dict(
                name=name,
                command=[
                    "env",
                    "NODE_PATH=" + modules,
                    cli,
                    name + "/delivery.feature",
                    "--require",
                    name + "/delivery.cjs",
                    "--format",
                    "json",
                ],
            )
        )
    return gates


def prepare(s, cfg):
    initial_approval(s)
    spec = s["spec"]
    task = cfg["task"].copy()
    source = e.tree(task["source"])
    ui = spec["ui"]
    kind = governance.adapter(cfg["stack"], source, ui)
    governance.require_gates(
        task["gates"], governance.risk_gates(governance.risk_flags(s["request"], spec))
    )
    require(ui or not any(p.endswith(".html") for p in source), "UIにはPlaywrightが必須")
    design = e.session(
        s,
        "Architect",
        "Design and decompose into tasks for a single integrated change. Reuse existing stack. "
        "UI must work as standalone static HTML. List exact files to edit, never tests. "
        "Specify stable selectors/API for QA. For unsupported stack set supported false.",
        [spec, cfg, source],
        dict(
            supported=True,
            entry="index.html",
            allowed=["index.html"],
            design="...",
            tasks=["..."],
        ),
    )
    require(design["supported"] is True and design["tasks"], "未対応の検証環境")
    s["design"] = design
    governance.require_gates(
        task["gates"], governance.risk_gates(governance.risk_flags("", design))
    )
    allowed = design["allowed"]
    require(isinstance(allowed, list) and allowed, "変更範囲なし")
    for name in allowed:
        project.relative(name)
        require(not task["allowed"] or name in task["allowed"], "変更範囲外 " + name)
        require(
            not re.search(
                r"(?i)(^|[./_-])(tests?|spec|features?|cucumber|playwright)([./_-]|$)",
                name,
            ),
            "テスト変更禁止",
        )
    governance.adapter(cfg["stack"], source, ui, allowed)
    if ui:
        project.relative(design["entry"])
        require(design["entry"] in source or design["entry"] in allowed, "HTML入口なし")
    cli, modules = setup(ui, s)
    actions = (
        'Use ONLY arrays ["fill",css,value], ["click",css], ["reload"], ["fresh"] (new browser context), '
        '["visible",css], ["text",css,substring], ["count",css,integer]. '
        "Playwright selectors. Automatic open and external network violation check. Dialog auto accept. "
        "Assert intermediate and final outcomes. Start each with real interaction, use stable selectors."
        if ui
        else 'Use ["run",["python3","main.py"],stdinString] or node and JS file, then ["stdout",expectedTrimmedString]. Must exit zero.'
    )
    qa = e.session(
        s,
        "QA",
        "Provide independent Cucumber steps for EVERY acceptance ID. Address previous review gaps. "
        'For Japanese-only UI use ["japanese"] after each state change in language test to check all visible labels, buttons, headings, guidance, errors and placeholders for Latin letters. Use Japanese sample data. Also assert exact Japanese strings. Network requests and fresh Chromium instances automatically recorded. '
        'Static local HTTP server automatic. ["japanese"] checks entire visible body, title and placeholders. '
        'For Japanese browser storage apps include ["storageError","getItem"] (opens new browser with failing storage reads) then assert Japanese read error text and japanese, then ["storageError","setItem"] (new browser failing writes), register, assert Japanese write error text and japanese. '
        + actions,
        [spec, design, source, e.tree(task["approved"]), s.get("assessment")],
        dict(cases={"A1": []}),
    )
    folder = ROOT / secrets.token_hex(8)
    shutil.copytree(task["approved"], folder)
    harness(folder, spec, dict(cases=qa["cases"], entry=design["entry"]))
    gate = dict(
        name="delivery-bdd-e2e" if ui else "delivery-bdd",
        command=[
            "env",
            "NODE_PATH=" + modules,
            cli,
            "delivery.feature",
            "--require",
            "delivery.cjs",
            "--format",
            "json",
        ],
    )
    require(all(g.get("enabled", True) for g in task["gates"]), "未実施ゲート")
    task.update(
        approved=str(folder),
        allowed=allowed,
        gates=task["gates"]
        + regressions(s, folder, cli, modules)
        + [dict(name="factory-syntax", command=governance.SYNTAX_COMMAND), gate],
        goal=json.dumps(
            [
                task["goal"],
                design,
                "Implement all approved acceptance cases. Do not write tests or build outputs.",
            ],
            ensure_ascii=False,
        ),
    )
    governance.verify_normal_config(
        cfg["task"],
        task,
        kind,
        governance.risk_flags(s["request"], s["spec"])
        | governance.risk_flags("", design),
    )
    s.update(
        config=task, tests=e.candidate_hash(folder), cases=qa["cases"], adapter=kind
    )
    s["prepared"] = approval_target(s, "設計・検証")


def coverage(s, outcomes):
    rows = s["spec"]["acceptance"]
    values = {k: outcomes.get(k, "未実施") for k in rows}
    for key in ("requirements", "rules", "nonfunctional"):
        for name in s["spec"][key]:
            linked = [values[a] for a, row in rows.items() if name in row["refs"]]
            values[name] = next(x for x in ("実行不能", "不合格", "未実施", "合格") if x in linked)
    s["coverage"] = values


def evidence(s, gates, red=False):
    coverage(s, dict.fromkeys(s["cases"], "実行不能"))
    require(gates and "config" in s, "検証証跡不足")
    configured = s["config"]["gates"]
    names = ["protected", "scope"] + [g["name"] for g in configured]
    require([g["name"] for g in gates] == names, "ゲート証跡構成不一致")
    require(len({g["hash"] for g in gates}) == 1, "候補ハッシュ混在")
    require(
        all(
            g["result"]["command"] == c["command"]
            for g, c in zip(gates[2:], configured)
        ),
        "ゲート実行コマンド不一致",
    )
    gate = gates[-1]
    result = gate["result"]
    coverage(s, dict.fromkeys(s["cases"], "実行不能"))
    require(
        result["reason"] in (None, "exit status: 1") and result["code"] in (0, 1),
        "BDD実行不能",
    )
    features = json.loads(result["stdout"])
    require(len(features) == 1, "feature不足")
    outcomes = {}
    for scenario in features[0]["elements"]:
        name = scenario["name"].split()[0]
        require(name in s["cases"] and name not in outcomes, "シナリオ不一致")
        expected_name = (
            name + " " + " ".join(s["spec"]["acceptance"][name]["text"].split())
        )
        require(scenario["name"] == expected_name, "受入仕様名不一致")
        steps = scenario["steps"]
        require(len(steps) == len(s["cases"][name]) + 2, "ステップ不足")
        expected_steps = ["case " + name]
        checks = ("visible", "count", "text", "japanese", "exact", "stdout")
        for i, action in enumerate(s["cases"][name]):
            keyword = "expectation" if action[0] in checks else "action"
            expected_steps.append(
                f"{keyword} {i} {json.dumps(action,ensure_ascii=False)}"
            )
        require([step["name"] for step in steps[:-1]] == expected_steps, "受入ステップ不一致")
        results = [step["result"] for step in steps]
        if all(r["status"] == "passed" for r in results):
            outcomes[name] = "合格"
        elif any(r["status"] == "failed" for r in results) and all(
            r["status"] in ("passed", "skipped")
            or (
                r["status"] == "failed"
                and r["error_message"].startswith("Error: UNMET:")
            )
            for r in results
        ):
            outcomes[name] = "不合格"
        else:
            outcomes[name] = "実行不能"
    coverage(s, outcomes)
    require(
        outcomes.keys() == s["cases"].keys() and "実行不能" not in outcomes.values(),
        "BDD証跡不足・環境異常",
    )
    if red:
        require(
            result["code"] == 1
            and "不合格" in outcomes.values()
            and all(e.passed(g) for g in gates[:-1]),
            "振る舞いのRedを確認できません",
        )
    else:
        require(set(outcomes.values()) == {"合格"}, "受入不合格")
        e.validate_gates(s, gates, s["candidateHash"], True)


def approval_target(s, phase):
    common = [s["policy"], s.get("policyFingerprint"), s["seal"], s["inputs"], phase]
    if phase in ("設計・検証", "統合"):
        common += [s["config"], s["tests"], s["cases"], s["design"], s["adapter"]]
    if phase == "統合":
        common += [
            s["candidateHash"],
            s["assessment"],
            s["results"],
            s["red"],
            s.get("actualRisk"),
        ]
    return digest(common)


def approved(s, phase):
    return any(
        a.get("phase") == phase
        and a.get("actor") == "human"
        and a.get("evidence") == approval_target(s, phase)
        for a in s["approvals"]
    )


def record_approval(s, phase, reviewer):
    require(phase == s["pending"][0] and reviewer.strip(), "承認対象不正")
    s["approvals"].append(
        dict(
            phase=phase,
            seal=s["seal"],
            actor="human",
            reviewer=reviewer,
            evidence=approval_target(s, phase),
            candidate=s.get("candidateHash"),
            time=e.time.time(),
        )
    )
    s["pending"].pop(0)


def review_phases_for_state(s, cfg):
    phases = governance.normal_initial(s)
    if any(not approved(s, p) for p in phases):
        return phases
    if "prepared" in s and not approved(s, "設計・検証"):
        return ["設計・検証"]
    if "ready" in s:
        return post_reviews(s, cfg)
    return []


def pending_review(s, cfg):
    if s.get("status") not in ("REVIEW", "PAUSED"):
        return None
    guard(s, cfg)
    phases = [p for p in review_phases_for_state(s, cfg) if not approved(s, p)]
    if not phases:
        return None
    phase = phases[0]
    return dict(phase=phase, id=approval_target(s, phase))


def decide(s, cfg, key, status, reviewer, comment):
    item = pending_review(s, cfg)
    require(item and item["id"] == key, "承認対象が変わりました")
    require(status in ("APPROVED", "REJECTED", "CHANGES_REQUESTED"), "決裁不正")
    require(
        isinstance(reviewer, str)
        and 0 < len(reviewer.strip()) <= 64
        and isinstance(comment, str)
        and len(comment) <= 2000,
        "承認者名またはコメントが不正です",
    )
    s["pending"] = [item["phase"]]
    if status == "APPROVED":
        record_approval(s, item["phase"], reviewer)
        s["approvals"][-1]["comment"] = comment
        s["pending"] = [
            p for p in review_phases_for_state(s, cfg) if not approved(s, p)
        ]
        s["status"] = "REVIEW" if s["pending"] else "PAUSED"
    else:
        s.setdefault("decisions", []).append(
            dict(item, status=status, reviewer=reviewer, comment=comment)
        )
        s.update(
            status="REVISION", invalidated=s["approvals"], approvals=[], pending=[]
        )


def initial_approval(s):
    require(all(approved(s, p) for p in governance.normal_initial(s)), "仕様承認不足")


def prepared_approval(s, cfg):
    initial_approval(s)
    require(
        all(
            k in s
            for k in ("config", "adapter", "prepared", "tests", "design", "cases")
        ),
        "設計・検証証跡不足",
    )
    governance.verify_normal_config(
        cfg["task"],
        s["config"],
        s["adapter"],
        governance.risk_flags(s["request"], s["spec"])
        | governance.risk_flags("", s["design"]),
    )
    require(s["prepared"] == approval_target(s, "設計・検証"), "設計・検証変更")
    require(approved(s, "設計・検証"), "設計・検証の承認不足")
    require(e.candidate_hash(s["config"]["approved"]) == s["tests"], "承認済みテスト変更")


def ready_target(s):
    return digest(
        [
            s["policy"],
            s["config"],
            s["tests"],
            s["candidateHash"],
            s["assessment"],
            s["cases"],
            s["results"],
            s["red"],
        ]
    )


def post_reviews(s, cfg):
    return governance.normal_post(
        s, e.tree(cfg["task"]["source"]), e.tree(s["candidate"])
    )


def guard(s, cfg):
    require(
        s.get("policy") == governance.VERSION
        and s.get("policyFingerprint") == governance.FINGERPRINT
        and s.get("schemas") == governance.SCHEMAS,
        "旧ポリシー・状態形式。再提案・再承認が必要",
    )
    if "inputs" in s:
        require(
            s["inputs"]
            == digest(
                [
                    s["request"],
                    s["version"],
                    s["baseline"],
                    s["split"],
                    s["suites"],
                    s["budgetKey"],
                ]
            ),
            "要求変更",
        )
    require(s["mode"] == "codex", "通常開発の実行モード不正")
    require(
        s["seal"] == digest(s["spec"])
        and s["baseline"] == snapshot(cfg)
        and digest(e.read(project.CONFIG)) == digest(cfg),
        "仕様・入力変更。再レビューが必要",
    )
    require(all(a["seal"] == s["seal"] for a in s["approvals"]), "承認失効")


def clean(task):
    paths = [task["source"], task["approved"]]
    require(
        not project.git("status", "--porcelain", "--untracked-files=all", "--", *paths),
        "入力に未コミット変更があります",
    )
    for root in paths:
        tracked = set(project.git("ls-files", "-z", "--", root).split("\0"))
        require(all(str(Path(root) / p) in tracked for p in e.tree(root)), "未追跡の入力")


def verify_inputs(s):
    require(e.candidate_hash(s["config"]["approved"]) == s["tests"], "検証コード変更")
    require(e.candidate_hash(s["candidate"]) == s["candidateHash"], "候補変更")


TRANSACTION = ROOT / "delivery-transaction.json"


def checked_view(s, cfg):
    if s["status"] != "COMPLETED":
        return s
    try:
        require(
            s.get("policy") == governance.VERSION
            and s.get("policyFingerprint") == governance.FINGERPRINT
            and s.get("schemas") == governance.SCHEMAS,
            "旧完了証跡",
        )
        require(
            s["seal"] == digest(s["spec"]) and s["baseline"]["config"] == digest(cfg),
            "設定・仕様変更",
        )
        require(
            s["baseline"]["approved"] == digest(e.tree(cfg["task"]["approved"])), "正本変更"
        )
        require(snapshot(cfg)["knowledge"] == s["baseline"]["knowledge"], "Knowledge変更")
        prepared_approval(s, cfg)
        verify_inputs(s)
        require(
            s["ready"] == ready_target(s) and s["assessment"]["gaps"] == [], "完了証跡変更"
        )
        require(e.candidate_hash(cfg["task"]["source"]) == s["candidateHash"], "反映対象変更")
        require(e.candidate_hash(s["backup"]) == s["backupHash"], "退避元変更")
        flags = governance.diff_flags(e.tree(s["backup"]), e.tree(s["candidate"]))
        governance.verify_normal_config(cfg["task"], s["config"], s["adapter"], flags)
        phases = governance.normal_post(s, e.tree(s["backup"]), e.tree(s["candidate"]))
        require(all(approved(s, phase) for phase in phases), "統合承認不足")
        evidence(s, s["red"], True)
        evidence(s, s["integration"])
    except (KeyError, ValueError, OSError, TypeError) as error:
        return dict(s, status="REVISION", reason=str(error))
    return s


def recover_delivery():
    if not TRANSACTION.exists():
        return
    txn = e.read(TRANSACTION)
    target, backup, staging = (Path(txn[k]) for k in ("target", "backup", "staging"))
    saved = e.read(STATE)
    if (
        saved.get("status") == "COMPLETED"
        and saved.get("candidateHash") == txn["candidateHash"]
    ):
        require(e.candidate_hash(target) == txn["candidateHash"], "反映後の競合")
    elif backup.exists():
        require(e.candidate_hash(backup) == txn["baseHash"], "退避元の競合")
        if target.exists():
            require(e.candidate_hash(target) == txn["candidateHash"], "反映中の競合。手動復旧が必要")
            target.rename(ROOT / secrets.token_hex(8))
        backup.rename(target)
    else:
        require(
            target.exists() and e.candidate_hash(target) == txn["baseHash"], "反映元の復旧不能"
        )
    TRANSACTION.unlink()


def deliver(s, cfg):
    guard(s, cfg)
    prepared_approval(s, cfg)
    budget.check(s, cfg)
    require(s.get("ready") == ready_target(s), "統合証跡変更")
    require(s["assessment"]["gaps"] == [], "独立評価の未解決項目")
    flags = governance.diff_flags(e.tree(cfg["task"]["source"]), e.tree(s["candidate"]))
    governance.verify_normal_config(cfg["task"], s["config"], s["adapter"], flags)
    require(all(approved(s, phase) for phase in post_reviews(s, cfg)), "統合承認不足")
    verify_inputs(s)
    evidence(s, s["red"], True)
    evidence(s, s["results"][-1]["gates"])
    clean(cfg["task"])
    task = s["config"]
    target = Path(task["source"])
    staging = ROOT / secrets.token_hex(8)
    backup = ROOT / secrets.token_hex(8)
    shutil.copytree(s["candidate"], staging)
    require(e.candidate_hash(staging) == s["candidateHash"], "反映前ハッシュ不一致")
    base_hash = e.candidate_hash(target)
    e.write(
        TRANSACTION,
        dict(
            target=str(target),
            backup=str(backup),
            staging=str(staging),
            baseHash=base_hash,
            candidateHash=s["candidateHash"],
        ),
    )
    target.rename(backup)
    try:
        require(digest(e.tree(backup)) == s["baseline"]["source"], "反映競合")
        staging.rename(target)
        s["integration"] = e.inspect(ROOT / "integration.json", task, s)
        evidence(s, s["integration"])
        budget.check(s, cfg)
        verify_inputs(s)
        current = snapshot(cfg)
        require(
            current["commit"] == s["baseline"]["commit"]
            and current["knowledge"] == s["baseline"]["knowledge"],
            "統合中のHEAD・Knowledge変更",
        )
        require(
            e.candidate_hash(target) == s["candidateHash"]
            and digest(e.tree(cfg["task"]["approved"])) == s["baseline"]["approved"]
            and digest(e.read(project.CONFIG)) == digest(cfg),
            "統合中の変更",
        )
    except BaseException:
        if target.exists():
            target.rename(staging.with_name(secrets.token_hex(8)))
        backup.rename(target)
        TRANSACTION.unlink()
        raise
    s.update(status="COMPLETED", backup=str(backup), backupHash=base_hash)
    e.write(STATE, s)
    TRANSACTION.unlink()


def review(s):
    phase = s["pending"][0]
    print("判断対象", phase, approval_target(s, phase), flush=True)
    if phase == "設計・検証":
        print(
            json.dumps(
                dict(design=s["design"], cases=s["cases"], gates=s["config"]["gates"]),
                ensure_ascii=False,
                indent=2,
            )
        )
    if phase == "統合":
        print(
            json.dumps(s["assessment"], ensure_ascii=False),
            s["candidate"],
            s["candidateHash"],
            s.get("actualRisk"),
        )
    if sys.platform == "darwin" and not os.getenv("CI"):
        message = f'{Path.cwd()} v{s["version"]} {phase}\n{s["request"]}\n'
        if phase == "統合":
            message += s["assessment"]["findings"] + "\n" + s["candidateHash"]
        else:
            message += "\n".join(
                k + " " + v for k, v in s["spec"]["requirements"].items()
            )
        message += "\nCLIに表示した仕様・証跡を確認して決定してください。\n" + approval_target(s, phase)
        script = """on run argv
return button returned of (display dialog (item 1 of argv) with title "Software Factory" buttons {"中断", "修正", "承認"} default button "中断")
end run"""
        choice = subprocess.check_output(
            ["/usr/bin/osascript", "-e", script, message], text=True
        ).strip()
    elif (
        sys.stdin.isatty() and not os.getenv("CODEX_THREAD_ID") and not os.getenv("CI")
    ):
        choice = input("承認する場合は「承認」と入力。修正は「修正」、その他は中断 > ")
    else:
        print("利用者の端末で develop --resume を実行してください")
        return False
    if choice == "修正":
        decide(
            s,
            e.read(project.CONFIG),
            approval_target(s, phase),
            "CHANGES_REQUESTED",
            getpass.getuser(),
            "develop --revise で再提案",
        )
        return False
    if choice != "承認":
        s["status"] = "PAUSED"
        return False
    decide(
        s,
        e.read(project.CONFIG),
        approval_target(s, phase),
        "APPROVED",
        getpass.getuser(),
        "",
    )
    return True


def assess(s):
    verify_inputs(s)
    import base64

    measurements = {}
    if s["spec"]["ui"]:
        report = json.loads(s["results"][-1]["gates"][-1]["result"]["stdout"])
        for case in report[0]["elements"]:
            measurements[case["name"].split()[0]] = [
                json.loads(base64.b64decode(item["data"]))
                for step in case["steps"]
                for item in step.get("embeddings", [])
                if item.get("mime_type") == "application/json"
            ]
    result = e.session(
        s,
        "Independent Reviewer",
        "Audit actual implementation and scenario actions against every acceptance condition, "
        "business pattern and nonfunctional constraint. Report unverified approved obligations as gaps. "
        "Distinguish optional improvements beyond the approved scope in findings. Inspect actual recorded screen text and aria-labels for Japanese when required. "
        "Set review true if risk or ambiguous behavior needs human decision.",
        [
            s["spec"],
            s["cases"],
            e.tree(s["candidate"]),
            s["coverage"],
            measurements,
            (Path(s["config"]["approved"]) / "delivery.cjs").read_text(),
            [
                dict(name=g["name"], code=g["result"]["code"], hash=g["hash"])
                for g in s["results"][-1]["gates"]
            ],
        ],
        dict(gaps=[], review=False, findings="..."),
    )
    s["assessment"] = result
    import context

    s["insights"] = context.summary(
        s, dict(s["config"], source=s["candidate"]), STATE, e.settings
    )
    require(
        result["gaps"] == [] and type(result["review"]) is bool and result["findings"],
        "独立評価で検証不足",
    )
    s["ready"] = ready_target(s)


def supplement(s, cfg):
    """Keep all actions and assertions, allowing QA to insert additional assertions only."""
    verify_inputs(s)
    task = s["config"]
    cases = s["cases"]
    extra = e.session(
        s,
        "QA",
        "Resolve the identified gaps by inserting assertions AFTER existing actions. "
        "Return additions keyed by acceptance ID, each a list of [zero-based previous action index, CSS selector, exact expected innerText]. "
        "Check exact titles after registration and changes, filtering, deletion, reload. Use unique selectors. "
        "Japanese body, placeholders, aria-labels and HTTP header names including cookie rejection are already monitored by the harness. "
        "Only add valid assertions. No changes to existing tests.",
        [s["spec"], s["assessment"], cases, e.tree(s["candidate"])],
        dict(additions={"A1": [[1, "#title", "example"]]}),
    )
    extended = {key: list(actions) for key, actions in cases.items()}
    for name, items in extra["additions"].items():
        for i, selector, value in sorted(items, reverse=True):
            require(0 <= i < len(cases[name]) and value.strip(), "追加検証位置不正")
            extended[name].insert(i + 1, ["exact", selector, value])
    folder = ROOT / secrets.token_hex(8)
    shutil.copytree(cfg["task"]["approved"], folder)
    harness(folder, s["spec"], dict(cases=extended, entry=s["design"]["entry"]))
    # Reuse all original gates, including prior regression suites.
    for path in Path(task["approved"]).glob("regression-v*"):
        shutil.copytree(path, folder / path.name)
    s.setdefault("previous", []).append(
        {k: s[k] for k in ("config", "tests", "cases", "results", "red", "assessment")}
    )
    task = dict(task, approved=str(folder))
    s.update(
        config=task, cases=extended, tests=e.candidate_hash(folder), status="VERIFYING"
    )
    s["prepared"] = approval_target(s, "設計・検証")
    s["pending"] = ["設計・検証"]
    s["status"] = "REVIEW"
    s["supplement_pending"] = True
    e.write(STATE, s)


def verify_supplement(s, cfg):
    prepared_approval(s, cfg)
    task = s["config"]
    s["red"] = e.inspect(ROOT / "red.json", task, s)
    evidence(s, s["red"], True)
    verify_inputs(s)
    gates = e.inspect(ROOT / "additional.json", dict(task, source=s["candidate"]), s)
    evidence(s, gates)
    s["results"] = [dict(s["results"][-1], gates=gates)]
    s["status"] = "ASSESSING"
    e.write(STATE, s)
    assess(s)
    s.pop("supplement_pending", None)


def advance(s, cfg):
    guard(s, cfg)
    # Recompute required reviews rather than trusting a persisted pending list.
    def review_phases(phases):
        s["pending"] = [p for p in phases if not approved(s, p)]
        while s["pending"]:
            s["status"] = "REVIEW"
            e.write(STATE, s)
            if not review(s):
                return False
            guard(s, cfg)
            s["pending"] = [p for p in phases if not approved(s, p)]
            e.write(STATE, s)
        return True

    if not review_phases(governance.normal_initial(s)):
        return
    initial_approval(s)
    if s.get("assessment", {}).get("gaps") and s.get("candidate") and s["spec"]["ui"]:
        clean(cfg["task"])
        if not s.get("supplement_pending"):
            supplement(s, cfg)
        if not review_phases(["設計・検証"]):
            return
        verify_supplement(s, cfg)
    if "ready" not in s:
        clean(cfg["task"])
        if "prepared" not in s:
            coverage(s, {})
            s.update(status="PREPARING", results=[])
            e.write(STATE, s)
            prepare(s, cfg)
            guard(s, cfg)
            e.write(STATE, s)
        if not review_phases(["設計・検証"]):
            return
        prepared_approval(s, cfg)
        s["red"] = e.inspect(ROOT / "red.json", s["config"], s)
        evidence(s, s["red"], True)
        guard(s, cfg)
        prepared_approval(s, cfg)
        s["status"] = "IMPLEMENTING"
        e.write(STATE, s)
        e.run_task(
            s,
            ROOT / "task.json",
            s["config"],
            dict(id="T1", scenarios=list(s["cases"])),
        )
        evidence(s, s["results"][-1]["gates"])
        governance.adapter(cfg["stack"], e.tree(s["candidate"]), s["spec"]["ui"])
        s["status"] = "ASSESSING"
        e.write(STATE, s)
        assess(s)
    require(s["ready"] == ready_target(s), "統合証跡変更")
    flags = governance.diff_flags(e.tree(cfg["task"]["source"]), e.tree(s["candidate"]))
    governance.verify_normal_config(cfg["task"], s["config"], s["adapter"], flags)
    s["actualRisk"] = sorted(flags | governance.risk_flags(s["request"], s["spec"]))
    if not review_phases(post_reviews(s, cfg)):
        return
    deliver(s, cfg)


def proceed(s, cfg, args):
    require(s["status"] not in ("COMPLETED", "REVISION"), "新しい要求か修正要求が必要")
    s.pop("reason", None)
    try:
        if args.pause:
            s["status"] = "PAUSED"
        else:
            advance(s, cfg)
    except KeyboardInterrupt:
        s["status"] = "PAUSED"
    except Exception as error:
        s.update(status="BLOCKED", reason=str(error))
        if isinstance(error, subprocess.CalledProcessError) and error.stderr:
            s["reason"] += str(error.stderr)[-800:]
        if s["seal"] != digest(s["spec"]) or s["baseline"] != snapshot(cfg):
            s.update(status="REVISION", invalidated=s["approvals"], approvals=[])
        raise
    finally:
        e.write(STATE, s)
        show(s)
