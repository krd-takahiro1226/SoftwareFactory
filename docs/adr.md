# ADR 001　ローカルで逐次実行し、検証側が完了を決める

採用。8GBのMacで試行の再現と調査を優先し、ファイルロック、JSON、独立コピー、同期プロセスを使う。大規模リポジトリのコピーコスト、試行ごとのビルド領域、ログ肥大化を受け入れる。Git履歴やネットワークサービスは不要。

- [OpenAI Harness Engineering](https://openai.com/index/harness-engineering/) を参考にAGENTS.mdを短い案内にし、ルールは機械検査に移した。
- [Anthropicの長時間実行ハーネス](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents) を参考に試行と進捗を保存し、再起動後も調査できるようにした。
- [Building Effective Agents](https://www.anthropic.com/research/building-effective-agents) の評価と改善の反復を、固定の検証器と試行上限で実装した。
- [StrongDM Software Factory](https://factory.strongdm.ai/) を参考に受入シナリオを実装用コピーの外に置いた。
- [Forter Telem](https://blog.forter.dev/telem-teaching-systems-to-keep-promises/) を参考に、完了の約束と破られる条件を外部から確認するシナリオにした。

## ADR Step 2　ローカル承認と検証の分離

採用。Python 標準ライブラリで工程・HTTP・JSON の処理を追加し、Rust の実装ループと検証経路を共有する。外部 DB や常駐キューを必要とせず、既存の Fake と Codex の切り替えを維持できる。Rust と Python の候補ハッシュ形式は揃える必要がある。

承認対象は個別の仕様、入力、設定を含む版全体とする。部分承認の再利用より、古い承認で実装する危険の回避を優先した。変更の意味を機械的に断定できないため、テストやゲートの強化でも Harness Review が発生し得る。レビュー履歴はローカル監査用で、同一 OS ユーザーからの改ざん耐性はない。

## ADR Step 2.5　完了時と参照時の証拠照合

採用。既存の Rust Runner、Python 工程、JSON を維持する。子プロセスの起動失敗と確認済みの Codex 初期化権限エラーは BLOCKED にする。通常の異常終了とタイムアウトは FAILED に残す。原因の特定には report.json の出力を使う。

工程番号や終了コードだけでは、欠けたゲートや途中までの出力を検出できない。Red は実際の非ゼロ終了と生成テストの失敗を要求する。統合時は構成順のゲート、候補ハッシュ、生成 Feature 内のシナリオ名と全ステップの成功行を照合する。完了時と完了済みプロジェクトの参照時に、版、最新の承認、試行と結果、独立評価も再検査する。旧履歴は試行の state 欄がないため、既存のゲート証拠を照合して互換性を保つ。標準出力の書式が変わると停止するため、将来は Cucumber の構造化イベントに移行する。

## ADR　インストール済み CLI と案件の分離

既存の Task はコマンド配列と編集許可範囲を持ち、実装と検証を分離できる。新しい Runner は追加せず、Git ルートと設定を決める入口を設けた。実行ファイルに Step 2 を同梱し、対象リポジトリから開発用 target/debug への依存をなくす。互換版は完全一致とし、共通の実行条件は初期化時に案件側に固定する。ゲートや実行設定の変更は再承認の対象になる。

案件の識別には移動や clone でも維持される UUID を使い、検索はコミット単位で明示したファイルに限定する。検索速度よりも古い内容や意図しないファイルを混ぜないことを優先し、毎回 HEAD から構築する。昇格では原文を自動転記せず、汎用化した本文と根拠、出典を含む提案のハッシュで決裁対象を固定する。

## ADR Step 2.6　通常開発の承認と反映

旧版のレビューを途中で変更すると進行中の版と決裁対象が食い違うため、project の develop に専用の状態遷移を追加した。Step 2 のセッション、ロック、入力ハッシュ、Step 1 呼び出しと検証関数を共有する。人間の決裁は仕様案の確定前と必要時の統合前に置く。工程の選択や承認用引数を外側のモデルに渡さない。

QA が提案する操作列を固定の Step Definition で実行する。Cucumber の JSON と各操作の結果が揃うことを要求し、終了コードだけの成功を防ぐ。既存ゲートの後に必須の受入ゲートを追加する。作業ツリーの変更検知と復旧を単純にするため source 単位で退避し、反映後にも隔離コピーで全ゲートを再実行する。

## Step 3　探索と学習を検証から分離

- [Context Engineering](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents) を参考に、必須の目的・規則と予算内抜粋を分け、作業中の探索は期限をタスク中に限定したCLIで行う。実装用コピーにDBやテストコードを追加しない。
- [GraphRAG](https://github.com/microsoft/graphrag) の関係をたどる考え方を小規模なSQLiteと決定論的な抽出に限定した。各回の再構築で失効処理を単純化する。常駐DB、LLMによる抽出、埋め込みモデルの採用は実測後に判断する。
- [Harness Engineering](https://openai.com/index/harness-engineering/) と [StrongDM](https://factory.strongdm.ai/) を参考に、制約・独立検証を実行環境側で扱う。改善候補を適用する権限を検索系に持たせず、従来の人間決裁を維持する。
- [Telem](https://blog.forter.dev/telem-teaching-systems-to-keep-promises/) を参考に外部から観測した操作と応答に出典を付け、仕様化を別判断にする。[Evals](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) を参考に、課題・実行方式・採点入力を分け、実際の成果物を検査する。Fakeは回帰用で、モデルの能力評価には使用しない。

## ADR Step 3.1　制御ポリシー、永続利用量、互換性

承認のない通常開発の反映を防止するため、版付きの共通リスク・品質判定と、入力・設計テスト・実候補・証跡に結び付けた段階的決裁を導入する。意味的安全性が判断できない実差分は人間の統合レビューを要求する。必須ゲートは対応スタックと変更リスクで定義し、欠落は停止条件とする。候補のみを生成する開発者用Step 1と通常開発の完成認定は別の証跡とする。累積利用量の起動前予約を永続化し、途中終了の予約を再開時に消費済みとして扱う。リリース版と各スキーマを分離し、移行は既知設定のみを対象にし、旧証拠を保持する。検索インデックスと永続台帳を分離する。詳細は [Step 3.1](step3.1.md)。
