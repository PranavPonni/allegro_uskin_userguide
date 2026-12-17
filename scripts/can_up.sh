#!/usr/bin/env bash
# =============================================================================
#  Bring the sensor CAN interfaces up at 1 Mbit/s.
# =============================================================================
#   ./scripts/can_up.sh             every CAN interface that is not correctly up
#   ./scripts/can_up.sh can1        only can1
#   ./scripts/can_up.sh --force     reset them even if they look fine
#                                   (stop the tactile publishers first!)
#   ./scripts/can_up.sh --dry-run   only print what would be done
#
#  These are the commands of the lab manual ("CAN Up statement") and of
#  terminal/launcher/can_up.sh:
#      sudo ip link set dev canN type can bitrate 1000000 restart-ms 100
#      sudo ip link set dev canN up
#  Linux leaves the interfaces DOWN after every boot and every re-plug, so this
#  is the first thing to do.  It asks for the administrator (sudo) password.
#
#  can0 = thumb, can1 = index, can2 = middle, can3 = ring   (see /etc/xela/*.ini)
#  The hand itself does NOT use these: it is on the PEAK adapter /dev/pcanusb32.
# =============================================================================
BITRATE="${BITRATE:-1000000}"
RESTART_MS="${RESTART_MS:-100}"
FORCE=0
DRY=0
NAMES=()
for a in "$@"; do
    case "$a" in
        --force) FORCE=1 ;;
        --dry-run|-n) DRY=1 ;;
        -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
        -*) echo "unknown option $a" >&2; exit 2 ;;
        *) NAMES+=("$a") ;;
    esac
done
if [ ${#NAMES[@]} -eq 0 ]; then
    mapfile -t NAMES < <(ip -o link show type can 2>/dev/null | awk -F': ' '{print $2}')
fi
if [ ${#NAMES[@]} -eq 0 ]; then
    echo "No CAN interface exists.  Are the four esd CAN-USB/2 adapters plugged in?"
    echo "Check with:   lsusb -d 0ab4:"
    exit 1
fi
SUDO="sudo"
[ "$(id -u)" -eq 0 ] && SUDO=""
run() {
    echo "  $ $*"
    [ "$DRY" -eq 1 ] && return 0
    "$@"
}
RC=0
for IF in "${NAMES[@]}"; do
    if ! DETAIL="$(ip -details link show dev "$IF" 2>/dev/null)"; then
        echo "$IF: does not exist"
        RC=1
        continue
    fi
    UP=0
    echo "$DETAIL" | head -n 1 | grep -q '[<,]UP[,>]' && UP=1
    CUR="$(echo "$DETAIL" | sed -n 's/.*bitrate \([0-9][0-9]*\).*/\1/p' | head -n 1)"
    STATE="$(echo "$DETAIL" | sed -n 's/.*can .*state \([A-Z-]*\).*/\1/p' | head -n 1)"
    if [ "$UP" -eq 1 ] && [ "$CUR" = "$BITRATE" ] && [ "$STATE" != "BUS-OFF" ] && [ "$STATE" != "STOPPED" ] && [ "$FORCE" -eq 0 ]; then
        echo "$IF: already UP at $CUR bit/s (${STATE:-ok}) - nothing to do"
        continue
    fi
    echo "$IF: configuring (now: $([ "$UP" -eq 1 ] && echo UP || echo DOWN), bitrate ${CUR:-not set}, state ${STATE:-?})"
    # the bit rate can only be changed while the interface is down
    [ "$UP" -eq 1 ] && run $SUDO ip link set dev "$IF" down
    run $SUDO ip link set dev "$IF" type can bitrate "$BITRATE" restart-ms "$RESTART_MS" || RC=1
    run $SUDO ip link set dev "$IF" up || RC=1
done
echo
ip -br link show type can
[ "$RC" -ne 0 ] && echo "Some commands failed - read the messages above."
exit $RC
