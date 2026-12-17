# =============================================================================
#  A clean ROS 2 (Foxy) terminal for this folder.       SOURCE it, do not run it:
#
#      source ~/allegro_uskin_userguide/scripts/env_ros2.sh          real system
#      source ~/allegro_uskin_userguide/scripts/env_ros2.sh --sim    practice system
#                                                                    of  ./start_gui.sh --sim
#
#  Use it in the terminals of the Manus glove: the glove publisher
#  (ros2 run manus_ros2 manus_data_publisher), ros2 topic ..., and the
#  teleoperation script manusallegro.py.
#
#  It takes ROS 1 out of the terminal, then sources Foxy and the Manus
#  workspace of this folder (manus_ros2_ws).
#
#  The ONE program that needs both ROS versions is the bridge - do not use
#  this file for it, see docs/07_TERMINAL_METHOD.md.
# =============================================================================
if [ -n "${BASH_SOURCE[0]}" ] && [ "${BASH_SOURCE[0]}" = "$0" ]; then
    echo "Source this file instead of running it:   source ${BASH_SOURCE[0]}"
    exit 1
fi
_uskin_root="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"

_uskin_strip() {    # _uskin_strip VARIABLE pattern...   : drop matching parts of a ':' list
    local _name="$1" _out="" _part _pat _drop _old_ifs="$IFS"
    shift
    IFS=':'
    for _part in ${!_name}; do
        _drop=0
        for _pat in "$@"; do
            case "$_part" in *"$_pat"*) _drop=1 ;; esac
        done
        [ -z "$_part" ] && _drop=1
        [ "$_drop" -eq 0 ] && _out="${_out:+$_out:}$_part"
    done
    IFS="$_old_ifs"
    if [ -n "$_out" ]; then export "$_name=$_out"; else unset "$_name"; fi
}
for _v in PATH PYTHONPATH LD_LIBRARY_PATH CMAKE_PREFIX_PATH PKG_CONFIG_PATH; do
    _uskin_strip "$_v" /opt/ros/noetic ros_ws/devel
done
unset ROS_PACKAGE_PATH ROS_ROOT ROS_ETC_DIR ROSLISP_PACKAGE_DIRECTORIES ROS_MASTER_URI ROS_DISTRO ROS_VERSION
unset ROS_PYTHON_VERSION _v
unset -f _uskin_strip

if [ ! -f /opt/ros/foxy/setup.bash ]; then
    echo "ROS 2 Foxy is not installed (/opt/ros/foxy/setup.bash is missing)."
    return 1
fi
source /opt/ros/foxy/setup.bash
if [ -f "$_uskin_root/manus_ros2_ws/install/setup.bash" ]; then
    source "$_uskin_root/manus_ros2_ws/install/setup.bash"
else
    echo "The Manus ROS 2 workspace is not built yet - run:  $_uskin_root/scripts/build_all.sh"
fi
if [ "$1" = "--sim" ]; then
    export ROS_DOMAIN_ID=77
    export ROS_LOCALHOST_ONLY=1
    echo "ROS 2 (Foxy) + manus_ros2_ws   ->  PRACTICE system (ROS_DOMAIN_ID 77, this PC only)"
else
    unset ROS_DOMAIN_ID ROS_LOCALHOST_ONLY      # a terminal used for practice before becomes "real" again
    echo "ROS 2 (Foxy) + manus_ros2_ws   ->  real system"
fi
export USKIN_ROOT="$_uskin_root"
unset _uskin_root
