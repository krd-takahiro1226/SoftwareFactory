# 複数の Git プロジェクトで使う

## 初回だけ行う準備

Factory の独立したリポジトリで以下を実行します。Rust 1.89 以上と Cargo は CLI のビルドに使います。実行には Git、Python 3.10 以上、案件のゲートが使うツールを用意してください。実際に生成を依頼する場合はログイン済みの Codex CLI と利用枠も必要です。

```sh
cargo install --locked --path .
export PATH="$HOME/.cargo/bin:$PATH"
factory --project --help
```

レビュー画面と Python モジュールは CLI に同梱されます。アプリ側で Factory の clone や Cargo プロジェクトの作成は不要です。

任意で `~/.software-factory/defaults.json` に共通の初期値を置けます。例は `{"timeout_secs":600,"max_attempts":3}` です。他に指定できるのは total_secs、model、effort です。初期化時に一度だけ転記され、既存案件には影響しません。

## 新規プロジェクト

まだ存在しないパスを指定します。

```sh
p="$HOME/work/new-service"
factory --project "$p" new
```

Git リポジトリ、factory.json、.gitignore、実装用 app、検証用 approved、資料用 knowledge が作られます。app にアプリを、approved にテストと実行設定を用意します。空ディレクトリは Git に記録されません。次の設定例に進んでください。

## 既存プロジェクト

対象リポジトリのルートを指定します。サブディレクトリ指定は拒否されます。

```sh
p="$(git -C "$HOME/work/existing-service" rev-parse --show-toplevel)"
factory --project "$p" init
git -C "$p" status --short
```

既存の .gitignore に除外設定を追記します。factory.json または .factory が存在すると停止します。既存コードの移動やコミットは行いません。factory.json の source と approved を、それぞれ実装とテストの既存ディレクトリに合わせます。例えば backend と verification を指定できます。両方の直下を同じ階層に重ねて検証するため、同じ相対名のファイルを置けません。ルート直下に実装とテストが混在する場合は、対象を独立したサブディレクトリに整理してください。

## 案件ごとの実行設定

生成した factory.json の project（UUID）と factory_version は維持し、stack、knowledge、task を編集します。下記は Python の例です。knowledge に列挙したファイルは検索前にコミットしてください。

```json
{
  "stack": ["Python 3.12", "pytest"],
  "knowledge": ["knowledge/decision.md", "app/service.py", "approved/tests/test_service.py"],
  "task": {
    "goal": "空の注文を拒否する",
    "source": "app",
    "approved": "approved",
    "allowed": ["service.py"],
    "max_attempts": 3,
    "timeout_secs": 600,
    "total_secs": 1800,
    "gates": [
      {"name": "build", "command": ["python3", "-m", "compileall", "-q", "."]},
      {"name": "lint", "command": ["ruff", "check", "."]},
      {"name": "unit", "command": ["python3", "-m", "pytest", "tests/test_service.py"]},
      {"name": "bdd", "command": ["python3", "-m", "behave", "tests/features"]},
      {"name": "e2e", "command": ["python3", "-m", "pytest", "tests/e2e"]}
    ]
  }
}
```

- source と approved は Git ルート相対の別々のディレクトリです。各 32 MiB 以内で、Step 2 では UTF-8 が必要です。allowed は source 相対のファイル名の完全一致です。絶対パス、親への移動、リンクは禁止です。
- 実装は .factory/実行ID/work、ゲートは試行ごとの verify で動きます。コマンドは引数配列で指定し、既定では全件必須です。protected と scope は常に実行します。
- CLI と factory_version は完全一致が必要です。更新時は設定・ゲートの互換性を確認し、版の変更をレビューしてください。
- 設定、仕様書、設計判断、ソース、テストを Git で管理します。.factory/ 配下の候補、ログ、承認、キャッシュはローカル専用です。秘密は環境別に管理し、入力ツリー、コマンド、要求、Knowledge に含めないでください。.gitignore だけでは入力コピーから除外されません。依存ディレクトリやビルド出力も入力の外に置きます。

## 実行とレビュー

```sh
factory --project "$p" inspect baseline1
factory --project "$p" run change1 codex --developer-only
factory --project "$p" status change1
# 実行中の停止は別端末で factory --project "$p" cancel change1
```

inspect は現状の検証結果を JSON で返します。終了コードに加えて各ゲートの結果を確認します。run は単体の実装依頼です。原本への反映は候補をレビューした後に手動で行います。

承認を伴う Step 2 は次の手順で開始します。別案件の画面を同時に開く場合はポートを変えてください。

```sh
factory --project "$p" draft order '空の注文を拒否したい' --mode codex
factory --project "$p" serve --port 8765
# READY で中断した場合は factory --project "$p" resume order
```

[レビュー手順](../README.md#step-2-を試す)に従ってください。Step 2 の bdd は tests/features/factory_generated.feature を実行し、[既存の Red と成功行の形式](architecture.md)を満たす必要があります。上記の behave 例は Step 1 用です。別形式のランナーには出力の変換が必要です。fake は Rust 加算デモ専用です。

## Knowledge の検索と昇格

```sh
factory --project "$p" search project '注文'
factory --project "$p" search global '境界値'
```

案件の検索対象は knowledge に明記した HEAD の通常ファイルだけです。要求、仕様、設計、コード、テスト、判断を必要に応じて列挙します。各 1 MiB 以下の UTF-8 を対象に部分一致で検索し、.factory/index/案件UUID/コミットID.json に保存します。未コミットの変更、他案件、承認ログは取り込みません。検索結果を自動でモデルに送る処理はありません。

共通化できる内容は skill、quality、prevention から種別を選び、案件名や機密を除いた本文と根拠を提案します。

```sh
factory --project "$p" promote knowledge/decision.md prevention '空入力もテストする' '境界値の漏れが再発した'
```

レビュアーは元資料と出力を照合し、再利用の妥当性、本文・根拠・承認者名に機密がないことを確認します。承認する場合のみ同じ引数に表示されたハッシュと名前を追加します。

```sh
factory --project "$p" promote knowledge/decision.md prevention '空入力もテストする' '境界値の漏れが再発した' --approve '提案ハッシュ' --reviewer '承認者名'
```

元案件・コミット・パスを含む履歴は .factory/promotions に残ります。共通の ~/.software-factory/knowledge に書くのは種別、本文、根拠、承認者名、承認ハッシュです。承認者名は自己申告です。ゲートも同じ OS ユーザー権限で動くため、信頼できるコードと設定だけを使用してください。

設定の更新・移行は [Step 3.1](step3.1.md) を参照してください。
