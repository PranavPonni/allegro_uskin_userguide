# 9 · Reference

Things to look up: commands, keys, every setting, ports, files, the scripts, and how to set the
system up on a new PC. The other chapters explain; this one lists.

## Starting and stopping

All commands are typed in `~/allegro_uskin_userguide`.

| Command | What it does |
|---------|--------------|
| `./start_gui.sh` | Start the GUI for the **real** hand, sensors and glove. |
| `./start_gui.sh --sim` | Start the GUI in **practice mode** (simulated hand, sensors, glove and camera). |
| `./start_gui.sh --port 8770` | Use another port for the GUI page (default 8765). |
| `./start_gui.sh --no-browser` | Do not open a window; the link is printed in the terminal. |
| `./start_gui.sh --check` | Print the system check and exit. The same as `./scripts/check_system.sh`. |
| `./start_gui.sh --status` | Say whether a GUI is running, list the programs it started, and list hand / sensor / ROS programs that were started outside the GUI. Changes nothing. |
| `./start_gui.sh --stop` | Stop the running GUI and every program it started. The same as `./stop_all.sh`. |
| `./stop_all.sh` | Motors off, then stop the teleoperation, bridge, glove publisher, tactile publishers, hand controller and roscore, then end the GUI. Also ends programs that an earlier GUI session left behind. Programs you started yourself in a terminal are only listed, never touched. |

Good to know:

- **Only one GUI runs at a time.** Starting it a second time just opens the window of the running
  one again. A practice GUI and a real GUI cannot run together: close the first one.
- **Closing the window stops nothing.** The programs keep running; start `./start_gui.sh` again to
  get the window back. To end everything use **Quit the GUI** on the [Settings](gui:settings) page,
  <kbd>Ctrl</kbd>+<kbd>C</kbd> in the terminal of the GUI, or `./stop_all.sh`. All three switch
  the motors off first.
- The GUI page can be opened **from this PC only** (address `127.0.0.1`). The link contains a key,
  so copy the whole link if you open it in another browser.
- It does not matter which ROS version the terminal has loaded. The GUI gives every program its
  own clean environment.

## The helper scripts

They are in `scripts/`.

| Script | What it does |
|--------|--------------|
| `can_up.sh` | Bring the sensor CAN interfaces up at 1 Mbit/s. Asks for the administrator password. `can_up.sh can1` does one interface, `--force` resets interfaces that look fine (stop the tactile publishers first), `--dry-run` only prints the commands. |
| `can_down.sh` | Take the interfaces down. Refuses while a `xela_server` is running. `--dry-run` only prints. |
| `check_system.sh` | The system check: software, adapters, CAN interfaces, sensor files, disk space. Exit code 0 means ready. Changes nothing. |
| `build_all.sh` | Build `ros_ws` (catkin) and `manus_ros2_ws` (colcon), each in its own clean environment, and make the XELA programs executable. `--clean` throws the old build away first. Stop the GUI and all ROS programs before you build. |
| `fetch_vendor_libs.sh` | Checks that the three vendor libraries are in this folder (two of the MANUS SDK, and `libBHand.so`) and puts a missing one back from another copy of this folder, an unpacked MANUS SDK or `/usr/local/lib`. `--check` only says what is there. |
| `env_ros1.sh` | **Source** it: `source scripts/env_ros1.sh`. Turns the terminal into a clean ROS 1 terminal for this folder. With `--sim` it points at the practice system. |
| `env_ros2.sh` | **Source** it. A clean ROS 2 terminal for the glove programs. With `--sim` it points at the practice system. |

## Keyboard shortcuts

| Where | Key | What happens |
|-------|-----|--------------|
| Everywhere | <kbd>Esc</kbd> | **E-STOP.** Motors off; the teleoperation and any commanding script are stopped. It also closes an open dialog or log drawer. It acts whenever the hand controller is running or something is commanding the hand. |
| [Hand](gui:hand), with the switch **Keys** on | <kbd>H</kbd> <kbd>R</kbd> <kbd>G</kbd> <kbd>F</kbd> <kbd>P</kbd> <kbd>M</kbd> <kbd>E</kbd> <kbd>Z</kbd> <kbd>O</kbd> <kbd>S</kbd> <kbd>Space</kbd> | Home, Ready, Grasp 3, Grasp 4, Pinch I-T, Pinch M-T, Envelop, Gravity comp, Motors OFF, Save pose, PD hold. The same keys as the keyboard node of the terminal method. |
| [Home](gui:home) | <kbd>A</kbd> | Arm the recorder (stores the tactile zero; fingertips free). |
| [Home](gui:home) | <kbd>S</kbd> | Record: start the episode (after **Arm**). |
| [Home](gui:home) | <kbd>Y</kbd> / <kbd>N</kbd> | Keep / discard the running episode. |
| [Data](gui:data) | <kbd>Space</kbd> | Play / pause. |
| [Data](gui:data) | <kbd>←</kbd> <kbd>→</kbd> | One timestep back / forward. With <kbd>Shift</kbd>: ten. |
| [Data](gui:data) | <kbd>Home</kbd> <kbd>End</kbd> | First / last timestep. |
| [Data](gui:data) | <kbd>[</kbd> <kbd>]</kbd> | Previous / next episode. |
| [Guide](gui:guide) | <kbd>/</kbd> | Jump to the search field. <kbd>Esc</kbd> in the field clears it. |

Apart from <kbd>Esc</kbd>, the keys do nothing while you type in a text field or while a dialog is
open. The Home keys work only while the GUI window is in front, unless `global_hotkeys` is
switched on (see below).

## The settings file

`config/system.yaml` describes the lab set-up. You edit it by hand; **the GUI never rewrites it.**

- What you change on the [Settings](gui:settings) or [Home](gui:home) page is stored in
  `config/gui_settings.yaml` and wins over `system.yaml`. The file holds only the values that
  differ from `system.yaml` (the Settings page lists them). Set a value back and it leaves the
  file; when nothing differs any more, the file is removed.
- Practice mode stores its changes in `data/_simulation/gui_settings.yaml` instead, so practising
  never changes the settings of the real system.
- **Reload system.yaml** (Settings page) loads the file after you edited it. **Drop my
  changes** deletes the GUI's own changes; the values of `system.yaml` apply again.
- The hand settings can be changed only while the hand controller is stopped, the sensor settings
  only while the tactile publishers are stopped.

The column "Change in" says where the GUI lets you change a value. "file" means: only by editing
`system.yaml`.

### `hand`

| Key | Value on this PC | Meaning | Change in |
|-----|------------------|---------|-----------|
| `side` | `left` | `left` or `right`. Becomes `HAND:=left`. The lab's hand is a left hand. | Settings |
| `controller` | `grasp` | `grasp`, `pd`, `velsat` or `torque`. Becomes `CONTROLLER:=grasp`. Only `grasp` knows all pose buttons; see [Hand](04_HAND.md#start-the-controller). | Settings |
| `num` | `0` | Number of the hand. The topics are `/allegroHand_<num>/…`. Keep 0: the teleoperation scripts send to `/allegroHand_0/joint_cmd`. | file |
| `rviz` | `false` | `true` also opens RViz with the controller (`VISUALIZE:=true`). | Settings |
| `joint_11_position_direction`, `joint_11_motor_direction`, `joint_9_position_offset`, `joint_10_position_offset`, `joint_11_position_offset`, `ring_flexion_zero_on_start` | `1`, `-1`, `0.059648843`, `0.0252975`, `1.72404684`, `false` | The ring-finger corrections of the launcher. They are passed to `roslaunch`, but **today they have no effect**: see [Known issues](08_KNOWN_ISSUES.md#the-ring-finger-corrections-are-not-applied). | file |

The launcher has one more option, `slidebar` (the ROS slider window). The GUI does not offer
it; the warning in [Hand](04_HAND.md#start-the-controller) explains why.

### `tactile`

| Key | Value on this PC | Meaning | Change in |
|-----|------------------|---------|-----------|
| `ip` | `192.168.11.26` | The address the launcher gives to `xela_server` and `xela_service`. | Settings |
| `ip_mode` | `auto` | `auto`: use `ip` if this PC really has that address, otherwise `localhost`. `config`: always use `ip`. `localhost`: always `127.0.0.1`. See [Known issues](08_KNOWN_ISSUES.md#the-address-of-the-tactile-server). | Settings |
| `expected_model` | `uSCu` | The model name the sensor files must carry. `xela_conf` writes `uSPa44`; the GUI corrects it to this value. | Settings |
| `expected_taxels` | `30` | Sensing points per fingertip. The recorder refuses data of another size. | Settings |
| `launch_stagger_sec` | `3` | Pause between the starts of the four tactile publishers (launcher: 3 s). | Settings |
| `can_bitrate` | `1000000` | Bit rate of the sensor CAN interfaces. | file |
| `can_restart_ms` | `100` | Automatic restart time of a CAN interface after a bus-off. | file |
| `sensors.<finger>.enable` | `true` | `false` leaves this fingertip out: no publisher, not recorded. | Settings |
| `sensors.<finger>.ns` | `thumb_tip` … | ROS namespace. The topic is `/<ns>/xServTopic`. The scripts expect exactly these names. | file |
| `sensors.<finger>.port` | 5000, 5050, 5100, 5150 | TCP port of this finger's `xela_server`. | Settings |
| `sensors.<finger>.channel` | `can0` … `can3` | CAN interface of this finger. | Settings |
| `sensors.<finger>.config` | `/etc/xela/thumb.ini` … | The sensor file that `xela_conf` rewrites and `xela_server` reads. | Settings |

### `manus`

| Key | Value on this PC | Meaning | Change in |
|-----|------------------|---------|-----------|
| `topic` | `/manus_glove_0` | The glove topic the GUI shows and records. | Settings |
| `side_filter` | `Left` | `Left`, `Right` or empty. Messages of the other side are ignored by the GUI. | Settings |
| `connection_mode` | `integrated` | `integrated`: the dongle is on this PC. `local` / `remote`: use a MANUS Core program on this PC / on another PC. | Settings |
| `host_ip` | empty | Address of the MANUS Core PC; only for `remote`. | Settings |
| `host_discovery_seconds` | `5` | How long the publisher searches for MANUS Core. | Settings |
| `auto_pair` | `true` | Pair a glove that is switched on near the dongle automatically. | Settings |
| `teleop_script` | `manusallegro.py` | The script offered first on the Glove page. One of `terminal/script/*manusallegro*.py`. On the Glove page you can pick another one for a single start. | Settings |
| `teleop_args` | empty | Arguments for that script, for example `index-middle` for `2manusallegro.py`. | Settings |

The first two keys tell the **GUI** what to show. The teleoperation scripts have their own
fixed values (`/manus_glove_0`, `Left`); see [Manus glove](05_MANUS_TELEOP.md#how-glove-angles-become-joint-commands).

### `recorder`

| Key | Value on this PC | Meaning | Change in |
|-----|------------------|---------|-----------|
| `data_root` | `data` | Folder of the datasets. A relative path is inside this folder. | Home (**Save to**) |
| `dataset` | `my_first_task` | Name of the dataset: `<data_root>/<dataset>/episode0`, `episode1`, … Up to three sub-folders, for example `tasks/newbolt`. | Home (**Save to**) |
| `mode` | `manus` | `manus` (glove), `jog` (sliders) or `direct` (direct teaching). | Home |
| `max_timestep` | `200` | The episode is kept by itself at this length. 1 to 100000. | Home |
| `ctrl_freq` | `10.0` | Timesteps per second. 1 to 100. | Home |
| `camera_enabled` | `true` | Record video (both cameras). | Home |
| `camera_device` | `0` | `/dev/video0`. | Home, Settings |
| `camera2_enabled` | `true` | Use the second camera too (`episode_video2.mp4`). | Home |
| `camera2_device` | `2` | `/dev/video2`, the second camera. | Home, Settings |
| `video_fps` | `20` | Frames per second of `episode_video.mp4`. | Settings |
| `video_width`, `video_height` | `640`, `480` | Size of the video. | file |
| `command_timeout` | `0.5` | Seconds. In the modes `manus` and `jog` an episode is aborted and deleted when the joint command is older than this. 0.05 to 5. | file |
| `require_all_sensors` | `true` | Refuse to start an episode while an enabled sensor gives no data. | Home |
| `global_hotkeys` | `false` | `true`: <kbd>S</kbd> / <kbd>Y</kbd> / <kbd>N</kbd> also work when the GUI window is not in front, as in the terminal collector. They then also react while you type in another window. | Settings |
| `extra_data_roots` | none | More folders for the [Data](gui:data) page. They are read-only there. | file |

### `jog` and `gui`

| Key | Value on this PC | Meaning | Change in |
|-----|------------------|---------|-----------|
| `jog.max_speed` | `0.8` | rad/s. The sliders never move a joint faster. 0.05 to 3. The speed slider of the Hand page changes it for the present session only. | Settings |
| `jog.publish_rate` | `100` | How often per second the joint targets are sent while the joint control is on. | file |
| `gui.port` | `8765` | Port of the GUI page. | file, or `--port` |
| `gui.browser` | `auto` | `auto` or `chrome`: an own Chrome/Chromium window if there is one, otherwise the default browser. `default`: a tab in the default browser. `none`: open nothing. | file |
| `gui.telemetry_hz` | `30` | Refresh rate of the live views. | file |

## Ports and addresses

| What | Real system | Practice mode |
|------|-------------|---------------|
| GUI page | `http://127.0.0.1:8765` | the same |
| ROS 1 master (`roscore`) | port 11311 | port 11411 |
| `xela_server` thumb / index / middle / ring | 5000 / 5050 / 5100 / 5150 | 15000 / 15050 / 15100 / 15150 |
| ROS 2 domain | the default (0) | `ROS_DOMAIN_ID=77`, this PC only |
| CAN interfaces of the sensors | `can0` … `can3` | pretend interfaces `sim0` … `sim3` (they exist only inside the GUI) |
| Hand adapter | `/dev/pcanusb32` | none |

Because of the different ports, practice mode and a real system that someone started in terminals
do not disturb each other. The **Ports** card on the [Tools](gui:tools) page shows which program
holds which port.

The topics are listed in [System overview](01_SYSTEM_OVERVIEW.md#the-topics).

## For other programs: the live observation

A program on this PC that wants to drive the hand — a trained policy, for example — does not need
ROS. It can ask the GUI for the newest data and hand joint targets to the joint control, the path
the sliders use. Limits, the speed limit, the watchdog and E-STOP then apply to it as they do to
you.

| Request | Answer |
|---------|--------|
| `GET /api/obs` | The timestep the recorder would write right now: `pos`, `vel`, `trq` (16 values each), `tactile` (per fingertip, already minus the tactile zero), `cmd` (the newest joint command), and `jog`, `owner`, `policy`, `estop_t`, `camera`, `recorder`, `sim`. `ok` is false while the hand sends no joint states. |
| `GET /api/camera.jpg` | The newest camera picture. `?cam=2`: the second camera. |
| `POST /api/action` with `{"action": "jog_enable", "params": {"speed": 0.8}}` | Joint control on; the hand holds its pose. |
| `POST /api/action` with `{"action": "jog_target", "params": {"q": [16 angles]}}` | The next joint targets (rad). Refused while joint control is off. |
| `POST /api/action` with `{"action": "jog_disable", "params": {}}` | Joint control off; the controller holds the last target. |

Every request needs the session key of the running GUI in the header `X-Uskin-Key`, and a `POST`
also needs `X-Requested-With: uskin-gui`. Port and key are in `logs/gui_instance.json`, which only
your user can read. The learning tools of `~/hu_env` (`hu run`, and with it the
[Learn](gui:learn) page) work this way.

Such a program should mark its commands, so that nothing else moves the hand under it. With
`"policy": 3` among the `params` of `jog_enable`, `jog_target` or `jog_speed`, the joint control
belongs to the program for the next 3 seconds (1 to 30 are possible): the sliders, the pose
buttons and the glove are refused meanwhile, and so is every joint command without the mark.
`"policy": "end"` on its last command gives the joint control back at once; `jog_disable` and
E-STOP do the same. `policy` in the answer of `/api/obs` says whether a program holds the joint
control this way.

## Files and folders

What the GUI writes, and where.

| Path | Content |
|------|---------|
| `config/gui_settings.yaml` | The settings you changed in the GUI. Delete it to return to `system.yaml`. |
| `config/poses.json` | Your saved poses of the Hand page. |
| `config/xela_backups/` | A copy of a sensor file, made each time before the sensor configuration rewrites it: `<finger>_<date>_<time>.ini`. **Restore** on the Sensors page puts one back. |
| `config/xela_reference/` | The four sensor files as they were when this folder was made. Never changed by the GUI. |
| `/etc/xela/<finger>.ini` | The real sensor files. Rewritten by the sensor configuration (that is its purpose), by **Restore**, and by the model correction. Nothing else in the GUI writes there. |
| `data/<dataset>/episode<N>/` | Your recordings: `timestep<k>.pkl`, `episode_video.mp4`, `meta.json`. See [Data collection](06_DATA_COLLECTION.md). If you chose another folder under **Save to** on Home, they are there instead. |
| `<dataset>/.trash/` | Episodes you removed with **Undo last** or on the Data page. Nothing is deleted for good; empty this folder yourself. |
| `data/calibration/resting_<date>_<time>.npz` | The resting data of the Sensors page. |
| `data/terminal/…`, `data/longrecord/` | Recordings of the terminal collectors and of `longrecord.py` when you run them from this folder. |
| `logs/<date>_<time>_<number>/` | One folder per GUI session: the output of every program (`hand.log`, `tactile_thumb.log`, `teleop.log`, …) and the zero checks (`zero_check_<time>.json`). |
| `logs/gui_instance.json` | Marks the running GUI. Removed when it ends. |
| `data/_simulation/` | Everything of practice mode: its recordings, its pretend sensor files, its settings and saved poses. You can delete the whole folder at any time. |

Old `logs/` folders are never removed by the GUI. Delete them when the disk fills up.

## Environment variables

You need these only for terminal work.

| Variable | Used by | Meaning |
|----------|---------|---------|
| `USKIN_DATA_DIR` | The three collectors in `terminal/script` | Where the episodes go. Without it: `data/terminal/manus`, `data/terminal/leader` or `data/terminal/direct_teaching`. |
| `USKIN_LONGRECORD_DIR` | `longrecord.py` | Where the videos go. Without it: `data/longrecord`. |
| `USKIN_ROS1_SETUP` | `terminal/launcher/tactile_launch.py` | The ROS 1 workspace file the launcher loads. Without it: `ros_ws/devel/setup.bash` of this folder. |
| `XELA_SUITE_DIR` | `rosrun xela_server_ros xela_server` | Folder of the XELA programs. Without it: `ros_ws/src/xela_package/xela_suite_linux`. |
| `BITRATE`, `RESTART_MS` | `scripts/can_up.sh` | Other values than 1000000 and 100. |
| `ALLEGRO_LEADER_PORT` | `leader_datacollection.py` | Serial port of the leader device (default `/dev/ttyUSB0`). |
| `ROS_MASTER_URI`, `ROS_DOMAIN_ID`, `ROS_LOCALHOST_ONLY` | ROS | Set by `env_ros1.sh` / `env_ros2.sh`; with `--sim` they point at the practice system. |

## The programs in `terminal/`

These are the launchers and scripts of the terminal method. "Tools" in the last column means the script can be started from
the **Lab scripts** card of the [Tools](gui:tools) page; all of them can be started in a terminal
(see [The terminal method](07_TERMINAL_METHOD.md)).

| File | What it does | Start from |
|------|--------------|------------|
| `launcher/can_up.sh` | Configures and brings up every CAN interface it finds. `scripts/can_up.sh` does the same and checks more. | terminal |
| `launcher/allegro_launch.py` | Starts the hand controller with the values of `launcher/allegro_config/config.yaml`. | terminal |
| `launcher/tactile_launch.py` | Starts the four tactile publishers, 3 s apart, with the values of `launcher/tactile_config/config.yaml`. | terminal |
| `script/manusallegro.py` and the four variants | Glove teleoperation. See [Manus glove](05_MANUS_TELEOP.md#the-five-scripts). | Glove page |
| `script/example_motion.py` | Prints the 16 joint angles at 10 Hz. | Tools |
| `script/example_tactile.py` | Prints the raw readings of the thumb fingertip. | Tools |
| `script/example_multimodal.py` | Reads hand and fingertips together. | Tools |
| `script/index_visualizer.py`, `script/thumb_visualizer.py` | A matplotlib window with the picture of one fingertip. | Tools |
| `script/main.py` with `script/vis.py` | A window with the index and thumb fingertips side by side. | terminal |
| `script/manus_datacollection.py` | Glove data collector. | Tools |
| `script/direct_teaching_datacollection.py` | Direct-teaching collector (thumb + middle). | Tools |
| `script/leader_datacollection.py`, `script/teleop.py` | Collector and teleoperation for the leader device. They need that device and the package `allegro_leader`, which is not part of this folder. | Tools |
| `script/longrecord.py` | Records a long camera video. No ROS needed. | Tools |
| `script/dataplot.py` | Plots one episode. Argument: the episode folder. | Tools |
| `script/data_inspect.py` | Prints the tactile statistics of one timestep file. Argument: the `.pkl` file. | Tools |
| `script/manual_pos.py` | Sends one fixed pose to the hand. **The hand moves at once.** Read the numbers in the file first. | terminal |
| `script/taxel_calib.py` | An old helper. It listens to topics that no longer exist (`/xela/0/values`) and does nothing today. | — |
| `script/util/beep.mp3` | The start / stop sound of the collectors. | — |

Compared with the GUI's recorder, the terminal collectors behave differently in a few points; see
[Data collection](06_DATA_COLLECTION.md#gui-recorder-and-terminal-collectors-compared).

The XELA folder `ros_ws/src/xela_package/xela_suite_linux` holds four ready-made programs:
`xela_server`, `xela_conf`, `xela_viz` and `xela_log`. The first three are used here; `xela_log`
is XELA's own data logger and is not needed.

## Setting the system up on a new PC

On the lab PC all of this is done. You need it for a fresh **Ubuntu 20.04** installation. Both ROS
versions used here are tied to Ubuntu 20.04.

1. **Get this folder** into the home folder of the new PC, as `~/allegro_uskin_userguide`.
   Either copy the whole folder from the lab PC, or clone it from the lab's GitHub repository
   (ask for access if you cannot see it):

   ```bash
   cd ~
   git clone https://github.com/PranavPonni/allegro_uskin_userguide.git
   cd allegro_uskin_userguide
   ./scripts/fetch_vendor_libs.sh
   ```

   A clone lacks three vendor libraries: the two MANUS SDK libraries (each larger than GitHub
   accepts) and the grasp library of the hand, `libBHand.so`. `fetch_vendor_libs.sh` copies them
   from another copy of this folder, from an unpacked MANUS SDK in `~/Downloads/ManusSDK`, from
   `/usr/local/lib`, or from a folder you name, and says what is still missing.
   Recordings (`data/`), logs and build results are not in the repository either.

2. **Install ROS 1 Noetic** and the tools to build it:

   ```bash
   sudo apt update
   sudo apt install -y curl
   sudo curl -sSL https://raw.githubusercontent.com/ros/rosdistro/master/ros.key \
     -o /usr/share/keyrings/ros-archive-keyring.gpg
   echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/ros-archive-keyring.gpg] \
   http://packages.ros.org/ros/ubuntu $(. /etc/os-release && echo $UBUNTU_CODENAME) main" | \
     sudo tee /etc/apt/sources.list.d/ros1.list > /dev/null
   sudo apt update
   sudo apt install -y ros-noetic-desktop python3-catkin-tools build-essential git
   ```

   Both ROS versions are no longer maintained. If a line above fails, follow the installation
   page of ROS Noetic (wiki.ros.org) or ROS 2 Foxy (docs.ros.org); only the last line matters.

3. **Install ROS 2 Foxy, the glove libraries and the udev rule of the dongle**: steps 1 to 3 of
   [Manus glove](05_MANUS_TELEOP.md#setting-the-glove-software-up-on-a-new-pc). Then the bridge:

   ```bash
   sudo apt install -y ros-foxy-ros1-bridge
   ```

4. **Install the driver of the hand's adapter** (PEAK PCAN-USB). The hand controller needs PEAK's
   own "chardev" driver, which gives `/dev/pcanusb*`; the driver that comes with Linux is not
   enough. These are the steps of the hand manufacturer:

   ```bash
   sudo apt install -y libpopt-dev ros-noetic-libpcan can-utils
   # download "peak-linux-driver" from the PEAK-System web site, unpack it, then in its folder:
   make clean
   make NET=NO_NETDEV_SUPPORT
   sudo make install
   sudo /sbin/modprobe pcan
   ```

   Check with the hand's USB cable plugged in:

   ```bash
   cat /proc/pcan          # one line per adapter
   ls -l /dev/pcanusb*     # the lab PC shows /dev/pcanusb32
   ```

   If no `/dev/pcanusb*` file appears, the manufacturer's note is: `sudo ./driver/pcan_make_devices 2`
   in the driver folder. The driver must be built again after a kernel update.

5. **The sensor adapters** (esd CAN-USB/2) need nothing: their driver `esd_usb2` is part of
   Ubuntu. Plug them in and check:

   ```bash
   lsusb -d 0ab4:               # four lines
   ip -br link show type can    # can0 ... can3
   ```

6. **Create the folder of the sensor files** and put the reference files there as a start:

   ```bash
   sudo mkdir -p /etc/xela/LOG
   sudo chmod -R a+rwX /etc/xela
   cp ~/allegro_uskin_userguide/config/xela_reference/*.ini /etc/xela/
   ```

   These files describe the sensors of the lab PC. On the new PC run the sensor configuration
   for every finger ([Sensors](03_SENSORS.md#sensor-configuration-xela_conf)); it
   rewrites each file for the sensor that is really connected.

7. **Install the Python modules**:

   ```bash
   sudo apt install -y python3-pip python3-tk
   pip3 install --user numpy pyyaml opencv-python websocket-client pynput matplotlib playsound
   ```

   The GUI itself needs `numpy`, `pyyaml` and `opencv-python`. `websocket-client` is needed by the
   tactile publisher, the others by the scripts in `terminal/`. The lab PC has numpy 1.24.4, PyYAML 6.0.3,
   opencv-python 4.12.0.88, websocket-client 1.8.0, pynput 1.8.1, matplotlib 3.7.5 and
   playsound 1.3.0.

8. **Build and check**:

   ```bash
   cd ~/allegro_uskin_userguide
   ./scripts/build_all.sh
   ./scripts/check_system.sh
   ```

   The build takes about 20 seconds. The glove package prints a few compiler warnings
   ("unused parameter"); they are harmless. The last line must say "Everything is built."

9. **Practise first**: `./start_gui.sh --sim`. Then go through
   [the hardware checklist](08_KNOWN_ISSUES.md#what-still-needs-a-check-on-the-real-hardware).

10. **The learning tools** of the [Learn](gui:learn) page are not part of this repository. They belong
    to the folder `~/hu_env` of the lab PC. Everything except the Learn page works without them.

For the terminal method, `~/.bashrc` of the lab PC loads ROS 2 Foxy in every new terminal. On a new
PC you do not need that line: `source scripts/env_ros1.sh` or `source scripts/env_ros2.sh` sets up
each terminal.

## Words used in this guide

| Word | Meaning |
|------|---------|
| **Taxel** | One sensing point of a fingertip sensor. Each fingertip has 30. Each taxel gives three numbers: X and Y (sideways force, "shear") and Z (pressing force). |
| **Raw counts** | The numbers the sensor sends. They are not newtons. A resting taxel shows a large number (tens of thousands); only the change matters. |
| **Zero / tare** | Remember the resting values and subtract them, so that "nothing touches" reads 0. |
| **CAN** | The cable system that connects the sensors and the hand to their USB adapters. |
| **`ctrl_id`** | The number of a sensor on its CAN cable. `xela_conf` finds it and writes it into the sensor file. |
| **ROS** | The software layer that lets the programs talk to each other. ROS 1 (Noetic) and ROS 2 (Foxy) are two generations that cannot talk to each other directly. |
| **Topic** | A named data stream in ROS, for example `/allegroHand_0/joint_states`. |
| **Node** | One program that takes part in ROS. |
| **roscore / ROS master** | The program every ROS 1 node reports to. It must run first. |
| **Bridge** | The program that copies topics between ROS 2 and ROS 1. |
| **Workspace** | A folder with ROS source code and its build: `ros_ws` (ROS 1), `manus_ros2_ws` (ROS 2). |
| **Source (a file)** | `source file.sh` loads settings into the present terminal. It is how a terminal becomes a ROS 1 or ROS 2 terminal. |
| **Controller** | Here: the program `allegro_node_grasp` that reads the joint angles and drives the motors. |
| **PD control** | Position control: the motors pull each joint towards a target angle. |
| **Joint command** | 16 target angles sent on `/allegroHand_0/joint_cmd`. |
| **Commander** | Any program that sends joint commands. Only one may do so at a time. |
| **Gravity compensation** | The motors only carry the weight of the fingers, so you can move them by hand. |
| **Teleoperation** | Driving the robot hand with your own hand, here through the Manus glove. |
| **Direct teaching** | Recording while you move the robot's fingers by hand, motors off. |
| **Episode** | One recorded demonstration: a folder with one file per timestep. |
| **Timestep** | One moment of an episode: joint angles, commands, fingertip readings, all taken together. |
| **Dataset** | A folder of episodes of the same task. |
| **Practice mode** | The GUI with a simulated hand, sensors and glove (`--sim`). |

## Versions

| Part | Version on the lab PC (December 2026) |
|------|---------------------------------------|
| Operating system | Ubuntu 20.04.6, kernel 5.15 |
| ROS 1 / ROS 2 | Noetic / Foxy, with `ros-foxy-ros1-bridge` |
| Hand | Allegro Hand V4, left, serial `SAH040A080R` in the parameter file |
| XELA programs | `xela_server` 1.7.7 (build 161703) |
| Sensor model | `uSCu`, 30 taxels |
| PEAK driver | `pcan`, release 20210505 |
| Python | 3.8 |

## The typefaces

The GUI brings its own two typefaces, both under the SIL Open Font License, in
`app/web/fonts/bundled/`: **Overused Grotesk** for the text and **Geist Mono** for numbers and
paths. Nothing is loaded from the internet.

Overused Grotesk is an open relative of **Neue Haas Grotesk**. Neue Haas Grotesk itself is a
commercial typeface: there is no free download, so it is not part of this folder. If the lab has
a licence, copy its font files (`.otf`, `.ttf`, `.woff` or `.woff2`) into `app/web/fonts/` and
reload the page, or install the font on the PC; the GUI then uses it for the text. The card
*Typeface* on the [Settings](gui:settings) page says which one is in use.

Back to the [start page](../README.md).
