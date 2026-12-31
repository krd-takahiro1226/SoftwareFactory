# Verification-Driven Software Factory

Software Factory は、日本語で依頼した機能を Codex に実装させ、テストで動作を確かめながら Git リポジトリに反映するローカルの開発ツールです。ターミナルから `factory` コマンドで使います。

たとえば「映画を登録して、未鑑賞の作品だけ表示したい」と依頼すると、まず何ができれば完成かを示す仕様案が届きます。**利用者は仕様、設計とテスト、最後に実際の変更内容を確認します。** Factory は承認と必須チェックの結果を確認し、対象のコードを更新して再検証します。Git へのコミットは利用者が行います。

| 目的 | 最初にすること |
|---|---|
| Codex を使わずに仕組みを試す | [加算のデモ](#加算のデモ)で、失敗から修正までを見る |
| 新しいアプリを作る | [通常開発の手順](#通常開発の手順)で、静的 Web アプリを作る |
| 既存のアプリを変更する | [既存のリポジトリで使う](#既存のリポジトリで使う)で、対象と設定を確認する |

## 全体構成

Factory 本体と、開発対象のアプリは別の Git リポジトリに置きます。本体から一度 CLI をインストールすれば、以後は `--project` で対象を切り替えられます。

```mermaid
flowchart TB
    user["利用者"] -->|依頼・承認| cli["factory CLI"]
    user -->|閲覧・承認| web["レビュー画面"]
    subgraph factory["Factory 本体"]
        cli --> flow["開発の進行・承認の管理（Python）"]
        web --> flow
        flow --> runner["実装の依頼・検証の実行（Rust）"]
        support["Context・Learning<br/>関連資料の検索・過去の指摘の再利用"] -.-> flow
    end
    runner <-->|実装依頼・修正| model["Codex CLI"]
    subgraph repo["開発対象の Git リポジトリ"]
        config["factory.json<br/>設定と検証コマンド"]
        app["app/<br/>アプリの実装"]
        tests["approved/<br/>既存テストの原本"]
        state[".factory/<br/>作業用・検証用コピー、承認記録、結果"]
    end
    config --> flow
    app -->|コピー| state
    tests -->|検証時に追加| state
    runner -->|実装・検証| state
    flow -->|承認・検証後に反映| app
```

図のフォルダ名は新規作成時の例です。Codex が編集する作業用コピーと、テストを実行する検証用コピーを分けています。`.factory/` は案件ごとにローカルで保存し、Git の管理対象から外します。

## 依頼から完了まで

```mermaid
flowchart TD
    request["日本語で依頼"] --> spec["① 仕様を確認・承認"]
    spec --> plan["② 設計・受入テスト・検証コマンドを確認・承認"]
    plan --> red["実装前に新しいテストが意図どおり失敗するか確認"]
    red --> work["Codex が作業用コピーを編集"]
    work --> check{"別コピーで必須チェックに合格？"}
    check -->|不合格・上限内| work
    check -->|合格| audit["別のセッションで検証漏れを評価"]
    audit -->|問題なし| review["③ 差分と検証結果を確認・承認"]
    review --> apply["アプリに反映して統合テスト"]
    apply -->|合格| done["COMPLETED"]
    apply -->|失敗| restore["元の実装に戻して停止"]
```

番号の付いた箇所が利用者の判断するタイミングです。たとえば「未鑑賞だけ表示」の場合、①で鑑賞済みの作品を隠す条件、②で両方の作品を登録して絞り込むテスト、③で実際の差分とテスト結果を確認します。変更のリスクに応じて追加の確認があります。

## 加算のデモ

Rust 1.89 以上、Cargo、rustfmt、Clippy、Python 3.10 以上を用意し、**この README があるディレクトリ**で実行します。初回は依存ライブラリの取得にネット接続が必要です。[Mac での準備](docs/demos.md#macでの準備)も参照してください。

```sh
scripts/demo.sh
```

このデモは図の「編集 → 必須チェック → 修正」の部分を固定応答で再現します。初回はわざと引き算を実装するため、単体テスト（`unit`）と振る舞いのテスト（`bdd`）が失敗します。2 回目に足し算に直して **7 項目すべてが終了コード 0** になれば成功です。最後に詳細レポートのパスが表示されます。

## 通常開発の手順

現在の対象は、ブラウザで直接開ける静的 Web アプリと、標準入力を読んで正常終了する既存の Python・Node.js スクリプトです。専用サーバー、独自ビルド、外部通信が必要な Web アプリには対応していません。

**実行前に**、仕様の作成から Codex の利用枠を消費し、要求、コード、テスト、ログがモデルに渡ることを確認してください。検証コマンドは自分の OS 権限で動きます。秘密情報を含まない、信頼できるコードと設定だけを扱ってください。[検証と分離の限界](docs/architecture.md#信頼境界)

### 1. Factory をインストールする

Rust 1.89 以上と Cargo、Git、Python 3.10 以上（SQLite FTS5 の trigram 対応）、Node.js 22 以上と npm、ログイン済みの Codex CLI を用意します。Factory 本体のルートで実行します。

```sh
cargo install --locked --path .
factory --version
```

通常開発では必要に応じて Cucumber.js と Playwright を `~/.software-factory/verification` に導入します。Web の検証には Chromium もダウンロードします。

### 2. 新しいアプリを作って依頼する

まだ存在しないパスを指定します。`new` が Git リポジトリと初期設定を作ります。

```sh
factory --project ~/movies new
factory --project ~/movies develop '映画を登録し、鑑賞済みに切り替え、未鑑賞の作品だけを表示できる日本語の静的Webアプリがほしい'
```

### 3. 仕様を確認し、開発を進める

初回は仕様案を表示して停止します。要求（R）、業務ルール（B）、非機能要件（N）、受入条件（A）を読み、依頼した動作が受入条件に含まれるか確認します。次のコマンドでレビューに進みます。

```sh
factory --project ~/movies develop --resume
```

Mac ではダイアログ、ほかの環境では対話端末で判断します。レビュー待ちで停止したら、同じ `--resume` で続けます。反映中は対象ファイルを編集しないでください。

| 状況 | 操作 |
|---|---|
| 現在の状態だけ見たい | `factory --project ~/movies develop` |
| 仕様を直したい | `factory --project ~/movies develop --revise '絞り込みを解除すると全作品に戻ることも確認する'` |
| `BLOCKED` で停止した | 表示された原因を解消してから `--resume`。入力が変わった場合は再提案・再承認が必要 |

### 4. 完成した変更を確認する

`COMPLETED` になったら、`~/movies/app/` の実装と Git の変更一覧を確認します。新規ファイルも確認し、次の依頼の前に必要な変更をコミットしてください。

```sh
git -C ~/movies status --short
git -C ~/movies diff
```

受入条件ごとのテスト結果、独立評価、統合結果は `~/movies/.factory/development/current.json` に残ります。[結果の読み方と再開方法](docs/develop.md)

## 既存のリポジトリで使う

インストール後、導入先の Git ルートを指定して初回のみ実行します。以下の `~/existing` は実際のパスに置き換えてください。

```sh
factory --project ~/existing init
```

`init` は設定とディレクトリを作り、`.gitignore` に追記します。既存コードは移動しません。[案件設定の例](docs/projects.md#案件ごとの実行設定)に沿って `factory.json` の `task` を確認します。

| 項目 | 指定するもの |
|---|---|
| `source` / `approved` | 実装とテスト原本を置く別々のサブディレクトリ。重ねたときにファイル名が衝突しないようにする |
| `allowed` | 編集を許可するファイルの `source` からの相対パス |
| `gates` | 変更後も合格する必要がある既存テストなどのコマンド |

既存テストの合格を確認し、設定と入力をコミットしてから `factory --project ~/existing develop '変更したい内容'` で依頼します。以降のレビューと結果確認は新規の場合と同じです。

## 詳細資料

資料中の Step は Factory の開発段階を示します。通常の利用は `develop` から始められます。

| 調べたいこと | 資料 |
|---|---|
| 分割レビュー、中断・再開、対応範囲 | [通常開発](docs/develop.md) |
| 案件別の設定、知識の検索と共有 | [複数の Git プロジェクト](docs/projects.md) |
| 実装・修正の仕組み（Step 1）、レビュー画面（Step 2） | [本体の開発とデモ](docs/demos.md) |
| Context・Learning の構成と評価（Step 3） | [検索・学習・評価](docs/context.md) |
| 利用上限、旧版からの移行（Step 3.1） | [運用と移行](docs/step3.1.md) |
| 内部構造、設計判断、検証済みの範囲 | [検証境界](docs/architecture.md)・[ADR](docs/adr.md)・[実装状況](docs/status.md) |
