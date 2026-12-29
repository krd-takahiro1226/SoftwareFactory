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
