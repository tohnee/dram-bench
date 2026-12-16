#!/usr/bin/env bash
# Debian 13, amd64. Extract pinned binaries without altering the system toolchain.
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(dpkg --print-architecture)" = amd64
test -e vault/deps/klayout || bash containers/bootstrap.sh core
root="$PWD/vault/v3"
mkdir -p "$root/debs" "$root/tools"
get_package() {
    local name="$1" digest="$2" src="$3"
    local file="$root/debs/$name.deb"
    if ! test -s "$file"; then
        curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --retry 3 "https://deb.debian.org/debian/pool/main/$src" -o "$file.tmp"
        mv "$file.tmp" "$file"
    fi
    printf '%s  %s\n' "$digest" "$file" | sha256sum -c -
    dpkg-deb --extract "$file" "$root/tools"
}
get_package iv13 5d7b983a25ef42ee3af7f98fb9e2829265555ac60b6939452a985242504aabbe i/iverilog/iverilog_13.0-2_amd64.deb
get_package sta 070f1da9b307cc9273453ea50e7dffbadf1b95ee8712f2430f518bc7008e4e10 o/opensta/opensta_0~20191111gitc018cb2+dfsg-1.1_amd64.deb
get_package yosys c950e58a1f554546a91602e5124eb05019a92040e57b0aaa43cf33b032ee9c40 y/yosys/yosys_0.52-2_amd64.deb
get_package ngspice 4d76721dd91416055b1088cfc58626d4db47b91afda7c73258c0968ba6e4d24e n/ngspice/ngspice_44.2+ds-1_amd64.deb
ln -sfn lib/x86_64-linux-gnu "$root/tools/usr/x86_64-linux-gnu"
if ! test -d "$root/dbdeps"; then
    tmp=$(mktemp -d "$root/python-XXXXXX")
    trap 'rm -rf -- "$tmp"' EXIT
    python3 -m pip install --target "$tmp" --python-version 3.13 --no-deps --only-binary=:all: --require-hashes --no-compile -r containers/v3-worker.txt
    mv "$tmp" "$root/dbdeps"
fi
export BENCH_EDA="$root/tools/usr"
python3 tools/box.py
