#!/usr/bin/env bash
# =============================================================================
#  Check that the vendor libraries are in this folder, and put back a missing one.
#  Needed when a copy of this folder came without them, before ./scripts/build_all.sh.
# =============================================================================
#   ./scripts/fetch_vendor_libs.sh            look in the usual places
#   ./scripts/fetch_vendor_libs.sh DIR ...    look in these folders first
#   ./scripts/fetch_vendor_libs.sh --check    only say what is there
#
#  Three files are not ours to publish, so a copy that was passed on without
#  them lacks:
#    manus_ros2_ws/src/ManusSDK/lib/libManusSDK_Integrated.so   MANUS SDK
#    manus_ros2_ws/src/ManusSDK/lib/libManusSDK_Remote.so       MANUS SDK
#    ros_ws/src/allegro_hand_packages/bhand/lib/libBHand.so     grasp library
#  The script copies them from another copy of this folder, from
#  an unpacked MANUS SDK in ~/Downloads/ManusSDK, or from /usr/local/lib, and
#  compares each file with the checksum of the lab PC.  Exit code 0 = all there.
# =============================================================================
set -u
ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
CHECK=0
EXTRA=()
for a in "$@"; do
    case "$a" in
        --check) CHECK=1 ;;
        -h|--help) sed -n '2,19p' "$0"; exit 0 ;;
        -*) echo "unknown option $a" >&2; exit 2 ;;
        *) EXTRA+=("$a") ;;
    esac
done

# path inside this folder | sha256 on the lab PC | where it comes from
LIBS=(
"manus_ros2_ws/src/ManusSDK/lib/libManusSDK_Integrated.so|0e67141b97b64c089c3bbdab47980ca9822c4de19adea810a2f68722adcb3fe3|the folder ManusSDK/lib of the MANUS SDK for Linux"
"manus_ros2_ws/src/ManusSDK/lib/libManusSDK_Remote.so|91b42c423e36031c7bade01964c341c9f9423b28aeadd300056792d982c0ccaf|the folder ManusSDK/lib of the MANUS SDK for Linux"
"ros_ws/src/allegro_hand_packages/bhand/lib/libBHand.so|aa5a468f2c6e38f11dcd2088387adab085de1fdb763eefe08b5c59fdf8995405|the grasp library of the hand's manufacturer (on the lab PC: /usr/local/lib/libBHand.so)"
)
PLACES=("${EXTRA[@]+"${EXTRA[@]}"}"
        "$HOME/hu_env/gui" "$HOME/allegro_uskin_userguide"
        "$HOME/Downloads/ManusSDK/lib" "$HOME/Downloads/ManusSDK" /usr/local/lib)

sum_of() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }
find_src() {    # $1 = path inside this folder; prints the first place that has the file
    local rel="$1" name p
    name="$(basename "$rel")"
    for p in "${PLACES[@]}"; do
        [ -n "$p" ] || continue
        if [ -f "$p/$rel" ] && [ "$(readlink -f "$p/$rel")" != "$(readlink -f "$ROOT/$rel")" ]; then echo "$p/$rel"; return 0; fi
        if [ -f "$p/$name" ] && [ "$(readlink -f "$p/$name")" != "$(readlink -f "$ROOT/$rel")" ]; then echo "$p/$name"; return 0; fi
    done
    return 1
}

MISSING=0
for row in "${LIBS[@]}"; do
    IFS='|' read -r rel want from <<<"$row"
    dst="$ROOT/$rel"
    if [ ! -f "$dst" ]; then
        if src="$(find_src "$rel")"; then
            if [ "$CHECK" -eq 1 ]; then
                echo "MISSING  $rel   (found: $src - run this script without --check)"
                MISSING=1
                continue
            fi
            mkdir -p "$(dirname "$dst")" && cp -p "$src" "$dst" || { echo "FAILED   could not copy $src"; MISSING=1; continue; }
            echo "copied   $rel   from $src"
        else
            echo "MISSING  $rel"
            echo "         It is $from."
            MISSING=1
            continue
        fi
    fi
    if [ "$(sum_of "$dst")" = "$want" ]; then
        echo "OK       $rel"
    else
        echo "OK       $rel   (not the same file as on the lab PC - another version?)"
    fi
done

# the publisher links against libManusSDK.so, which is a link to the integrated library
LINK="$ROOT/manus_ros2_ws/src/ManusSDK/lib/libManusSDK.so"
if [ -f "$ROOT/manus_ros2_ws/src/ManusSDK/lib/libManusSDK_Integrated.so" ] && [ ! -e "$LINK" ]; then
    if [ "$CHECK" -eq 1 ]; then
        echo "MISSING  the link libManusSDK.so -> libManusSDK_Integrated.so"
        MISSING=1
    else
        ln -s libManusSDK_Integrated.so "$LINK" && echo "linked   manus_ros2_ws/src/ManusSDK/lib/libManusSDK.so -> libManusSDK_Integrated.so"
    fi
fi

if [ "$MISSING" -eq 1 ]; then
    echo
    echo "Give the folder that holds a missing file as an argument, for example"
    echo "    ./scripts/fetch_vendor_libs.sh /media/usb/ManusSDK/lib"
    exit 1
fi
echo
[ "$CHECK" -eq 1 ] && echo "All vendor libraries are in place." || echo "All vendor libraries are in place.  Next: ./scripts/build_all.sh"
