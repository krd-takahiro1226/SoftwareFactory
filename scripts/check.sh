#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
cargo check --all-targets
cargo clippy --all-targets -- -D warnings
cargo test
cargo fmt --all -- --check
python3 tests/hardening.py
