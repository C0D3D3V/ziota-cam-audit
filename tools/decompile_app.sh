#!/bin/sh
# Usage: decompile_app.sh app.apk output_dir
set -eu
apk=$(realpath "$1"); mkdir -p "$2"; out=$(realpath "$2")
libs=$(mktemp -d); trap 'rm -rf "$libs"' EXIT
unzip -qj "$apk" lib/arm64-v8a/libapp.so lib/arm64-v8a/libflutter.so -d "$libs"
chmod 755 "$libs"
docker run --rm --cpus 8 --memory 8g -e OWNER="$(id -u):$(id -g)" \
  -v "$libs:/in:ro" -v "$out:/out" debian:trixie bash -c '
set -e
export DEBIAN_FRONTEND=noninteractive CMAKE_BUILD_PARALLEL_LEVEL=8
apt-get update -qq
apt-get install -y -qq --no-install-recommends python3 python3-pyelftools python3-requests git \
  ca-certificates cmake ninja-build build-essential pkg-config libicu-dev libcapstone-dev libfmt-dev >/dev/null
git clone -q https://github.com/worawit/blutter /b
cd /b && git checkout -q 4a60ac6
python3 blutter.py /in /out
chown -R "$OWNER" /out'
