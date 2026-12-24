#!/bin/sh
# SnagPak Flatpak launcher
export PYTHONPATH="/app/lib/snagpak${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m snagpak "$@"
