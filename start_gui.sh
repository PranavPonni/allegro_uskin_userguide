#!/usr/bin/env bash
# =============================================================================
#  Allegro Hand + XELA uSkin + Manus glove  --  start the operator GUI
# =============================================================================
#   ./start_gui.sh              the real hand, sensors and glove
#   ./start_gui.sh --sim        PRACTICE MODE: simulated hand, sensors and glove.
#                               Nothing reaches the real hardware - start here.
#   ./start_gui.sh --check      print the system check and exit (no GUI)
#   ./start_gui.sh --port 8770  use another port for the GUI web page
#   ./start_gui.sh --no-browser do not open a window (the link is printed)
#
#  The GUI opens in its own window.  This terminal stays busy while it runs:
#  Ctrl-C here (or "Quit the GUI" on the Settings page) switches the motors off, stops
#  every program the GUI started and ends the GUI.  ./stop_all.sh does the same
#  from another terminal.
#
#  It does not matter which ROS version this terminal has sourced: the GUI
#  starts every program with its own clean environment.
# =============================================================================
HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
PY=/usr/bin/python3
[ -x "$PY" ] || PY="$(command -v python3)"
if [ -z "$PY" ]; then
    echo "python3 was not found on this PC." >&2
    exit 1
fi
exec "$PY" "$HERE/app/server.py" "$@"
