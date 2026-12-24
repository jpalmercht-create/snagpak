#!/bin/sh
# SnapTray Flatpak launcher
export PYTHONPATH="/app/lib/snaptray${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m snaptray "$@"
