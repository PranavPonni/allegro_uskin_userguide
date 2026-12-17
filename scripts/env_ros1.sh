# =============================================================================
#  A clean ROS 1 (Noetic) terminal for this folder.     SOURCE it, do not run it:
#
#      source ~/allegro_uskin_userguide/scripts/env_ros1.sh          real system
#      source ~/allegro_uskin_userguide/scripts/env_ros1.sh --sim    practice system
#                                                                    of  ./start_gui.sh --sim
#
#  Use it in every terminal that runs a ROS 1 program: roscore, the hand
#  controller, the tactile publishers, rostopic, the example_*.py scripts.
#
#  Why: ~/.bashrc on this PC sources ROS 2 Foxy in every new terminal.  This
#  file first takes ROS 2 out of the terminal again, then sources Noetic and
#  the workspace of this folder (ros_ws), so that the terminal has no
#  ROS 1 / ROS 2 mix.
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
    _uskin_strip "$_v" /opt/ros/foxy manus_ros2_ws/install
done
unset AMENT_PREFIX_PATH AMENT_CURRENT_PREFIX COLCON_PREFIX_PATH ROS_DISTRO ROS_VERSION ROS_PYTHON_VERSION
unset ROS_DOMAIN_ID RMW_IMPLEMENTATION _v
unset -f _uskin_strip

if [ ! -f /opt/ros/noetic/setup.bash ]; then
    echo "ROS Noetic is not installed (/opt/ros/noetic/setup.bash is missing)."
    return 1
fi
source /opt/ros/noetic/setup.bash
if [ -f "$_uskin_root/ros_ws/devel/setup.bash" ]; then
    source "$_uskin_root/ros_ws/devel/setup.bash"
else
    echo "The ROS 1 workspace is not built yet - run:  $_uskin_root/scripts/build_all.sh"
fi
if [ "$1" = "--sim" ]; then
    export ROS_MASTER_URI=http://localhost:11411
    echo "ROS 1 (Noetic) + ros_ws   ->  PRACTICE system (ROS master port 11411)"
else
    export ROS_MASTER_URI=http://localhost:11311
    echo "ROS 1 (Noetic) + ros_ws   ->  real system (ROS master port 11311)"
fi
export USKIN_ROOT="$_uskin_root"
unset _uskin_root
