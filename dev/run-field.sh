#!/usr/bin/env bash
# Field scenarios: MDW on a real server with real clients (dev/field/).
# A headless server runs a fresh map with this mod and MTS; graphical clients
# on private X displays join it as players, claim teams through MTS's landing
# pen, click the mod's own windows and log off. Each scenario checks what the
# server holds afterwards: where the base is, what it lost, what the windows
# say.
#
#   usage: dev/run-field.sh [--list] [--all] [name ...]   (default: the suite)
#   FIELD_JOBS=<n>        scenarios run at once (default 4; each takes a server
#                         and one or two software-rendered clients)
#   FIELD_MTS=worktree    stage MTS with its uncommitted changes instead of the
#                         committed master
#
# Exit status is non-zero on any failed check, a scenario that died, a script
# or engine error in a server or client log, or a missing result. Every
# scenario stops the server, clients and displays it started, also on failure
# and on Ctrl+C. Logs, results and screenshots: .run/field/results/.
set -uo pipefail
DEV="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
for tool in Xvfb xdotool xclip import ffmpeg; do
  command -v "$tool" > /dev/null || { echo "missing tool: $tool" >&2; exit 2; }
done
exec python3 "$DEV/field/run.py" "$@"
