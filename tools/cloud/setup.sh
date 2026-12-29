#!/usr/bin/env bash
# Run from any directory in a Linux checkout. Use the repository's Node pin.
set -euo pipefail
cd "$(dirname "$0")/../.."
version=$(cat scripts/node-version)
case "$(uname -m)" in
  x86_64) arch=x64 ;;
  aarch64) arch=arm64 ;;
  *) echo "Unsupported CPU" >&2; exit 1 ;;
esac
name="node-v$version-linux-$arch"
if [[ ! -x ".runtime/$name/bin/node" ]]; then
  mkdir -p .runtime
  temp=$(mktemp -d)
  trap 'rm -rf -- "$temp"' EXIT
  url="https://nodejs.org/dist/v$version/$name.tar.gz"
  hash=$(awk -v url="$url" '$2 == url { print $1 }' scripts/runtimes.lock)
  [[ $hash =~ ^[0-9a-f]{64}$ ]]
  curl -fsSL --retry 3 "$url" -o "$temp/node.tar.gz"
  echo "$hash  $temp/node.tar.gz" | sha256sum --check
  tar -xzf "$temp/node.tar.gz" -C .runtime
fi
export PATH="$PWD/.runtime/$name/bin:$PATH"
node scripts/setup.mjs
bash tools/cloud/check.sh
