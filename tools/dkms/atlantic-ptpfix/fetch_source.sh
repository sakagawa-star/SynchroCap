#!/usr/bin/env bash
# bug-010: DKMS に渡す atlantic ソース（パッチ適用済み）を作業ディレクトリに作る。root 不要。
# 使い方: fetch_source.sh <出力ディレクトリ>（出力ディレクトリは存在してはならない）
set -euo pipefail

REPO_URL="https://git.launchpad.net/~ubuntu-kernel/ubuntu/+source/linux/+git/noble"
TAG="Ubuntu-hwe-7.0-7.0.0-44.44_24.04.1"
EXPECTED_COMMIT="f8a33f0611396cdbc56531d1da30b903c527f928"
EXPECTED_SHA256="76ff121667e8b5ad56409b0af0487388ea5011abb909976e0f1694b12b4731e7"
ATLANTIC_DIR="drivers/net/ethernet/aquantia/atlantic"

if [ $# -ne 1 ]; then
    echo "使い方: $0 <出力ディレクトリ>" >&2
    exit 1
fi
OUT="$1"
if [ -e "$OUT" ]; then
    echo "エラー: 出力ディレクトリが既に存在する: $OUT" >&2
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

git clone --depth 1 --no-checkout --branch "$TAG" "$REPO_URL" "$TMP/src"
git -C "$TMP/src" sparse-checkout set "$ATLANTIC_DIR"
git -C "$TMP/src" checkout

ACTUAL_COMMIT="$(git -C "$TMP/src" rev-parse HEAD)"
if [ "$ACTUAL_COMMIT" != "$EXPECTED_COMMIT" ]; then
    echo "エラー: コミットが一致しない: $ACTUAL_COMMIT (期待 $EXPECTED_COMMIT)" >&2
    exit 1
fi

ACTUAL_SHA256="$(sha256sum "$TMP/src/$ATLANTIC_DIR/hw_atl/hw_atl_b0.c" | cut -d' ' -f1)"
if [ "$ACTUAL_SHA256" != "$EXPECTED_SHA256" ]; then
    echo "エラー: hw_atl_b0.c の sha256 が一致しない: $ACTUAL_SHA256 (期待 $EXPECTED_SHA256)" >&2
    exit 1
fi

cp -r "$TMP/src/$ATLANTIC_DIR" "$OUT"
patch -d "$OUT" -p1 --forward < "$SCRIPT_DIR/0001-net-atlantic-clamp-negative-mac-adj.patch"
cp "$SCRIPT_DIR/dkms.conf" "$OUT/dkms.conf"

BASE="$(basename "$OUT")"
cat <<MSG

ソースを作成した: $OUT
次に実行する sudo コマンド（tools/dkms/atlantic-ptpfix/README.md の「インストール」を参照）:
  sudo cp -r $OUT /usr/src/$BASE
  sudo dkms add -m atlantic-ptpfix -v 7.0.0-44.44
MSG
