#!/bin/sh
# Squibild Flatpak launcher
export PYTHONPATH="/app/lib/squibild${PYTHONPATH:+:$PYTHONPATH}"
if [ -d /app/lib/squibild/realesrgan ]; then
  export SQUIBILD_REALESRGAN_DIR=/app/lib/squibild/realesrgan
fi
exec python3 -m squibild "$@"
