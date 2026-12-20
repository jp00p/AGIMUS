#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec python3 scripts/badge_updater.py "$@"
