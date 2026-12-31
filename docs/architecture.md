# 構成と検証境界

CLI → execute（ロック、復元）→ drive（状態遷移）→ Runner → verify → Report の順に呼ぶ。Runnerの出力は完了判定に使う証拠の一部で、自己申告の文章は判定に使わない。

| 現在 | 許可する遷移先。全非終端からのFAILED、BLOCKED、CANCELLEDは共通 |
|---|---|
| PENDING | IMPLEMENTING |
| IMPLEMENTING | VERIFYING、復旧時のREWORK |
| VERIFYING | COMPLETED、REWORK |
| REWORK | IMPLEMENTING |
| COMPLETED、FAILED、BLOCKED、CANCELLED | なし |

タスクIDは実行の単位。FactoryルートのOSファイルロックを実行中保持し、同時起動を拒否する。状態と試行履歴は一時ファイルからrenameで置換する。再開時には元ソース、承認済みファイル、設定の一致を検査する。プロセス中断時は中途半端な証拠を採用せず、残り試行でやり直す。完了済みレポートは検証当時のスナップショットについての記録で、その後のworkの内容を保証しない。

Codexはworkをカレントディレクトリにし、exec --json --sandbox workspace-write --no-subagents --ephemeral --skip-git-repo-check で起動する。標準入力はJSON。thread.started、turn.completedとusageを読み、未知イベントも保存する。失敗イベント、JSON破損、異常終了、タイムアウトは停止する。通常のゲート不合格は失敗記録を次の依頼に添付する。キャンセルと時間制限は子プロセス実行中に約40ms間隔で監視し、Unixプロセスグループを停止する。ファイル処理中の停止は次の判定点まで遅れる。

workはタスク固有のファイルコピー。元と候補の相対パス、モード、内容を比較し、追加・削除・変更を検査する。保護ファイルや許可外の変更があれば外部コマンドは実行しない。候補のSHA-256は整列した各パスと内容の長さ・値、モードから算出する。承認済みのテストとStep Definitionはverifyにだけ追加する。最終ゲート定義はwork外のタスクJSONからロードする。検証後に入力ファイルの変更を再確認する。言語固有のコマンドはJSON、Rustサンプル用の意図的な誤実装はFakeに限定する。

## 信頼境界

Git Worktree、コピー、変更検知は完全なセキュリティ境界にならない。Codexサンドボックスの書き込み範囲は利用者の設定にも依存する。Factory本体、状態、正本をworkに入れず、追加の書き込み先や承認バイパスを指定しない。検証コマンドと生成コードは同じユーザー権限で動き、悪意あるビルドスクリプト、バックグラウンドプロセス、検査中に変更して戻す操作、偽の成功終了を防げない。親の強制終了時には子が残り得る。信頼できないコードや秘密を扱う用途には使用しない。

## Step 2 の構成

```text
自然言語 + 信頼済みタスク JSON
  → Planner → QA → Architect → spec.validate → draft
  → Intent × 2 → Behavior → 条件付き Architecture
  → inspect (Red) → 条件付き Harness
  → 依存順に run (Developer → verify → 修正)
  → Refactor → White (Reviewer + Adversarial Tester)
  → 条件付き Behavior → inspect (統合) → リリース判定
```

workflow/factory.py は CLI と 127.0.0.1 限定の HTTP サーバーを提供する。静的ファイルは固定の 2 経路に限る。JSON API は Host、Origin、サイズ、キー、操作項目を検査する。承認用キーはサーバーのメモリに置き、Codex のプロンプトや環境変数に渡さない。ブラウザは textContent で成果物を表示する。状態は同一ディレクトリ内の rename で保存し、プロジェクト横断の flock と Step 1 の既存ロックで直列実行する。実行中の他プロジェクトへの書き込みは再試行が必要になる。

workflow/spec.py の SCHEMA と validate が構造化成果物の実行可能なスキーマ。全行がプロジェクト版と一致する正整数 version、版内で一意な id を持つ。requirements ← rules ← scenarios ← tasks ← results の逆引きで検証結果から要求に戻れる。nonfunctional と decisions は requirements を参照する。depends は tasks の DAG。仕様は spec に固定し、結果を別の results に追記して結合検査する。形式的な参照は意味的な網羅を証明しない。

workflow/engine.py は直列の独立セッションで成果物を先に提案し、工程順に利用を許可する。agent の自己申告には決裁権がない。承認は版、仕様・入力・設定の SHA-256、工程ごとの証拠、使い切りのレビュー ID に結び付く。意味変更の可能性がある場合は保守的に全承認を失効する。失効前の決定とコメントも残す。旧承認済みシナリオの ID、タイトル、ステップ列を比較し、正本変更、権限・ゲート変更も審査対象にする。初回の設定は利用者が信頼する起点となる。

Red と統合検証は Rust の inspect が verify を再利用する。終了コード 0 は証拠収集の成功を表す。各ゲートの合否は呼び出し側が検査する。生成 feature は正本の一時コピーだけに追加する。タスクごとに既存テストと着手済みシナリオを累積し、最後は全件を再実行する。独立評価者は候補コードと実測結果を受け取る。White の推測は別欄に保存し、レビュー後も業務仕様に自動転記しない。

## 複数リポジトリの境界

`factory --project PATH` は明示された Git ルートを作業基準とする。インストール済み Rust CLI が同梱の Python と画面を一時展開し、隔離モードの Python で project.py を起動する。Step 2 の子プロセスも同じ CLI を使用する。旧来の直接実行にはこの入口の制約は適用されない。

factory.json の案件 UUID と .factory/project-id を照合する。状態、ロック、候補、承認はチェックアウト内で完結する。入力ツリーと状態のリンクを起動時に検査する。検証用 verify 内のビルド出力は再利用しないため走査を省く。ゲートや生成コードの OS 権限、検査後のファイル差し替え、環境変数や外部ツール固有のキャッシュは隔離しない。厳密な隔離には別ユーザーやコンテナなどの実行環境が必要になる。

Project Knowledge は案件で指定した Git の blob を検索時に取得する。Global Knowledge は利用者のホーム配下の明示的な共有領域で、提案と承認を分ける。案件内の原文や検索結果を暗黙に共有しない。昇格内容の匿名化はレビューに依存する。

## 通常開発

project.py の develop → develop.py の仕様レビュー → 事後設計・QA → engine.inspect の Red → engine.run_task → 独立セッション → 必要時に統合レビュー → ディレクトリ反映 → engine.inspect の順。通常開発と旧Step 2は版付きのリスク判定を共有し、承認・証跡の形式に応じて検査する。通常開発のCLIとHTTPは同じ決裁処理へ接続する。詳細は [Step 3.1](step3.1.md)。状態の保護は同一 OS 利用者を信頼する。ダイアログや対話端末は本人認証ではなく、OS 自動操作やローカル状態の直接改変は防げない。CLI の検証スクリプトも同じ権限で実行される。反映中は外部編集を停止すること。

## Step 3 の境界

[構成図・機能一覧](context.md)。context.py が抽出、retrieval.py の Store が永続化、search が探索を担当する。Code、Intent、Change は同じDB内でTaskやファイルを共有する論理グラフ。検索結果、改善候補、Eval結果は完了判定の入力にしない。承認・統合ゲートの証拠は従来通り元の成果物で検査する。

JITは読み取り専用でタスク開始時の情報を返す。OSのアクセス制御を強化する機能はない。履歴・Git件名・案件で指定した文書・過去の指摘には秘密を入れない。実装エージェントには非公開の採点入力を渡さないが、同じOSユーザーに対する機密性は保証できない。Backfillの明示的プローブと実モデルEvalではローカルコードが動く。
