# Step 1 実装・検証レポート

2026-12-29更新。Rust 1.101.0で通常の品質チェックとFake Runnerデモが合格。実CodexのSmoke Testも通常のMacターミナルからの実行で合格。実行記録は [verification.log](verification.log)。

| 項目 | 実装 | 確認結果 |
|---|---|---|
| CLI、8状態、JSON保存、再開、排他 | src/main.rs、src/lib.rs | cargo build --locked、型検査、Clippy、整形チェック合格 |
| Codex・Fake、JSONL、セッション、usage、タイムアウト、停止 | src/agent.rs、src/process.rs | 実CodexのSmoke Testが合格（利用者提供ログ、63.97秒）。1試行でCOMPLETED、セッションID取得、必須7ゲート合格 |
| ファイル分離、保護・範囲、5外部ゲート、再試行 | src/workspace.rs、src/verify.rs、tasks/add.json | デモで7ゲートの実行を確認 |
| Factoryの業務ルール | tests/features/factory.feature、tests/behavior.rs | Cucumber全12シナリオ・48ステップ合格 |
| プロセスの競合・強制終了・再開・キャンセル | tests/cli.rs | CLI統合テスト1件合格 |
| 状態遷移、証拠欠落、JSONL、リンク拒否 | src内の単体テスト | 全64状態対を含む単体テスト4件合格 |
| Rust加算サンプル、Unit、Cucumber、失敗から修正 | sample、approved、scripts/demo.sh | 独立した2つのタスクIDでいずれも2試行目に完了 |

## 合格基準

全64状態対の許可・拒否、12業務ケース、CLIの異常系、イベントと証拠の単体テストをすべて通す。デモで初回unit・bdd失敗、異なる成果物で2回目の全7ゲート合格を確認する。行カバレッジは未計測。実CodexのSmoke Testは別枠で手動実行する。通常のテスト合格から実Codexの合格を推定しない。

## 実Codex Smoke Test（2026-12-28〜29）

`CARGO_NET_OFFLINE=true cargo test --test cli codex_smoke -- --ignored --exact` を実行した。Codexのログイン状態は `Logged in using ChatGPT`。1試行で `PENDING → IMPLEMENTING → FAILED` となった。Codexプロセスの終了コードは1、テストコマンドの終了コードは101。標準出力は空で、標準エラーに `failed to initialize in-process app-server client: Operation not permitted (os error 1)` が記録された。

その後、利用者がログイン済みの通常のMacターミナルで `cargo test --test cli codex_smoke -- --ignored --exact` を実行し、63.97秒で1件合格した。テストの合格条件から、1試行でCOMPLETEDに到達し、セッションIDを取得し、必須7ゲートを通過したことを確認できる。前回の初期化エラーは通常のターミナルでは再現しなかった。成功時の個別イベント、usageの数値、ゲートごとの出力は利用者提供ログに含まれていない。実Codexによる複数試行の修正ループは未検証。

## 未実装・制約

独立CI、複数ワーカー、外部キュー、改ざん耐性のある証跡、電源断時の永続性保証、自動マージ、ログのローテーション、Windows対応は未実装。FactoryのCargo.lockは生成済み。

## 再検証の記録

依存取得後にオフラインで実行。初回のFactory BDDはテスト用の空のsrcディレクトリがファイルコピーに含まれず、全12件が失敗した。サンプルと同様に初期のsrc/lib.rsを用意し、失敗時の診断に状態理由を追加した。業務ルールと合格条件は変更していない。ログ中のCancelledとそれに続くエラーはCLI統合テストで意図的に発生させた子プロセスの出力。

デモではビルドキャッシュを再利用するため、プロジェクト直下で次のように実行した。

```sh
CARGO_NET_OFFLINE=true ./scripts/check.sh
CARGO_NET_OFFLINE=true CARGO_TARGET_DIR="$PWD/target" ./scripts/demo.sh
```

[最終デモのレポート](demo-report.json)では初回の単体テストが−1（期待値5）、BDDが−7（期待値3）で失敗し、いずれも終了コード101。修正依頼のfailures配列がこの2件の記録と一致することを確認した。2回目は成果物のSHA-256が変わり、全7ゲートの終了コードが0となった。CLIのstatus出力と保存レポートのJSONも一致した。

## Step 2　2026-12-29

- Python 標準ライブラリで仕様生成、版管理、承認、14 工程、Behavior Diff と日本語 UI を追加した。Rust には既存ゲートを実装なしで実行する inspect を追加した。
- scripts/check.sh に合格。Cucumber は既存 12 件と追加 16 件の合計 28 シナリオ、80 ステップ。Rust 単体 4 件、CLI 回帰 1 件にも合格。scripts/demo.sh は初回 unit と bdd が 101、2 回目は 7 ゲートすべて 0。
- Fake による通し試験で生成シナリオの Red、実装の失敗と修正、独立評価、統合ゲート、追加 S1・未検証なしを確認。tests/role_sessions.py は CLI スタブで役割分離、条件付き審査、Refactor と White の停止・再開を確認した。
- UI の tests/console.cjs は jsdom、メモリ上の HTTP ハンドラー、実 Rust CLI を使用。起動中に承認ハッシュの形式を変更した旧版の試験では REVISION で停止した。引き続き保存形式を変更する場合は版移行を考慮する。HTTP のタイムアウト追加に合わせテスト用接続にも settimeout を追加した。最終版で再実行し、権限、エラー表示、却下・修正要求、承認、実装、統合検証まで合格した。[検証ログ](step2-verification.log) を参照。
- 当初は実ブラウザ、待受ソケット、実 Codex の全工程と既存の有料 smoke が未検証だった。実行環境では loopback bind が PermissionError、Chrome 単体起動が終了コード 134、Playwright の取得がネットワーク制限で失敗した。下記の再検証で確認した。既存の smoke は cargo test の ignore 指定を維持した。
- 残る制約と次工程は [Step 3 引き継ぎ](step3.md) を参照。人間の本人性と同一 OS ユーザーからの改ざん防止、正本と生成コードの強制隔離、意味的網羅、任意形式のテスト出力、障害時の途中試行の重複防止は保証しない。

## Step 2 実ブラウザ・実 Codex 再検証　2026-12-29

利用者が導入した Playwright 1.66.1（Node.js 26.4.0）と Chromium、ログイン済み Codex CLI 0.180.0 を確認した。このチャットの通常の実行権限では Chromium の Mach ポート登録と子 Codex の app-server 初期化が拒否された。サンドボックス外での実行許可を得て再検証した結果、以下の各試験が合格した。Factory のコードと実行設定は変更していない。

| 試験 | 結果 |
|---|---|
| `tests/browser.cjs` | Chromium と localhost HTTP で閲覧権限、入力エラー、却下、修正要求、3工程の承認、Fake の2試行、統合検証に合格 |
| `scripts/check.sh` | Rust 単体4件、Cucumber 28シナリオ・80ステップ、CLI回帰、型検査、Clippy、整形チェックに合格 |
| `scripts/demo.sh` | 初回 unit・bdd が101、2回目の全7ゲートが0で合格 |
| 実 Codex Step 2 | README の「負数とゼロを含む整数を加算したい」で全14工程を153.85秒で完了。生成13シナリオと既存1シナリオ、全7統合ゲートに合格 |
| `codex_smoke` | 16.05秒で合格。1試行でCOMPLETED、セッションID取得を確認 |

実 Codex Step 2 の最初の要求（負数同士、異符号、ゼロ、境界値を明示）では Planner・QA・Architect が応答した後、仕様の対応漏れを `rules 未対応` として検知し、承認前に停止した。README の要求を使った別プロジェクトで再試験し、仕様検査に合格した。Red は14シナリオが失敗し、実装と Refactor はそれぞれ独立した Codex セッションの1試行で全7ゲートに合格した。Reviewer と Adversarial Tester は両者とも合格を報告し、推測・残存リスクに対する追加の Behavior Review を経て、統合検証では14シナリオ・28ステップに合格した。試験専用プロジェクトの5レビューは HTTP API から自動承認した。生成13シナリオの未検証欄は空だった。

実行記録は [step2-verification.log](step2-verification.log)、通し試験の詳細は [project.json](../.factory/verification-live-20261229-124601/.factory/projects/live/project.json)、初回停止時は [draft.log](../.factory/verification-live-20261229-124429/draft.log) を参照。実 Codex の複数試行による修正ループ、および Architecture・Harness の条件付きレビューは引き続き未検証。jsdom と役割スタブの試験は今回再実行していない。

## Step 2.5　統合品質検証　2026-12-29

**Step 3 へ移行可。** 2026-12-29 に実行許可を得てサンドボックス外で再検証し、保留していた2件が合格した。以下の表は初回検証の記録。[試験ログ](step2.5-verification.log) と [引き継ぎ条件](step3.md) を参照。

|区分|結果と証拠|
|---|---|
|成功|scripts/preflight.py、scripts/check.sh。Rust 単体4件、Cucumber 38シナリオ・110ステップ、CLIの排他・強制終了・再開・キャンセルが合格。通常スイートの有料試験は ignore。|
|成功|scripts/demo.sh の [実行記録](../.factory/demo-1798538144-35453/report.json) で初回 unit・bdd が101、修正後7ゲートが0。モックでは2回修正後の成功、上限停止、タイムアウト、保護ファイル変更、通信・利用制限による停止を確認。|
|成功|tests/http_flow.py でメモリ上の HTTP、閲覧権限、決裁の再利用拒否、Fake の修正、試行と成果物の対応、履歴欠落時の失効を確認。tests/role_sessions.py は外部 CLI スタブで Architecture・Harness・Behavior、独立評価、再開を確認。|
|成功|旧実 Codex の保存版を再検査し13件を照合。メモリ上の複製でゲート欠落、ステップ成功行破損、承認失効、実行 ID 不一致、失敗ゲート、承認欠落の全件が REVISION。今回の実 Codex 成功件数には含めない。|
|失敗後に修正|追加の初回37件中5件が失敗。起動不能と権限拒否が FAILED、ゲート欠落、BDD 証拠不足、工程飛び越しで停止しない問題を修正。別途、タイムアウト時の部分出力を Red と誤認したため、非ゼロ終了を必須化。事前検査の旧12件固定も更新。|
|実行不能|serve は loopback bind、Playwright は Chromium の Mach ポート登録、実 Codex は app-server 初期化で権限拒否。実 Smoke の成功アサーションは修正前後とも失敗。Factory の状態は FAILED から BLOCKED に変化。サンドボックス外の実行申請は環境ポリシーで拒否。jsdom は未導入、npm のキャッシュなし、名前解決不能。|
|未実施|通常端末での現行版の通し試験、実 Codex の全役割・複数回修正と実サービスでの制限誘発。利用枠を考慮し後者の異常系にはスタブを使用。|

### サンドボックス外での再検証と残存リスク

- Playwright は Chromium と localhost の実 HTTP で起動し、承認操作、Fake の初回失敗と修正、2試行目の完了、統合7ゲート、S1 の検証を確認した。終了コード0。
- 実 Codex Smoke Test は99.64秒で1件合格。Rust から非対話で起動し、1試行で COMPLETED とセッション ID 取得を確認した。終了コード0。
- 今回は上記2件のみ実行した。許可済みのローカルプロセスで起動できたため、前回の権限エラーによる保留を解除した。利用者のターミナルでの手動起動、jsdom、実 Codex の複数回修正は今回の対象外。

Cucumber の出力書式、ローカルの信頼境界、意味的網羅と中断直後の重複実行の制約は残る。未知の権限エラーやサービス障害の分類には標準エラーとイベントの調査が必要。BLOCKED は工程停止を示し、原因には環境不備、証拠不足、ポリシー違反を含む。ゲートの not executed は未実施、spawn エラーは実行不能。ログに認証キーや未精査の実プロンプトを転載しない。

## Multi-Project Support（2026-12-29）

調査時点で Step 1 はファイル単位の許可範囲、検証コピー、任意のゲート配列を実装済みだった。Step 2 は版別のレビュー履歴と承認失効に対応していた。Git ルートの指定、導入時の設定と版管理、開発用バイナリに依存しない Step 2、案件別の検索と知識の昇格を追加した。[導入手順](projects.md) を参照。

- scripts/check.sh は 39 シナリオ・114 ステップと通常テストが合格。scripts/demo.sh は初回 unit と bdd の失敗後、2 回目に全 7 ゲートが合格。
- 一時領域に cargo install --debug --locked した CLI で tests/projects.py が合格。新規・既存の独立した Git リポジトリで、Codex スタブによる候補生成、Python コンパイルと JavaScript ファイルの内容検査、同一 ID の状態・成果物・レビューの分離、別案件の承認拒否、コミット別検索、昇格、リンクと範囲外指定の拒否を確認。JavaScript の実行や実案件の E2E は含まない。
- tests/role_sessions.py は初回に Red の証拠不足で停止。Cargo をオフラインにし、一時ビルド先を指定した再試験で合格。tests/http_flow.py も合格。tests/browser.cjs は Chromium で承認、修正、統合 7 ゲート、S1 の検証完了を確認し終了コード 0。
- 今回は利用枠を消費する実 Codex Smoke Test を未実行。jsdom は未導入で npm レジストリの名前解決もできず、tests/console.cjs は未実行。

残課題はルート直下に実装とテストが混在する構成への対応、Step 2 の Cucumber 出力形式の汎用化、実行コマンドの OS レベルの隔離、レビュアーの本人確認。検索は許可したファイルの部分一致で、全文検索サーバーや自動プロンプト挿入は導入していない。

## Step 2.6（2026-12-29）

通常入口は [develop](develop.md)。仕様策定・決裁、設計、検証用コピーと Cucumber の準備、Red、Step 1、別セッションでの評価、条件付き決裁、候補反映・再検証を接続した。実行中は develop で保存時点の状況を閲覧できる。版内では R・B・N・A を固定し、完了版の検証コードを次版の回帰ゲートにも追加する。版をまたぐ同一意味の判定はモデルと人間レビューに依存する。

- tests/unified.py はテスト内で決裁を模擬し、実装用 Codex をスタブに差し替える。Cucumber と Chromium、Rust の検証と反映は実際に動かす。これは実利用者の受入とは別の試験。
- 実案件は Factory の隣の独立 Git リポジトリ Factory26Watchlist。通常入口に要求を入力し、仕様 v1 の利用者承認後に開始。初回の A9 失敗は Step 1 の再試行で修正した。独立評価が A8〜A10 の証跡不足、次に A8・A9 の不足を指摘し、いずれも反映を止めた。検証側に実測した通信先、Chromium・画面サイズ、別プロセスでの同一 URL、静的 HTTP 配信、保存例外の注入、表示テキスト検査を追加した。
- 制約は信頼できる単一ユーザー、同一ファイルシステムでのディレクトリ退避、対応するスタックと操作語彙、同時開発一件。強制終了時のディレクトリ交換の復旧、OS レベルの隔離、本人認証、既存テスト基盤の自動探索、複雑なサーバー構成の自動構築は残課題。画面の日本語検査は指定文字列と文字種の照合で、翻訳品質の保証はない。検証基盤の再試行では再設計と実装を伴う場合がある。

### 実利用者による受入結果

Factory26Watchlist の仕様 v1 を利用者が一括承認した。実 Codex の独立評価で三度停止し、Factory の検証機能を改善して develop --resume から再開した。最後の指摘には、既存の全操作を維持してタイトル完全一致を追加する QA、aria-label の収集、HTTP ヘッダー名の記録と Cookie 拒否で対応。実装の手動コピーや外部テスト結果の転記は行っていない。初期の実装セッションで日本語パスを含むコマンド実行失敗のログがあり、Codex 側の再発リスクが残る。

- 最終 run は step2-0749e9226ebd604e。追加検証の Red で全10件が振る舞いの失敗、同一候補での再検証と反映後の統合で10件合格。独立評価 gaps は空。R1〜6、B1〜6、N1〜4、A1〜10 が合格した。案件内 .factory/development/current.json に履歴、結果、評価、統合証跡を保存。候補と app のツリー SHA-256 は 06aaeff4f9ce1b5c92cc26f6db900c8b85eb653657dbd1d59d456ad4fef53f99。Git コミットは行っていない。
- scripts/check.sh は40シナリオ116ステップ合格。scripts/demo.sh は2回目に全7ゲート合格。role_sessions.py、http_flow.py、console.cjs、browser.cjs、unified.py が合格。実 Codex の利用は映画アプリに限定し、旧 codex_smoke の個別実行は省略。複数ブラウザエンジン、同名映画の操作、外部サーバー構成の受入は未実施。
- Step 3 の開発着手は静的 Web の検証済み範囲で可能。スタック拡大と強制終了時の復旧は運用拡大前の課題。

## Step 3 の保証範囲と残課題

[操作・比較結果](context.md)。既存の実行・承認経路に接続し、必須情報、再構築、推定の除外、仕様とテストの探索、改善案の副作用、独立採点をCucumberで検査する。全体の意味的正しさ、欠陥ゼロは保証しない。

- Rustのsynは構文解析。単一ファイルの同名一致は候補。動的呼出し、マクロ展開、型・モジュール解決、他言語の意味解析は未対応。DB、イベント等は宣言で補う。許可範囲は影響範囲の上限候補に過ぎず、過大・過小検出がある。
- Knowledgeの衝突はID・ピン・文字列比較。自然言語間の論理矛盾や類義語は人間が判断する。推定の自動昇格なし。履歴は通常開発の直近8版、実装パスに関する最大40コミット。画面は500ノード・1000辺までのスナップショット。
- Behavior Backfillは既存delivery-bddの操作履歴と明示したPython CLI入力に限定。汎用の観測収集、入力生成、テスト自動採用は行わない。改善候補の実装・適用は別変更。学習による再発率低下は未測定。
- 実装用Packet以外の仕様策定・独立レビューでは原本の全文を扱う工程が残る。大規模案件での探索速度、メモリ上限、トークン削減、実Codexでの成功率・単価・昇格効果、実利用者の新しい決裁は未検証。今後は複数ドメインの独立課題、反復測定、証拠付きの追加アダプタを優先する。

### Step 3 の確認記録

- scripts/check.sh はチェック、Clippy、Rust単体4件、Cucumber 46シナリオ・128ステップ、CLI中断試験、整形確認に合格。課金を伴う codex_smoke は除外。
- scripts/demo.sh はCargoの名前解決に失敗した初回を中止し、キャッシュで再実行。unit と bdd が初回101、2回目は全7ゲートが0。
- tests/browser.cjs で模擬承認から統合と改善案・グラフ探索まで、tests/unified.py で通常開発と追加検証を確認。Eval比較表はjsdomで5行を確認。tests/efficiency.py は両プロトコルのモデル切替・費用計算・ゲート保持に合格。テストの決裁とエージェントは模擬。
- tests/role_sessions.py はスタブでDeveloperとRefactorからJIT検索を実行し、別セッション・条件付きレビュー・統合完了を確認。

## Step 3.1（2026-12-31）

[設計・運用準備・不変条件別結果](step3.1.md)。v0.2.0の設定診断・バックアップ・移行・ロールバック、ポリシー指紋、共通レビュー、必須ゲートの照合、永続利用量、Mandatory Context、学習台帳と条件統一Evalを確認。Factoryの同一OSユーザー信頼境界、現行アダプタの対象外、実モデル未検証の区分を明記した。[決定論的検証ログ](step3.1-verification.log)。
