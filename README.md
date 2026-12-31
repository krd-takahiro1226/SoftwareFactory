# Verification-Driven Software Factory — Step 3.1

[Context Engine・Learning Engineの利用手順、構成図、機能一覧、Evalと未検証事項](docs/context.md)。検索と学習にはPython標準のSQLite FTS5を使用します。

[Step 3.1 安定化・移行・保証範囲](docs/step3.1.md) を参照してください。

通常開発は [develop の利用手順](docs/develop.md) から開始してください。以下の Step 1 と Step 2 のデモは開発者向けです。

Rust 製の Step 1 CLI と Python 標準ライブラリの Step 2 レビューコンソールです。作業コピーに対して実装を依頼し、別の検証用コピーで承認済みテストと品質ゲートを実行します。完了条件は必須ゲートすべての合格です。

**Step 1 の過去の検証状況**　Rust 1.101.0で通常の品質チェックと[Fake Runnerのデモ](docs/demo-report.json)が合格しました。実CodexのSmoke Testも通常のMacターミナルからの実行で合格しました（63.97秒、利用者提供ログ）。[実測ログ](docs/verification.log) と [実装状況](docs/status.md) を参照してください。

## 独立した Git リポジトリで使う

Factory 側で `cargo install --locked --path .` を実行します。新規は `factory --project /path/to/new new`、既存は `factory --project /path/to/repo init` で導入します。[案件設定・実行・Knowledge の日本語手順](docs/projects.md) を参照してください。以降は Factory 本体の開発用デモです。

## Step 2 を試す

Rust の準備は下記を参照してください。Python 3.10 以上を使い、リポジトリ直下で実行します。

```sh
cargo build
python3 workflow/factory.py draft sum '負数とゼロを含む整数を加算したい' --mode fake
python3 workflow/factory.py serve
```

端末の URL を開き、承認用キーを入力します。キーは毎回発行され、閲覧用キーでは決裁できません。端末出力をログに残さず、エージェントにキーを渡さないでください。承認者名は自己申告です。信頼できる単一ユーザー環境でのみ使ってください。

1. 要求整理、要件定義、受入仕様定義を順に確認します。要求、業務ルール、判断表、Gherkin、実行設定を確認してから、名前を入力して各工程を承認します。
2. 条件付きレビューがなければ、Red、Step 1 の実装と修正、独立評価、統合検証まで自動進行します。ビルドに数分かかります。進行中の画面は自動更新されます。品質ゲートと Behavior Diff を開き、実行確認と推測を区別して確認してください。完了はローカル候補に対する判定です。配布や原本への反映は行いません。
3. 却下、修正要求、入力変更、BLOCKED の場合は原因を確認し、同じ名前で修正した要求を draft に渡します。旧版は保存され、新しい版の承認が必要です。READY のまま中断した場合は `python3 workflow/factory.py resume sum` で再開します。中断中の Step 1 試行は別 ID で再実行されることがあります。

fake は既存の加算サンプル専用の固定応答です。自然言語からの汎用生成には、ログイン済みの Codex CLI と利用枠を用意し、`--mode codex --task tasks/add.json` を指定します。要求・テスト・ソース・検証ログが Codex に渡ります。秘密情報は含めないでください。独自タスクには UTF-8 の正本と実装、tests/features 配下を実行する必須 bdd ゲート、既存の Cucumber ステップ定義が必要です。[仕様と制約](docs/step3.md) を確認してください。

状態は `.factory/projects/名前/project.json`、過去版は同じ場所の v番号.json に保存します。候補と試行ログは results の run に対応する `.factory/実行ID/` にあります。Step 1 単体の run は承認フローの外側です。

### 回帰テストと UI テスト

`scripts/check.sh` は Python のルール検査を含む Cucumber も実行します。UI テストは別途、Node.js 22 以上で次を実行します。テスト用依存だけを一時ディレクトリに入れます。

```sh
cargo build
deps=$(mktemp -d)
npm install --prefix "$deps" jsdom playwright
export NODE_PATH="$deps/node_modules"
python3 tests/role_sessions.py
node tests/console.cjs
"$deps/node_modules/.bin/playwright" install chromium
node tests/browser.cjs
```

role_sessions.py は Codex CLI のスタブを使います。2 本の UI テストは一時プロジェクトで承認操作を模擬し、実際の Rust CLI と Fake Runner を使います。前者は jsdom とメモリ上の HTTP、後者は Chromium とローカル HTTP で検査します。実 Codex の試験は含みません。

## Macでの準備

1. ターミナルでこのREADMEがあるフォルダに移動します。Finderからフォルダをターミナルにドラッグするとパスを入力できます。例は `cd ~/Desktop/趣味/softwareFactory` です。
2. `xcode-select -p` が失敗する場合は `xcode-select --install` でビルド用のツールを導入します。
3. [Rust公式のインストールページ](https://www.rust-lang.org/tools/install) に従い、rustupを標準設定で導入し、ターミナルを開き直します。CargoはRustのビルドとテストを担当するツールです。安定版1.89以上を使用してください。
4. 次のコマンドを1行ずつ実行します。初回は依存ライブラリのダウンロードにネット接続が必要です。デモ結果の自動照合にはPython 3も使います。

```sh
rustup update stable
rustup component add rustfmt clippy
rustc --version
cargo --version
cargo build
cargo fmt --all
./scripts/check.sh
./scripts/demo.sh
```

初回の `cargo fmt --all` はFactoryのソースを整形します。以降の `check.sh` は型検査、Lint、テスト、整形済みかの確認を行い、失敗時に停止します。FactoryのBDDだけなら `cargo test --test behavior` です。通常のテストとデモはCodexを起動しません。

## 修正ループを観察する

```sh
cargo run -- run demo1 tasks/add.json fake
cargo run -- status demo1
```

期待する動作は、初回にFakeが誤って減算を書き、成功を報告してもunitとbddが失敗することです。2回目は失敗したゲート名を含むJSONを受けて加算に直し、7ゲートすべての合格で終了します。`scripts/demo.sh` は毎回新しいIDでこの期待値を検査します。初回ビルドは数分かかる場合があります。

| 場所 | 内容 |
|---|---|
| `.factory/demo1/report.json` | 状態履歴、各試行、イベント、ゲートごとのコマンド・終了コード・出力・理由・SHA-256 |
| `.factory/demo1/2/agent/stdin` | 失敗結果を含む修正依頼 |
| `.factory/demo1/2/verify/` | 2回目の検証用コピーとビルド結果 |
| `.factory/demo1/work/` | 実装成果物。元のsampleには自動反映しません |

実行中に別のターミナルから `target/debug/factory cancel demo1` を実行するか、Ctrl+Cで停止します。強制終了後は同じrunコマンドで再開できます。中断した試行も上限に含みます。終了済みのIDは以前の結果を返します。別の実行には新しいIDを指定してください。終了コードは完了時0、未完了時は非ゼロです。ログにはコードや機密情報が含まれ得ます。共有前に確認してください。

## 設定と実Codex

[tasks/add.json](tasks/add.json) を複製して編集します。パスは起動ディレクトリ基準です。

- `source` は小さな実装用ディレクトリ、`approved` は検証時に重ねる正本です。両方に同じ相対ファイルを置けません。生成物、.git、秘密情報を含めず、各32 MiB以内の通常ファイルに限定してください。
- `allowed` は編集を許可する相対ファイル名の完全一致リストです。シンボリックリンクは拒否します。
- `gates` の各要素には一意のnameと引数配列commandを指定します。requiredとenabledは省略時trueです。必須のまま無効にするとBLOCKEDになります。内部のprotectedとscopeは常時必須です。コマンドはホストで実行されるため、信頼できる設定とコードだけを扱ってください。
- `timeout_secs` はプロセスごと、`total_secs` は停止期間を含むタスク全体の秒数です。`max_attempts` は初回を含みます。全体で1タスク、Cargoは2ジョブです。
- `model` がnullならCLIの既定値です。`effort` には使用モデルが対応する推論強度を指定します。nullならフラグを省略します。

実行環境で `codex --version` と `codex exec --help` を確認したバージョンは0.180.0です。[非対話モード](https://developers.openai.com/codex/noninteractive/) と [CLIリファレンス](https://developers.openai.com/codex/cli/reference/) を参照してください。ログイン済みのCLIを用意し、次のコマンドは**利用枠を消費してよい場合だけ**実行します。

```sh
cargo test --test cli codex_smoke -- --ignored --exact
cargo run -- run live1 tasks/add.json codex
```

1行目は一時ディレクトリで1試行するSmoke Test、2行目は履歴を残す実タスクです。通常のMacターミナルから実行してください。既にサンドボックス内で動作しているCodexから実行すると、子Codexのapp-server初期化が権限エラーになる場合があります。実装用コピーはGit管理外でも利用できます。事前に[分離の限界](docs/architecture.md)を確認してください。
