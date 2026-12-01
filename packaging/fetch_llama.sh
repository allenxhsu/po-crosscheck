#!/usr/bin/env bash
# Download the newest llama.cpp prebuilt that matches a pattern and unpack it.
# usage: fetch_llama.sh "<asset glob>" <dest dir>      (needs GH_TOKEN for the gh CLI)
set -euo pipefail
PATTERN="$1"; DEST="$2"
TMP="$(mktemp -d)"
TAG=""
for t in $(gh release list --repo ggml-org/llama.cpp --limit 40 --json tagName --jq '.[].tagName'); do
  if gh release download "$t" --repo ggml-org/llama.cpp --pattern "$PATTERN" --dir "$TMP" >/dev/null 2>&1; then
    TAG="$t"; break
  fi
done
if [ -z "$TAG" ]; then echo "No llama.cpp asset matching $PATTERN"; exit 1; fi
ARCHIVE="$(ls "$TMP" | head -1)"
echo "llama.cpp $TAG: $ARCHIVE"
mkdir -p "$DEST/llama"
case "$ARCHIVE" in
  *.zip)
    if command -v unzip >/dev/null 2>&1; then unzip -q "$TMP/$ARCHIVE" -d "$DEST/llama"
    else python -c "import shutil,sys; shutil.unpack_archive(sys.argv[1], sys.argv[2])" "$TMP/$ARCHIVE" "$DEST/llama"; fi ;;
  *.tar.gz|*.tgz) tar xzf "$TMP/$ARCHIVE" -C "$DEST/llama" ;;
  *) echo "Unknown archive type: $ARCHIVE"; exit 1 ;;
esac
echo "$TAG" > "$DEST/LLAMA_CPP_VERSION.txt"
find "$DEST/llama" -name 'llama-server*' -print
