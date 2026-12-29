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
    return dict(config=digest(cfg), **e.inputs(cfg["task"]))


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
        mode="codex",
        version=old.get("version", 0) + 1,
        history=[],
        results=[],
        request=request,
        baseline=snapshot(cfg),
        approvals=[],
        status="REVIEW",
    )
    spec = e.session(
        state,
        "Planner",
        "日本語で要求分析、業務規則、非機能、検証可能な受入条件を定義。設計や実装はしない。"
        "Use stable R1 B1 N1 A1 style IDs. Each A references at least one R. Cover every R B N via refs. UI includes all browser apps.",
        [request, cfg["stack"], e.tree(cfg["task"]["source"]), old.get("spec")],
        SAMPLE,
    )
    validate(spec)
    state.update(
        spec=spec,
        split=split,
        seal=digest(spec),
        inputs=digest([request, state["version"], state["baseline"], split, suites]),
        pending=["要求", "業務・非機能", "受入"] if split or spec["highRisk"] else ["仕様一括"],
    )
    if old:
        e.write(ROOT / f'v{old["version"]}.json', old)
    e.write(STATE, state)
    return state


def show(s):
    print(s["status"], "v", s["version"], s["request"], s.get("reason", ""))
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


def setup(ui):
    deps = project.COMMON / "verification"
    modules = deps / "node_modules"
    cli = modules / ".bin/cucumber-js"
    if not cli.exists() or (ui and not (modules / "playwright").exists()):
        subprocess.run(
            [
                "npm",
                "install",
                "--prefix",
                str(deps),
                "--ignore-scripts",
                "@cucumber/cucumber@12.9.0",
                "playwright@1.66.1",
            ],
            check=True,
            timeout=240,
        )
    if ui:
        subprocess.run(
            [modules / ".bin/playwright", "install", "chromium", "--only-shell"],
            check=True,
            timeout=240,
        )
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
    spec = s["spec"]
    task = cfg["task"].copy()
    source = e.tree(task["source"])
    ui = spec["ui"]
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
    if ui:
        project.relative(design["entry"])
        require(design["entry"] in source or design["entry"] in allowed, "HTML入口なし")
    cli, modules = setup(ui)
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
        gates=task["gates"] + regressions(s, folder, cli, modules) + [gate],
        goal=json.dumps(
            [
                task["goal"],
                design,
                qa,
                "Implement all approved acceptance cases. Do not write tests or build outputs.",
            ],
            ensure_ascii=False,
        ),
    )
    s.update(config=task, tests=e.candidate_hash(folder), cases=qa["cases"])


def coverage(s, outcomes):
    rows = s["spec"]["acceptance"]
    values = {k: outcomes.get(k, "未実施") for k in rows}
    for key in ("requirements", "rules", "nonfunctional"):
        for name in s["spec"][key]:
            linked = [values[a] for a, row in rows.items() if name in row["refs"]]
            values[name] = next(x for x in ("実行不能", "不合格", "未実施", "合格") if x in linked)
    s["coverage"] = values


def evidence(s, gates, red=False):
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
        steps = scenario["steps"]
        require(len(steps) == len(s["cases"][name]) + 2, "ステップ不足")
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


def guard(s, cfg):
    if "inputs" in s:
        require(
            s["inputs"]
            == digest(
                [s["request"], s["version"], s["baseline"], s["split"], s["suites"]]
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


def deliver(s, cfg):
    guard(s, cfg)
    clean(cfg["task"])
    verify_inputs(s)
    task = s["config"]
    target = Path(task["source"])
    staging = ROOT / secrets.token_hex(8)
    backup = ROOT / secrets.token_hex(8)
    shutil.copytree(s["candidate"], staging)
    require(e.candidate_hash(staging) == s["candidateHash"], "反映前ハッシュ不一致")
    target.rename(backup)
    try:
        require(digest(e.tree(backup)) == s["baseline"]["source"], "反映競合")
        staging.rename(target)
        s["integration"] = e.inspect(ROOT / "integration.json", task)
        evidence(s, s["integration"])
        verify_inputs(s)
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
        raise
    s.update(status="COMPLETED", backup=str(backup))


def review(s):
    phase = s["pending"][0]
    print("判断対象", phase, s["seal"], flush=True)
    if phase == "統合":
        print(
            json.dumps(s["assessment"], ensure_ascii=False),
            s["candidate"],
            s["candidateHash"],
        )
    if sys.platform == "darwin" and not os.getenv("CI"):
        message = f'{Path.cwd()} v{s["version"]} {phase}\n{s["request"]}\n'
        if phase == "統合":
            message += s["assessment"]["findings"] + "\n" + s["candidateHash"]
        else:
            message += "\n".join(
                k + " " + v for k, v in s["spec"]["requirements"].items()
            )
        message += "\nCLIに表示した仕様・証跡を確認して決定してください。\n" + s["seal"]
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
        s["status"] = "REVISION"
        s["reason"] = "develop --revise '修正内容' で再提案"
        return False
    if choice != "承認":
        s["status"] = "PAUSED"
        return False
    s["approvals"].append(
        dict(
            phase=phase,
            seal=s["seal"],
            candidate=s.get("candidateHash"),
            reviewer=getpass.getuser(),
            time=e.time.time(),
        )
    )
    s["pending"].pop(0)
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
    require(
        result["gaps"] == [] and type(result["review"]) is bool and result["findings"],
        "独立評価で検証不足",
    )
    if result["review"] or s["spec"]["highRisk"]:
        s["pending"] = ["統合"]
    s["ready"] = digest(
        [s["config"], s["tests"], s["candidateHash"], result, s["cases"]]
    )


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
    s["red"] = e.inspect(ROOT / "red.json", task)
    evidence(s, s["red"], True)
    verify_inputs(s)
    gates = e.inspect(ROOT / "additional.json", dict(task, source=s["candidate"]))
    evidence(s, gates)
    s["results"] = [dict(s["results"][-1], gates=gates)]
    s["status"] = "ASSESSING"
    e.write(STATE, s)
    assess(s)


def advance(s, cfg):
    guard(s, cfg)
    while s["pending"]:
        s["status"] = "REVIEW"
        e.write(STATE, s)
        if not review(s):
            return
        e.write(STATE, s)
    required = (
        ["要求", "業務・非機能", "受入"] if s.get("split") or s["spec"]["highRisk"] else ["仕様一括"]
    )
    require([a["phase"] for a in s["approvals"]][: len(required)] == required, "承認不足")
    guard(s, cfg)
    if (
        s.get("assessment", {}).get("gaps")
        and s.get("results")
        and s["spec"]["ui"]
        and s.get("candidate")
    ):
        clean(cfg["task"])
        supplement(s, cfg)
        if s["pending"]:
            s["status"] = "REVIEW"
            return
    if "ready" not in s:
        clean(cfg["task"])
        if s.get("results"):
            s.setdefault("previous", []).append(
                {
                    k: s[k]
                    for k in (
                        "results",
                        "assessment",
                        "cases",
                        "tests",
                        "red",
                        "config",
                    )
                    if k in s
                }
            )
        coverage(s, {})
        s.update(status="PREPARING", results=[])
        e.write(STATE, s)
        prepare(s, cfg)
        guard(s, cfg)
        e.write(STATE, s)
        s["red"] = e.inspect(ROOT / "red.json", s["config"])
        evidence(s, s["red"], True)
        require(e.candidate_hash(s["config"]["approved"]) == s["tests"], "Red後のテスト変更")
        guard(s, cfg)
        s["status"] = "IMPLEMENTING"
        e.write(STATE, s)
        try:
            e.run_task(
                s,
                ROOT / "task.json",
                s["config"],
                dict(id="T1", scenarios=list(s["cases"])),
            )
        except ValueError:
            attempts = s["history"][-1].get("attempts")
            if attempts and attempts[-1]["gates"]:
                evidence(s, attempts[-1]["gates"])
            raise
        evidence(s, s["results"][-1]["gates"])
        require(
            s["spec"]["ui"]
            or not any(p.endswith(".html") for p in e.tree(s["candidate"])),
            "UIのE2E不足",
        )
        s["status"] = "ASSESSING"
        e.write(STATE, s)
        assess(s)
        if s["pending"]:
            s["status"] = "REVIEW"
            return
    require(
        s["ready"]
        == digest(
            [s["config"], s["tests"], s["candidateHash"], s["assessment"], s["cases"]]
        ),
        "統合証跡変更",
    )
    if s["assessment"]["review"] or s["spec"]["highRisk"]:
        require(
            any(
                a["phase"] == "統合" and a["candidate"] == s["candidateHash"]
                for a in s["approvals"]
            ),
            "統合承認不足",
        )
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
