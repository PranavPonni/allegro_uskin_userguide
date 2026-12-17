"""Plain-language explanations for well-known lines in the output of the real programs.

The programs of the stack print their errors in their own words.  A person who
sees them for the first time does not know what to do with "Errno 99" or
"Network is down".  When a line of a program's output matches one of the
patterns below, the GUI adds one line to that program's log that says what the
message means and where to fix it.

Every pattern was taken from the program itself:
  * xela_server 1.7.7  - its own output on this PC,
  * xela_conf 1.7.7    - its own log,
  * the Allegro driver - ros_ws/src/allegro_hand_packages/allegro_hand_driver,
  * manus_data_publisher - manus_ros2_ws/src/manus_ros2/src/ManusDataPublisher.cpp,
  * roscpp / rospy / roslaunch / ros2 - their standard messages.
"""
import re

_NO_GLOVE = ("No glove is connected to the dongle. Switch the glove on, charge it if needed, and hold it "
             "near the dongle.")
_BUILD = ("The software of this folder is not built (or was moved). Run scripts/build_all.sh once, then "
          "start again.")

_TABLE = [
    # ------------------------------------------------------------- XELA
    (r"Errno 99\]|cannot assign requested address",
     "The address given to xela_server is not an address of this PC, so it cannot open its port. "
     "Settings page -> Fingertip sensors -> 'Address mode': choose auto or localhost."),
    (r"Errno 98\]|address already in use",
     "Another program still holds this TCP port - usually an old xela_server. Tools page -> Ports -> "
     "'Who is using it?' -> End process, then start again."),
    (r"CAN bus not activated|Network is down",
     "The CAN interface of this sensor is DOWN. Sensors page -> CAN bus -> 'Bring up'."),
    (r"Errno 19\]|No such device",
     "The CAN interface named in the sensor file does not exist. Is the sensor's USB adapter plugged in? "
     "Does the 'channel' line of the file name the right interface (Sensors page -> File)?"),
    (r"Unable to use CAN bus",
     "xela_conf could not open the CAN interface: it is down, it does not exist, or another program "
     "(a tactile publisher, an xela_server in a terminal) is using it."),
    # ------------------------------------------------------------- hand
    (r"Invalid \(empty\) CAN channel",
     "The hand's adapter was not found: there must be exactly one /dev/pcanusb* device. Plug in the USB "
     "cable of the hand (PEAK PCAN-USB)."),
    (r"CAN: Error in CAN_Open\(\)|CAN: Error in CAN_Init\(\)",
     "The hand's PCAN-USB adapter could not be opened. Is it plugged in? Is another hand controller "
     "(for example in another terminal) already using it?"),
    (r"CAN: CAN_Write\(\) failed|CAN: CAN_Read\(\) failed",
     "The hand does not answer on its CAN cable. Is the 12 V supply of the hand switched on? Is the cable "
     "between the adapter and the hand seated?"),
    (r"Can not determine proper finger CAN channels",
     "The controller does not recognise the hardware version of the hand (zero.yaml of "
     "allegro_hand_parameters). Ask the person responsible for the hand."),
    # ------------------------------------------------------------- ROS
    (r"Failed to contact master at|Unable to register with master node|Unable to contact my own server"
     r"|Unable to communicate with master",
     "No ROS master answers at the address this program uses. Start roscore first (Start-up page, "
     "step 5)."),
    (r"is neither a launch file in package|\[rospack\] Error: package '[^']+' not found|Resource not found:",
     _BUILD),
    (r"Package '[^']+' not found|No executable found", _BUILD),
    (r"No module named '?manus_ros2_msgs'?|No module named '?(xela_py|allegro_package|py_node_exec)'?",
     _BUILD),
    (r"No module named '?allegro_leader'?",
     "This script needs the leader-device package 'allegro_leader'. It is not part of this folder "
     "(installed with pip on the lab PC) and is not copied into this folder."),
    # ------------------------------------------------------------- Manus
    (r"could not connect, trying again",
     "The MANUS software cannot be reached. Integrated mode: is the dongle plugged in (lsusb -d 3325:) and "
     "is the udev rule installed (Guide -> Manus glove)? Remote mode: is the address under Settings right?"),
    (r"No glove is visible|\b0 glove\(s\)", _NO_GLOVE),
    (r"valid SDK( Integrated)? license",
     "The MANUS licence belongs to the lab's dongle. Use that dongle."),
    (r"No discovered MANUS Core host matches",
     "No PC with MANUS Core was found at the address set under Settings -> Manus glove."),
    (r"Failed to initialize the SDK",
     "The MANUS SDK library did not load. Run scripts/build_all.sh; if that does not help, the SDK files "
     "in manus_ros2_ws/src/ManusSDK are incomplete."),
]

HINTS = [(re.compile(p, re.I), text) for p, text in _TABLE]


def hint_for(line):
    """Explanation for one output line of a program, or None."""
    if not line or len(line) > 2000:
        return None
    for rx, text in HINTS:
        if rx.search(line):
            return text
    return None
