# Step 3 への引き継ぎ

## 現在の契約

- 入口は[レビュー画面のデモ](demos.md#step-2-を試す)の draft、serve、resume。CLI から承認操作は提供しない。レビュー用キーはプロセスごとに再発行する。
- `workflow/spec.py` がスキーマとポリシー、`workflow/engine.py` が工程と永続化、`workflow/factory.py` が HTTP 境界。全工程の番号は PHASES の 0 始まりの添字。工程の順序を変更するときは保存データの移行が必要。
- `project.json` は project ディレクトリ名、version、成果物 ID で追跡する。spec は承認対象。results は実測値、evaluation は独立評価、verified は統合時のシナリオ実行確認。変更時に元 ID を維持しないと削除と追加として表示される。
- `inspect` は Step 1 の保護・範囲検査と外部ゲートを再利用する。正式な完了判定は Step 2 の COMPLETED。保存済みの履歴と作業コピーを一緒に保全する。テストやビルドの出力には秘密情報が含まれ得る。
- Red は生成した feature で実際に失敗したステップを要求する。既に全件成功する変更や未定義ステップは停止する。英語キーワードの通常 Scenario と cucumber-rs の標準出力に対応する。既存の正本は常に実行する。差分は生成された承認シナリオ間で取り、外部正本の変更はハッシュ比較でレビューに回す。
- 各役割の入力は既存の正本とテキストのソースに限る。既存のステップ定義で表せない要求には先に信頼できるハーネスを用意する。再提案は版を更新し、修正コメントを Codex に渡す。Fake は固定例のためコメントから新しい実装を推論しない。

## 次の優先事項

1. 実 Codex の各役割で JSON 出力とモデル別の制限を測定し、構造化出力・サイズ制限・中断再開を改善する。Mac 上の Chromium で tests/browser.cjs を定期実行する。
2. ローカルキーを個人認証に移行し、承認監査ログと正本をワーカーから書き込めない領域に置く。ゲートは独立した CI で実行し、候補・テスト・設定のハッシュに署名した証跡を照合する。
3. Cucumber の構造化された実行イベントを取り込み、シナリオ単位の結果、Scenario Outline、複数言語、外部正本の差分を扱う。用語やフラグで拾えないリスクは独立 QA と人間が引き続き評価する。
4. ローカルロックを永続キューとリースに発展させる。工程途中で落ちても同じ実行 ID と証拠で復旧できるようにする。8 GB 機の並列数は 1 を維持し、ログ保持期間とビルド領域の上限を設ける。

回帰の基準は scripts/check.sh、scripts/demo.sh、tests/console.cjs、tests/role_sessions.py。最後の試験は一時ディレクトリ内で Codex CLI をスタブに置換して、条件付きレビュー、White、Refactor と役割別の入出力を検査する。

## Step 2.5 以降の取り込み条件

- 同じプロジェクトの入力と作業コピーを参照できる場所で、API または engine.check で再検査し、現行版の COMPLETED だけを対象にする。読み込んだ JSON の status 単独で判断しない。検査エラーや欠落時は取り込みを停止する。
- 検証済みの振る舞いは verified の ID に限定する。spec.request → requirements → rules → scenarios → tasks → results.run → .factory/実行ID/report.json の対応と、最終 candidateHash、integration を一緒に保持する。Refactor があれば最終候補は refactor.run に対応する。
- spec.decisions は当該版の設計判断、reviews は人間による審査履歴。各レビュー ID の最終イベントと対象の版・証拠を確認する。history、各 attempts、旧版、失敗出力は原因調査用に保持する。未承認、失効、却下、推測、未検証、失敗した試行の内容を確定知識に取り込まない。Fake とスタブの結果は試験用に限定する。
