#!/usr/bin/env bash
# Mac / Linux 用。参数原样交给 install.py，例：bash install.sh --target codex
set -eu
exec python3 "$(cd "$(dirname "$0")" && pwd)/install.py" "$@"
