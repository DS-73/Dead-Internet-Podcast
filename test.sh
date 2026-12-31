#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ "${1:-}" = "--audio" ]; then
    shift
    exec .venv/bin/python -m tests.sample_audio "$@"
fi
if [ "$#" -gt 0 ]; then
    exec .venv/bin/python tests/live.py "$@"
fi
exec .venv/bin/python -m unittest discover -s tests -v
