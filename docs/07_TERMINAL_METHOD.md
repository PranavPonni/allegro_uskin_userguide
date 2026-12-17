# 7 · The terminal method

Every button of the GUI runs a command that you could type yourself. This chapter is the whole
procedure by hand: the method of the lab manual, with the paths of this folder. Use it to understand
what the GUI does and to work when the GUI is not available.

In the GUI, **More** under each step of the [Start-up](gui:mission) page (menu **Setup**) shows the same
commands, filled in with your present settings. The other pages have them behind the line
**In a terminal**.

## Rules for terminals

- **One program per terminal.** Leave the terminal open while the program runs.
  <kbd>Ctrl</kbd>+<kbd>C</kbd> stops it.
- **Three kinds of terminal.** A program needs the right ROS version in its terminal:

  | Kind | First line in the terminal | For |
  |------|----------------------------|-----|
  | ROS 1 | `source ~/allegro_uskin_userguide/scripts/env_ros1.sh` | `roscore`, hand, sensors, `rostopic …`, the example scripts |
  | ROS 2 | `source ~/allegro_uskin_userguide/scripts/env_ros2.sh` | glove publisher, teleop script, `ros2 topic …` |
  | both | see step 8 | the bridge only |

- On this PC every new terminal already has ROS 2 Foxy loaded (a line in `~/.bashrc`).
  `env_ros1.sh` removes it again for that terminal, so that the two versions do not mix.
- The [Tools](gui:tools) page (menu **System**) can open such terminals for you (card *Terminals*).
- **Never run the same program twice**, for example one hand controller from the GUI and one from
  a terminal. `./start_gui.sh --status` lists what is running, including programs that were
  started in other terminals.

## The procedure

### Step 0 — check the adapters

```bash
lsusb | grep -e 0c72: -e 0ab4:     # 1 x PEAK (hand), 4 x esd (sensors)
ls /dev/pcanusb*                   # the hand adapter
ip -br link show type can          # can0 ... can3
```

### Step 1 — bring the CAN bus up

Needed after every boot and after re-plugging a sensor adapter.

```bash
cd ~/allegro_uskin_userguide
./scripts/can_up.sh
```

The lab manual's version, one interface at a time ("CAN Up statement"):

```bash
sudo ip link set dev can0 type can bitrate 1000000 restart-ms 100
sudo ip link set dev can0 up
# repeat for can1, can2, can3
```

The short version is `sudo sh can_up.sh` in `terminal/launcher`; it does the same for every CAN
interface it finds.

### Step 2 — configure the sensors, when needed

Not every day: after a sensor or adapter was replaced or re-plugged, or when a fingertip gives no
data. [Chapter 3](03_SENSORS.md) has the full dialogue.

```bash
cd ~/allegro_uskin_userguide/ros_ws/src/xela_package/xela_suite_linux
./xela_conf -d socketcan -c can0 -f /etc/xela/thumb.ini      # answer y at "Save:"
sed -i 's/^model = .*/model = uSCu/' /etc/xela/thumb.ini
ls -l /etc/xela/thumb.ini                                    # new time = the sensor answered
```

### Step 3 — terminal 1: the ROS master

```bash
source ~/allegro_uskin_userguide/scripts/env_ros1.sh
roscore
```

### Step 4 — terminal 2: the hand

```bash
source ~/allegro_uskin_userguide/scripts/env_ros1.sh
cd ~/allegro_uskin_userguide/terminal/launcher
python3 allegro_launch.py --config ./allegro_config/config.yaml
```

RViz opens with a model of the hand. The motors are off. **This terminal now reads your keys**,
so click into it before you press one:

| Key | Does | Key | Does |
|-----|------|-----|------|
| <kbd>H</kbd> | home pose | <kbd>E</kbd> | envelop grasp |
| <kbd>R</kbd> | ready pose | <kbd>Z</kbd> | gravity compensation |
| <kbd>G</kbd> | grasp with 3 fingers | <kbd>O</kbd> | **motors off** |
| <kbd>F</kbd> | grasp with 4 fingers | <kbd>S</kbd> | save the present pose |
| <kbd>P</kbd> | pinch index–thumb | <kbd>Space</kbd> | hold the saved pose |
| <kbd>M</kbd> | pinch middle–thumb | <kbd>/</kbd> | print the key list |

### Step 5 — terminal 3: the fingertip sensors

```bash
source ~/allegro_uskin_userguide/scripts/env_ros1.sh
cd ~/allegro_uskin_userguide/terminal/launcher
python3 tactile_launch.py --config ./tactile_config/config.yaml
```

This starts the four publishers, 3 seconds apart. If the address in `config.yaml` is not an
address of this PC, the launcher prints a note and uses `localhost`
([Known issues](08_KNOWN_ISSUES.md#the-address-of-the-tactile-server)).

### Step 6 — terminal 4: check

```bash
source ~/allegro_uskin_userguide/scripts/env_ros1.sh
rostopic list
rostopic hz /allegroHand_0/joint_states     # about 333 Hz
rostopic hz /thumb_tip/xServTopic           # about 100 Hz; also index_tip, middle_tip, ring_tip
cd ~/allegro_uskin_userguide/terminal/script
python3 example_motion.py                   # prints the joint angles
python3 example_tactile.py                  # prints the thumb readings
```

Hand and sensors are now running. For teleoperation go on.

### Step 7 — terminal 5: the glove publisher

```bash
source ~/allegro_uskin_userguide/scripts/env_ros2.sh
ros2 run manus_ros2 manus_data_publisher
```

Wait for `MANUS devices: 1 dongle(s), 1 glove(s).`

### Step 8 — terminal 6: the bridge

The only terminal that loads both ROS versions:

```bash
source /opt/ros/noetic/setup.bash
source /opt/ros/foxy/setup.bash
export ROS_MASTER_URI=http://localhost:11311
ros2 run ros1_bridge dynamic_bridge
```

### Step 9 — terminal 7: the teleop script

Hold your gloved hand open and flat. **The hand moves when you press Enter.**

```bash
source ~/allegro_uskin_userguide/scripts/env_ros2.sh
cd ~/allegro_uskin_userguide/terminal/script
python3 manusallegro.py
```

### Step 10 — terminal 8: the collector

```bash
source /opt/ros/foxy/setup.bash
source ~/allegro_uskin_userguide/ros_ws/devel/setup.bash
cd ~/allegro_uskin_userguide/terminal/script
python3 manus_datacollection.py
```

Keys, in any window: <kbd>s</kbd> start, <kbd>y</kbd> keep, <kbd>n</kbd> discard, <kbd>q</kbd>
quit. Details in [chapter 6](06_DATA_COLLECTION.md).

## Shutting down

Stop in the reverse order:

1. Collector: <kbd>q</kbd>.
2. Teleop script: <kbd>Ctrl</kbd>+<kbd>C</kbd>. It sends the home pose; **the hand opens**.
3. Hand terminal: press <kbd>O</kbd> (motors off).
4. Bridge, glove publisher, tactile launcher: <kbd>Ctrl</kbd>+<kbd>C</kbd> in each.
5. Hand terminal: <kbd>Ctrl</kbd>+<kbd>C</kbd>.
6. `roscore`: <kbd>Ctrl</kbd>+<kbd>C</kbd>.

The CAN bus can stay up. Switch off the 12 V supply of the hand when you leave.

## Checking and repairing

**Who is on the ROS network?**

```bash
rosnode list
rostopic info /allegroHand_0/joint_cmd      # "Publishers:" must list at most one program
ros2 topic list                             # in a ROS 2 terminal
```

**"Address already in use".** An old program still holds a port (5000, 5050, 5100, 5150 for the
sensors). Find its *process id* and end that:

```bash
sudo lsof -i :5000
```

```text
COMMAND   PID   USER   FD   TYPE DEVICE SIZE/OFF NODE NAME
python3   12345 user   3u   IPv4 123456      0t0  TCP *:5000 (LISTEN)
```

```bash
sudo kill 12345          # the number in the PID column
sudo kill -9 12345       # only if it is still there a few seconds later
```

> **Warning** The lab manual prints `sudo kill -9 5000` in this place. That is a mistake: `5000`
> is the port, not the process. `kill` needs the number from the PID column.

**What did the GUI leave running?**

```bash
cd ~/allegro_uskin_userguide
./start_gui.sh --status
./stop_all.sh            # motors off, then stops the GUI and everything it started
```

`stop_all.sh` never touches programs that were started in other terminals; it only lists them.

## The older method of the lab manual

The first page of the lab manual ("Manual for hand & sensor") uses an older workspace,
`~/catkin_ws/src/allegro_hand_linux_v4/ros_source`. It still exists on this PC. This
folder replaces it. For reference, this is how its commands map:

| Lab manual | Today | Remark |
|------------|-------|--------|
| `roslaunch allegro_hand_controllers allegro_hand.launch HAND:=right` | Step 4 | The hand in the lab is a **left** hand; the launcher uses `HAND:=left` with `CONTROLLER:=grasp`. |
| `./xela_server -f /etc/xela/thumb.ini -p 5000` (and 5050, 5100, 5150) | Step 5 | Still works, from `ros_ws/src/xela_package/xela_suite_linux`. It gives no ROS topic; the launcher starts `xela_server` **and** the ROS node. |
| `./xela_viz -f /etc/xela/thumb.ini -p 5000` | [Sensors](gui:sensors) page, or the same command | XELA's own viewer. Needs a running `xela_server` on that port. |
| `./xela_conf` | Step 2 | Give `-c` and `-f`, see [chapter 3](03_SENSORS.md). |
| `sudo ip link set up can0 type can bitrate 1000000` | Step 1 | Same effect. |
| `sudo kill -9 5000` | "Address already in use" above | Must be the PID. |
| "MANUS PUBLISHING CODE", "Setting up manus glove fresh" | Step 7, [chapter 5](05_MANUS_TELEOP.md) | |

The remaining pages of the lab manual (training commands `python3 main.py -mode sweep …`, the
`nvidia-smi` print-out, the note about the network addresses) belong to separate
learning code. They are not needed to operate the hand.

Next: [Known issues](08_KNOWN_ISSUES.md)
