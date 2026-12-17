#!/usr/bin/env bash
# =============================================================================
#  Take the sensor CAN interfaces down (the opposite of can_up.sh).
# =============================================================================
#   ./scripts/can_down.sh            every CAN interface
#   ./scripts/can_down.sh can1       only can1
#   ./scripts/can_down.sh --dry-run  only print what would be done
#
#  Stop the tactile publishers first.  You rarely need this: use it before you
#  unplug a sensor adapter, or to reset an interface that is stuck in BUS-OFF
#  (down, then ./scripts/can_up.sh).
# =============================================================================
DRY=0
NAMES=()
for a in "$@"; do
    case "$a" in
        --dry-run|-n) DRY=1 ;;
        -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
        -*) echo "unknown option $a" >&2; exit 2 ;;
        *) NAMES+=("$a") ;;
    esac
done
if [ ${#NAMES[@]} -eq 0 ]; then
    mapfile -t NAMES < <(ip -o link show type can 2>/dev/null | awk -F': ' '{print $2}')
fi
if [ ${#NAMES[@]} -eq 0 ]; then
    echo "No CAN interface exists."
    exit 1
fi
if pgrep -u "$(id -u)" -f 'xela_server' >/dev/null 2>&1; then
    echo "A xela_server is still running (a tactile publisher).  Stop it first:"
    pgrep -u "$(id -u)" -af 'xela_server' | cut -c1-150
    exit 1
fi
SUDO="sudo"
[ "$(id -u)" -eq 0 ] && SUDO=""
RC=0
for IF in "${NAMES[@]}"; do
    if ! ip link show dev "$IF" >/dev/null 2>&1; then
        echo "$IF: does not exist"
        RC=1
        continue
    fi
    echo "  $ $SUDO ip link set dev $IF down"
    if [ "$DRY" -eq 0 ]; then
        $SUDO ip link set dev "$IF" down || RC=1
    fi
done
echo
ip -br link show type can
exit $RC
