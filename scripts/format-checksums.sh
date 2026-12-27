#!/usr/bin/env bash
# Writes format/CHECKSUMS.sha256: the SHA-256 of every file that makes up the
# sequence file format, and of the allowance rule both apps use. ALB-SAM keeps an
# exact copy of these files, and a test in each repository compares the files with
# this list.
set -euo pipefail
cd "$(dirname "$0")/.."
if command -v sha256sum >/dev/null; then hash=(sha256sum); else hash=(shasum -a 256); fi
{
  echo backend/app/sequence_file.py
  echo backend/app/allowances.py
  echo format/sequence-v1.schema.json
  find format/examples -type f -name '*.json' | LC_ALL=C sort
} | xargs "${hash[@]}" > format/CHECKSUMS.sha256
