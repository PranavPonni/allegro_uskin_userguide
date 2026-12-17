#!/usr/bin/env bash
# =============================================================================
#  Build everything in this folder.  Needed once on a new PC, and again after
#  you change C++ code, a launch file's package, or a message definition.
# =============================================================================
#   ./scripts/build_all.sh          build what is not up to date
#   ./scripts/build_all.sh --clean  throw the old build away first (slow)
#
#   1. ros_ws         ROS 1 Noetic, "catkin build"   (hand controller, bhand,
#                     xela_server_ros, the python helpers used by the scripts)
#   2. manus_ros2_ws  ROS 2 Foxy,  "colcon build"    (Manus glove publisher)
#   3. makes the XELA programs and the scripts executable
#
#  Each part is built in its own clean environment, so it does not matter what
#  this terminal has sourced.  Stop the GUI and all ROS programs first.
# =============================================================================
set -u
ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
CLEAN=0
for a in "$@"; do
    case "$a" in
        --clean) CLEAN=1 ;;
        -h|--help) sed -n '2,17p' "$0"; exit 0 ;;
        *) echo "unknown option $a" >&2; exit 2 ;;
    esac
done
clean_run() {   # run a command line in an environment without any ROS
    env -i HOME="$HOME" USER="${USER:-$(id -un)}" LANG="${LANG:-C.UTF-8}" TERM="${TERM:-xterm}" \
        PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
        bash -c "$1"
}
FAIL=0

echo "=== 1/3  ROS 1 workspace (ros_ws) ============================================"
if [ ! -f /opt/ros/noetic/setup.bash ]; then
    echo "ROS Noetic is not installed - see docs/09_REFERENCE.md (installing on a new PC)."
    FAIL=1
elif ! command -v catkin >/dev/null 2>&1; then
    echo "The 'catkin' command is missing:  sudo apt install python3-catkin-tools"
    FAIL=1
else
    [ "$CLEAN" -eq 1 ] && rm -rf "$ROOT/ros_ws/build" "$ROOT/ros_ws/devel" "$ROOT/ros_ws/logs"
    if clean_run "source /opt/ros/noetic/setup.bash && cd '$ROOT/ros_ws' && catkin config --extend /opt/ros/noetic >/dev/null && catkin build --no-status"; then
        echo "ros_ws: OK"
    else
        echo "ros_ws: FAILED - read the messages above"
        FAIL=1
    fi
fi

echo
echo "=== 2/3  Manus ROS 2 workspace (manus_ros2_ws) ==============================="
if [ ! -f /opt/ros/foxy/setup.bash ]; then
    echo "ROS 2 Foxy is not installed - see docs/05_MANUS_TELEOP.md (installing the glove software)."
    FAIL=1
elif ! command -v colcon >/dev/null 2>&1; then
    echo "The 'colcon' command is missing:  sudo apt install python3-colcon-common-extensions"
    FAIL=1
else
    [ "$CLEAN" -eq 1 ] && rm -rf "$ROOT/manus_ros2_ws/build" "$ROOT/manus_ros2_ws/install" "$ROOT/manus_ros2_ws/log"
    if clean_run "source /opt/ros/foxy/setup.bash && cd '$ROOT/manus_ros2_ws' && colcon build"; then
        echo "manus_ros2_ws: OK"
    else
        echo "manus_ros2_ws: FAILED - read the messages above"
        FAIL=1
    fi
fi

echo
echo "=== 3/3  executable bits ====================================================="
chmod +x "$ROOT"/ros_ws/src/xela_package/xela_suite_linux/xela_* 2>/dev/null
chmod +x "$ROOT"/ros_ws/src/xela_package/xela_server_ros/scripts/* 2>/dev/null
chmod +x "$ROOT"/start_gui.sh "$ROOT"/stop_all.sh "$ROOT"/scripts/*.sh 2>/dev/null
ls -l "$ROOT"/ros_ws/src/xela_package/xela_suite_linux/ | awk 'NR>1 {print "  " $1, $NF}'

echo
if [ "$FAIL" -eq 0 ]; then
    echo "Everything is built.  Check with:  ./scripts/check_system.sh"
else
    echo "NOT everything could be built."
fi
exit $FAIL
