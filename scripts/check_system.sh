#!/usr/bin/env bash
# Print the system check: software, adapters, CAN interfaces, sensor files.
# The same checks as the first steps of the GUI's Start-up page.
# Exit code 0 = ready, 1 = something is missing.  Changes nothing.
HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
PY=/usr/bin/python3
[ -x "$PY" ] || PY="$(command -v python3)"
exec "$PY" "$HERE/../app/server.py" --check "$@"
