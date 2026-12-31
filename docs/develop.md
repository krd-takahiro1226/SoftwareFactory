# 通常開発の手順

Rust と Python 3.10 以上、Git、ログイン済みの Codex CLI、Node.js 22 以上と npm を用意します。Factory 直下で `cargo install --locked --path .` を実行します。開発中は `cargo build` 後の `target/debug/factory` でも実行できます。仕様策定から実 Codex の利用枠を消費します。実装、テスト、ログがモデルに渡るため、秘密や信頼できないコードを含めないでください。

## 新規の静的 Web アプリ

```sh
factory --project ~/movies new
factory --project ~/movies develop '映画の登録、鑑賞済み切替、絞り込みができる日本語の静的Webアプリがほしい'
factory --project ~/movies develop --resume
```

初回は必ず仕様で停止します。R は要求、B は業務規則、N は非機能要件、A は必須の受入条件です。各 A の refs に対応する ID を表示します。抜け、曖昧さ、UI 判定、リスクを確認してください。要求入力時に `--split` を付けるか、Factoryのリスク判定が該当すれば要求、業務・非機能、受入を別々に判断します。

利用者が --resume でレビューします。Mac は確認ダイアログ、ほかの環境では利用者の対話端末で決定します。CI からの承認や承認用のコマンド引数はありません。承認後は設計・タスク分解から統合まで自動進行します。設計・受入テスト・ゲートの承認後に実装を開始します。実際の差分は意味的な安全性を機械判定できないため、統合時に候補と独立評価を再審査します。修正する場合は次のように実行します。

```sh
factory --project ~/movies develop --revise '同じタイトルを区別して削除できることも確認する'
factory --project ~/movies develop
factory --project ~/movies develop --pause
factory --project ~/movies develop --resume
```

実行中の中断は前景端末の Ctrl+C を使います。--pause は停止中の案件に使います。再開時には未完了の準備・実装を再試行する場合があります。BLOCKED は原因を解消して再開します。仕様・入力が変われば再提案と承認が必要です。案件内の進行中の要求は一つで、新規要求は前版を保管して置き換えます。

## 既存リポジトリ

```sh
factory --project ~/existing init
# factory.json を対象に合わせて編集し、入力をコミット
factory --project ~/existing develop --split '既存の映画一覧に検索を追加'
factory --project ~/existing develop --resume
```

導入済みなら init は不要です。[案件設定](projects.md) に沿い、task.source に実装だけのサブディレクトリ、task.approved に独立したテスト正本、task.allowed に編集可能な相対ファイル、task.gates に既存試験を指定します。空の allowed は通常開発では設計時に編集ファイルを列挙します。検証コピーでは approved の中身を source に重ねます。既存ゲートも Red 前から通る必要があります。未追跡・無視ファイルを含め入力に未コミットの変更がある場合は停止します。ルート混在、リンク、バイナリ、32 MiB 超の入力は対象外です。

追加検証には ~/.software-factory/verification に Cucumber.js と Playwright を用意し、UI には Chromium を導入します。現在の自動準備対象はブラウザで直接開ける静的 HTML と、標準入力を読み正常終了する既存 Python・Node スクリプトです。UI は一つの必須ゲートで Cucumber の全受入シナリオを Playwright で実行します。アプリサーバー、独自ビルド、外部通信を要する UI には未対応です。検証不能の場合にゲートを削除して続行しないでください。

## 結果を確認する

`develop` の表示と .factory/development/current.json の coverage、red、results、assessment、integration を照合します。各ゲートにコマンド、出力、終了コード、候補 SHA-256 があり、cases とシナリオ先頭の A 番号で対応を追えます。各版は v番号.json に退避します。検証済みの source は自動で置き換え、統合に失敗した場合は退避元を戻します。自動コミットはしません。次の開発前に差分を確認してコミットしてください。

旧 run、inspect、status、cancel と draft、serve、resume は引数を維持した開発者用の個別実行です。案件のrunには明示的な --developer-only が必要です。旧 COMPLETED は通常開発の完成認定に使えません。通常開発のReview Consoleは同じ承認証跡を利用します。コンソールで決裁した後は端末で develop --resume を実行してください。

静的 Web の検証時は検証コピーで 127.0.0.1 の一時 HTTP サーバーを起動します。通信記録とブラウザ環境は delivery-bdd-e2e の result.stdout にある Cucumber JSON の添付データです。完了済みの検証セットも次版で回帰実行します。状態を別のチェックアウトへコピーしないでください。

独立評価で検証漏れが見つかった場合は BLOCKED になります。UI 案件で候補がある場合、--resume は既存の操作列に追加の完全一致検査を挿入し、Red と同一候補の検証を再実行します。追加検査だけでは不足する場合は原因を確認してください。強制終了後や候補・正本の変更時に証拠を手動編集して完了扱いにしないでください。

現行版の累積上限、必須の設計・検証審査と差分審査、リスクごとの必須追加ゲート、移行方法は [Step 3.1](step3.1.md) を参照してください。
