# Step 3 利用・検証ガイド

**Step 3.1 の現行契約** は [安定化・運用準備](step3.1.md) を参照してください。以下のStep 3当時のEval比較結果には異なるゲートの構成が含まれるため、Context方式だけの品質効果の証拠には使用しません。

## 構成と機能

```mermaid
flowchart TD
  Req[自然言語要求] --> Plan[Planner・仕様策定]
  Plan --> Review{人間レビュー}
  Review -->|修正| Plan
  Review -->|承認| QA[設計・受入テスト・Red]
  QA --> Packet[Context Packet]
  Art[Git・仕様ID・Rust AST・Gherkin・実測結果] --> Build[Knowledge Builder]
  Build --> DB[(SQLite FTS5・ノード・エッジ)]
  DB --> Search[検索・影響分析]
  Search --> Packet
  Packet --> Dev[Step 1 Developer]
  Dev -->|JIT| Search
  Dev --> Verify[別コピーで必須ゲート]
  Verify -->|失敗・上限内| Dev
  Verify -->|合格| Audit[独立評価・必要な人間レビュー・統合検証]
  Verify --> Learn[Learning Engine]
  Audit --> Learn
  Learn --> Proposal[改善候補・別変更で人間審査]
  Search --> Console[Review Console]
  Proposal --> Console
  Eval[独立採点のFactory Eval] --> Console
```

| 層 | 利用できる機能 |
|---|---|
| Step 1 | 作業コピー、範囲・保護チェック、独立検証、失敗ログで修正、時間・試行制限、中断復旧、キャンセル |
| Step 2 | 仕様・ルール・シナリオ・タスクの版管理、差分、承認失効、Red、White、統合判定、閲覧と決裁の分離 |
| 通常開発 | 一括・分割レビュー、CLI・ブラウザのCucumber検証、過去版の回帰検証、反映・失敗時復旧 |
| Knowledge | 案件内Git、明示的な共有昇格、構文・タグ・ID・履歴抽出、全文・グラフ・任意のベクトル検索 |
| Context | DeveloperとRefactorの初期Packet、読み取り専用JIT、変更候補、根拠・承認状態、衝突の表示 |
| Learning | 失敗・指摘・判断の再利用、改善案、挙動観測と知識のBackfill。適用権限なし |
| Eval・計測 | 5構成、独立した検査、変異、工程別起動・修正・利用量・時間・推定費用、旧履歴の再生 |
| Console | 既存レビュー画面と通常開発の閲覧、ノード絞込み、双方向探索、根拠、影響、Packet、障害、改善案、最新Eval |

通常開発の仕様承認は引き続き端末で行う。Step 2のデモは設計案を事前生成する。Step 1単独の run は従来の低レベル入口で、仕様承認・Packet生成の対象外。

## 準備と再現

Rust 1.89以上、Git、Python 3.10以上、FTS5のtrigram対応SQLite、通常開発とブラウザテストにはNode.js 22以上を用意する。Factoryルートで実行する。

```sh
python3 -c "import sqlite3; sqlite3.connect(':memory:').execute(\"create virtual table t using fts5(x,tokenize='trigram')\")"
cargo build --locked
scripts/check.sh
scripts/demo.sh
npm ci
node_modules/.bin/playwright install chromium
node tests/browser.cjs
python3 tests/efficiency.py
python3 tests/role_sessions.py
python3 tests/unified.py
cargo install --locked --path .
```

[通常開発の手順](develop.md)と[独立案件の初期設定](projects.md)を参照。Fakeの一連の流れは[レビュー画面のデモ](demos.md#step-2-を試す)の draft sum と serve で手動でも再現可能。ブラウザテストは一時コピーで却下・修正要求を試し、要求整理、要件、受入を模擬承認する。初回減算のunit・bdd失敗、次回加算、独立評価、統合7ゲート、改善案、R1からB1への遷移を確認する。実利用者の決裁は代行しない。

```sh
factory --project "$repo" develop '要求本文'
factory --project "$repo" develop --resume
factory --project "$repo" context search_knowledge 加算
factory --project "$repo" context get_related_requirements app/main.py
factory --project "$repo" context get_related_tests app/main.py
factory --project "$repo" context get_dependencies app/lib.rs
factory --project "$repo" context get_impact_scope R1
factory --project "$repo" context get_design_decisions R1
factory --project "$repo" context get_incident_history T1
factory --project "$repo" context load_skill skill --vector
factory --project "$repo" context graph
factory --project "$repo" context backfill
factory --project "$repo" context metrics --category application
factory --project "$repo" context eval
factory --project "$repo" serve
```

develop は実Codexを使う。context は原則ローカル処理。Step 2の案件名を選ぶ場合は検索などに `--name sum` を付ける。検索対象はリポジトリ相対パスまたはノードID。完全一致優先、3文字未満は部分一致。作業中はPacketのjit.commandにツール名とクエリを引数で付ける。検索は最大5辺、既定30件。JITのDBは実装開始時点のスナップショットで、終了時に消える。編集後の内容は作業ファイルで確認する。CLIは毎回再構築し、案件の `.factory/context/graph.sqlite` を置き換える。通常開発の入力や承認対象が変わった場合は再レビューが必要。過去のPacketは当時の証跡としてのみ利用する。

## 設定例

factory.json のトップレベルに必要なキーを追加する。モデル名と単価は説明用で、契約中の設定に置き換える。単価は100万トークン当たりの米ドル。

```json
{
  "mandatory_rules": ["外部送信を禁止する"],
  "context_chars": 4200,
  "roles": {
    "Planner": {"model":"MODEL_A","effort":"medium","max_attempts":1},
    "Developer": {"model":"MODEL_A","retry_model":"MODEL_B","effort":"medium","max_attempts":2}
  },
  "prices": {"MODEL_A":{"input":1,"cached":0.1,"output":4}},
  "knowledge":["knowledge/adr.md","knowledge/SKILL.md","knowledge/db.knowledge.json"]
}
```

QA、Architect、Refactor、Reviewer、Adversarial Tester、Independent Reviewerも役割名で指定できる。実装は既存の試行上限との小さい方を使う。他の役割は既定1回で、セッションエラー時のみ再試行。retry_model は2回目以降に選ぶ。業務上の否決や承認不足を再試行で回避しない。規模によるゲート省略は設けていない。

Packetのmandatoryには目的、要求、タスク、許可範囲、必須ルール、承認済みシナリオが直接参照する業務ルール、必須ゲート名、HEAD、開始時ソースハッシュを収録。任意部分の予算は項目別JSON文字数の和で測る。taskは仕様・設計・コード、proceduralはSkill、workingは過去の失敗等。進捗とStep 1の直前の失敗は別欄。検索の根拠とファイル参照で原本に戻れる。先頭450文字を超える項目や予算外のIDはJITで確認する。

knowledgeにはコミット済みの通常ファイルだけを指定する。ファイル名にskillを含む文書はSkill、その他の文書はADRとして扱う。構造化宣言の例を示す。

```json
{
  "nodes":[{"id":"db","kind":"Database","text":"受注DB"},{"id":"E1","kind":"Event","text":"受注済み","evidence":"AI_INFERRED"}],
  "edges":[{"src":"app/main.py","kind":"READS","dst":"db"},{"src":"db","kind":"WRITES","dst":"E1","evidence":"AI_INFERRED"}]
}
```

任意の sourceHashes はソースパスからUTF-8本文のSHA-256への辞書。不一致の宣言ファイルは除外する。構造化宣言にはIncident、Policy、Skill、SUPERSEDES、DERIVED_FROM、PREVENTS等も記載可能。人間承認は既存ワークフローの証拠に限る。宣言のapprovedは採用しない。推定はgraphで調査可能だが通常検索とPacketには供給しない。同一IDの異なる定義は衝突として先行定義を保持する。

## 学習・費用・評価の読み方

`context backfill` は合格したdelivery-bddの外部操作を抽出する。`--probe-stdin '2'` を付けると信頼済みの main.py を一時コピーで実行し、標準出力と終了コードから特性テスト案を作る。OS上の副作用は隔離できない。観測は仕様として未承認。学習候補は出典と優先度付きで、同じ話題を集約する。ゲート・権限に関わる変更は別の変更として人間が審査し、既存の承認・テスト経路を通す。候補から実行設定に書き込む機能はない。

[Step 2.6基準](baseline-2.6.json)はWatchlistの実履歴から本文を除いたもの。16起動、実装修正1回、承認1件、最終3ゲート合格。Developer以外のトークン、経過時間、既定モデル名、費用は不明。[再生結果](replay-2.6.json)は `python3 scripts/replay_context.py ../Factory26Watchlist` で開始時のバックアップ、旧仕様・設計を使って比較した。各実装の最初のtask文字列は22,725〜29,192バイト、JITコマンドを含める前のPacketは11,643〜12,258バイト。26個の要件・規則・非機能・受入ID中19個を初期収録した。旧入力にはQA手順が含まれる。再生は履歴の学習効果、追加検索、合否、モデル使用量、費用の比較には使えない。

[Fake実測](eval-fake.json)は同じ加算課題を各1回実行。実装に渡さない3入力で採点し、減算への回帰と負数時の変異を各構成のゲート入力で検査した。取得率の分母はR1・B1・A1・ファイル、影響検出率はR1・A1。実時間はビルドキャッシュ等で変動する。

| 構成 | 取得 | 影響 | 成功 | 回帰検出 | 変異検出 |
|---|---:|---:|---:|---:|---:|
| 最小 | 0/4 | 0/2 | 1 | 1 | 0 |
| ファイル | 1/4 | 0/2 | 1 | 1 | 0 |
| 全文＋グラフ | 4/4 | 2/2 | 1 | 1 | 0 |
| 文字2-gramコサイン併用 | 4/4 | 2/2 | 1 | 1 | 0 |
| Skillと境界値追加 | 4/4 | 2/2 | 1 | 1 | 1 |

Fakeは失敗ゲート名で修正する固定応答。全構成で2試行、人間介入0回。ここでの差は検査入力によるもの。実モデルでの改善は未検証。明示的に課金可能な場合のみ `factory --project "$repo" context eval --real-codex` を使う。5構成各最大2試行で生成コードを実行する。最新結果は案件内の .factory/context/eval.json に保存。Factory評価と通常開発の区分はfactoryとapplication。Factory自体を対象に開発した案件はmetricsに --category factory を指定する。外部で行った開発の費用は収集しない。

[設計判断](adr.md)・[保証範囲と残課題](status.md)・[検証境界](architecture.md)も参照。
