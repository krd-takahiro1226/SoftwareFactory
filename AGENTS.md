# 作業案内

- まず [利用手順](README.md) と [検証境界](docs/architecture.md) を読む。
- 業務ルールの変更は [Gherkin](tests/features/factory.feature) から始める。
- 変更後は `scripts/check.sh` と `scripts/demo.sh` で確認し、未実行項目を明示する。
- 設計理由は [ADR](docs/adr.md)、残課題は [実装状況](docs/status.md) に記載する。
