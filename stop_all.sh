#!/usr/bin/env bash
# =============================================================================
#  Stop the GUI and every program the GUI started.
# =============================================================================
#   ./stop_all.sh
#
#  1. tells the running GUI to shut down: motors OFF first, then the
#     teleoperation, the bridge, the glove publisher, the tactile publishers,
#     the hand controller and roscore, in that order;
#  2. ends programs that an earlier GUI session may have left behind
#     (for example after the GUI was killed);
#  3. lists - but never touches - hand / sensor / ROS programs that were
#     started by hand in other terminals.
#
#  Programs you started yourself in a terminal are stopped with Ctrl-C in
#  that terminal.
# =============================================================================
HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
PY=/usr/bin/python3
[ -x "$PY" ] || PY="$(command -v python3)"
exec "$PY" "$HERE/app/server.py" --stop "$@"
