# 5 · Manus glove and teleoperation

You wear the glove, the robot hand follows your fingers. This chapter covers the chain of
programs behind that, how to start and stop it safely, how the glove angles become joint
commands, and how to set the glove software up on a new PC. Everything here is on the
[Glove](gui:teleop) page (menu **Control**). When the mode **Glove** is chosen on
[Home](gui:home), the round **Start** button there starts this whole chain for you, including
the teleoperation itself.

![The Glove page while the practice glove drives the hand](img/teleop_page.png)

## The chain

Four programs form a chain. Each one needs the one before it.

| # | Program | ROS | What it does |
|---|---------|-----|--------------|
| 1 | Glove publisher `manus_data_publisher` | ROS 2 | Talks to the glove through the USB dongle and publishes the finger angles on `/manus_glove_0`. |
| 2 | Bridge `ros1_bridge dynamic_bridge` | both | Carries `/allegroHand_0/joint_cmd` from the ROS 2 side to the ROS 1 side. |
| 3 | Teleop script `manusallegro.py` | ROS 2 | Turns the 20 glove angles into 16 joint targets and publishes them at 40 Hz. |
| 4 | Hand controller | ROS 1 | Drives the motors towards the targets. See [chapter 4](04_HAND.md). |

The glove software exists only for ROS 2 and the hand driver only for ROS 1. That is the only
reason for the bridge. [Chapter 1](01_SYSTEM_OVERVIEW.md) explains the two ROS versions.

## Before you start

- The hand controller is running and the hand is clear ([chapter 4](04_HAND.md)).
- The Manus USB dongle is plugged into this PC. `lsusb -d 3325:` shows it.
- The glove is charged and switched on, and you wear it on your **left** hand. The teleop scripts
  accept only a left glove.
- Nothing else is commanding the hand. The top bar must not say "Script drives" or "Other commander".
  (The GUI switches its own sliders off by itself when the teleoperation starts.)

## Start the chain in the GUI

1. In the card **Chain** press **Start publisher + bridge**. This starts the glove publisher,
   waits for glove data, then starts the bridge. The Start-up page has the same button under the
   name **Start glove**.
2. The box **Glove publisher** must get a green dot and show a line like "Left glove (id …) at
   … Hz". The card **Glove** now shows your fingers: three bars per finger (knuckle, middle
   joint, end joint; a full bar is 90° bent) and the spread angle. Move your fingers and watch.
3. Press **Vibrate**. All five fingertips of the glove buzz for a moment. This proves that
   commands reach the glove too.
4. The box **ROS bridge** must get a green dot: "ros_bridge node is registered with the ROS
   master".
5. In the card **Teleoperation** choose the script (see the table below). Hold your gloved hand
   **open and flat**, then press **Start** and confirm.
6. The hand moves to its straight home pose (all joints 0) and then follows the glove. The box
   **Teleop script** shows "joint commands reach the hand at 40 Hz".

> **Warning** The hand moves twice by itself: to the straight pose when the script starts, and
> to the straight pose again when you stop it. With the first glove message it then jumps to the
> pose of your hand. Keep objects and fingers away at both moments, and start with your own hand
> open and flat.

The 3-D view shows the measured hand as a solid and the command from the glove as an amber outline.
The difference between the two is how far the hand lags behind or is blocked.

## Stop

| You want | Do this | What happens |
|----------|---------|--------------|
| End the teleoperation | **Stop** in the card **Teleoperation** | The script sends the straight home pose once more, then ends. **The hand opens.** The motors stay on, holding that pose. |
| Let go at once | **E-STOP** or <kbd>Esc</kbd> | The script is killed without a last command, then the motors are switched off. The fingers go limp where they are. |
| End everything | Home → the round **Stop** button (or Start-up → **Stop all**) | Motors off, then all programs in the right order. |

If the hand holds an object, use E-STOP and support the object. *Stop* would open
the hand and drop it.

## The five scripts

All five are in `terminal/script/`. The four variants import the mapping from
`manusallegro.py` and change only which fingers are driven.

| Script | Fingers driven | Notes |
|--------|----------------|-------|
| `manusallegro.py` | all four | Index, middle and ring move together as they curl ("self-touch" help). The glove vibrates on closing. This is the normal choice. |
| `manusallegro_wost.py` | all four | Each finger is tracked on its own. No self-touch help. |
| `3manusallegro.py` | thumb, index, middle | The ring finger stays at home. |
| `3manusallegro_wost.py` | thumb, index, middle | As above, fingers tracked on their own. |
| `2manusallegro.py` | one pair | Argument `index-middle` (default) or `middle-ring`. All other fingers stay at home. |

The script and argument chosen on the page apply to the next start. Which script the page
offers first is set under [Settings](gui:settings) → Manus glove.

## How glove angles become joint commands

The glove publisher sends 20 "ergonomics" angles in degrees: for each of the five fingers one
spread angle and three bend angles (`IndexSpread`, `IndexMCPStretch`, `IndexPIPStretch`,
`IndexDIPStretch`, and so on). The pinky is not used; the Allegro hand has no fifth finger.

`manusallegro.py` then does this, every time a glove message arrives:

1. **Side filter.** Messages that are not from a `Left` glove are dropped.
2. **Smoothing.** Each angle passes a low-pass filter (`EMA_ALPHA = 0.15`).
3. **Fixed mapping.** Each angle gets a fixed offset, a fixed gain and a direction (the lists
   `calib` and `dir_` in `set_target_left()`), is converted to radians, and bending backwards is
   cut off at 0. The thumb has two extra offsets.
4. **Self-touch help** (not in the `_wost` variants). While index, middle and ring curl together,
   their spread joints are pulled towards the middle finger so that the fingertips meet.
5. **Reordering.** The glove order thumb, index, middle, ring becomes the hand's order index,
   middle, ring, thumb.
6. **Vibration.** The glove buzzes more the more thumb and finger close towards each other.

A timer publishes the result at 40 Hz (`INTERP_RATE_HZ`), moving a little towards the newest
target each time (`INTERP_SPEED = 10.0`), so the command is smooth.

Three things follow from this:

- The mapping is **fixed**. It does not measure your hand. If the fingers follow badly,
  calibrate the glove in the MANUS software first. Only then think about the gains.
- The topic `/manus_glove_0`, the side `Left` and the output topic `/allegroHand_0/joint_cmd`
  are constants at the top of `manusallegro.py`. The settings of the GUI do not change them;
  they only decide which glove the GUI displays and records.
- The script does not know the joint limits. The hand controller is what keeps the joints in
  range.

Change the gains only in a copy of the script, with a name that contains `manusallegro` (the GUI
lists every `terminal/script/*manusallegro*.py`), and test with the hand clear.

## Practice glove

In practice mode a simulated glove takes the place of the publisher. It sends the same message
on the same topic, so the bridge and the real teleop script run unchanged. The card
**Practice glove** chooses what it does: `wave`, `open`, `fist`, `pinch`, or `manual` with one
curl slider per finger. Its numbers are tuned so that the fixed mapping of the script produces sensible
poses. It is not a model of a human hand.

## The same in terminals

Each program of the chain is one terminal. The hand controller (and `roscore`) must already
run, see [chapter 7](07_TERMINAL_METHOD.md) for the complete procedure.

Terminal A, the glove publisher:

```bash
source ~/allegro_uskin_userguide/scripts/env_ros2.sh
ros2 run manus_ros2 manus_data_publisher
```

Wait until its log says `MANUS devices: 1 dongle(s), 1 glove(s).` With `0 glove(s)`: switch the
glove on, charge it, hold it near the dongle.

Terminal B, a check:

```bash
source ~/allegro_uskin_userguide/scripts/env_ros2.sh
ros2 topic list | grep manus
ros2 topic hz /manus_glove_0
```

Terminal C, the bridge. This is the only terminal with both ROS versions sourced:

```bash
source /opt/ros/noetic/setup.bash
source /opt/ros/foxy/setup.bash
export ROS_MASTER_URI=http://localhost:11311
ros2 run ros1_bridge dynamic_bridge
```

Terminal D, the teleop script. **The hand moves when you press Enter.**

```bash
source ~/allegro_uskin_userguide/scripts/env_ros2.sh
cd ~/allegro_uskin_userguide/terminal/script
python3 manusallegro.py
```

Stop it with <kbd>Ctrl</kbd>+<kbd>C</kbd>; it sends the home pose and the hand opens. Every two
seconds the script prints a line like

```
diag recv=240 pub=80 drop=0 last_side='Left' last_erg_count=20
```

`recv` must grow (glove messages arrive), `pub` must grow (commands go out), `drop` must stay 0
(a growing `drop` means the glove is not a left one). In the GUI the same lines are behind the
**Log** button of the box **Teleop script**.

## The glove publisher in detail

`manus_data_publisher` uses the MANUS SDK that is part of this folder
(`manus_ros2_ws/src/ManusSDK`). By default it runs in *integrated* mode: it finds the dongle on
this PC by itself and pairs a glove that is not paired yet.

| Setting (GUI: Settings → Manus glove) | Parameter | Meaning |
|----------------------------------------|-----------|---------|
| MANUS Core | `connection_mode` | `integrated` (dongle on this PC, the default), `local` (MANUS Core running on this PC) or `remote` (MANUS Core on another PC). |
| Remote address | `host_ip` | Only for `remote`. `IP` or `IP:port`. |
| Discovery time (s) | `host_discovery_seconds` | Default 5. |
| Pair automatically | `auto_pair` | Default on. |

In a terminal the same settings look like this:

```bash
ros2 run manus_ros2 manus_data_publisher --ros-args \
  -p connection_mode:=remote -p host_ip:=192.168.11.123
```

The first glove appears as `/manus_glove_0`, a second one as `/manus_glove_1`. Each glove also
gets a topic `/manus_glove_0/vibration_cmd` that takes five intensities from 0 to 1 (thumb,
index, middle, ring, pinky).

## Setting the glove software up on a new PC

On this PC everything below is already done. You need it only for a fresh Ubuntu 20.04
installation. The commands are those of the lab manual, with the paths of this folder.

1. Install ROS 2 Foxy:

   ```bash
   sudo apt update
   sudo apt install -y software-properties-common curl
   sudo add-apt-repository universe
   sudo curl -sSL https://raw.githubusercontent.com/ros/rosdistro/master/ros.key \
     -o /usr/share/keyrings/ros-archive-keyring.gpg
   echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/ros-archive-keyring.gpg] \
   http://packages.ros.org/ros2/ubuntu $(. /etc/os-release && echo $UBUNTU_CODENAME) main" | \
     sudo tee /etc/apt/sources.list.d/ros2.list > /dev/null
   sudo apt update
   sudo apt install -y ros-foxy-desktop
   ```

2. Install the build tools and libraries:

   ```bash
   sudo apt install -y python3-colcon-common-extensions python3-argcomplete
   sudo apt-get install -y build-essential libusb-1.0-0-dev zlib1g-dev libudev-dev libncurses5-dev gdb
   ```

3. Allow normal users to open the dongle (udev rule), then re-plug the dongle:

   ```bash
   sudo tee /etc/udev/rules.d/70-manus-hid.rules >/dev/null <<'EOF'
   # HIDAPI/libusb
   SUBSYSTEMS=="usb", ATTRS{idVendor}=="3325", MODE:="0666"
   SUBSYSTEMS=="usb", ATTRS{idVendor}=="1915", ATTRS{idProduct}=="83fd", MODE:="0666"

   # HIDAPI/hidraw
   KERNEL=="hidraw*", ATTRS{idVendor}=="3325", MODE:="0666"
   EOF
   sudo udevadm control --reload-rules
   sudo udevadm trigger
   ```

4. Build the Manus workspace of this folder. The MANUS SDK is already inside it; the lab manual's
   step "copy `~/Downloads/ManusSDK`" is not needed here. (`./scripts/fetch_vendor_libs.sh --check`
   tells you whether the two SDK libraries are there, see
   [chapter 9](09_REFERENCE.md#setting-the-system-up-on-a-new-pc).)

   ```bash
   cd ~/allegro_uskin_userguide
   ./scripts/build_all.sh
   ```

5. Check:

   ```bash
   source ~/allegro_uskin_userguide/scripts/env_ros2.sh
   ros2 run manus_ros2 manus_data_publisher
   ```

   and in a second terminal `ros2 topic list | grep manus`.

The bridge needs one more package: `sudo apt install -y ros-foxy-ros1-bridge` (and ROS Noetic,
see [chapter 9](09_REFERENCE.md)).

## Troubleshooting

| What you see | Likely cause | What to do |
|--------------|--------------|------------|
| "USB dongle not plugged in" in the box **Glove publisher** | The dongle is not visible on USB | Plug it in; `lsusb -d 3325:`. |
| "The udev rule for the Manus dongle … is missing" | New PC, step 3 above not done | Do step 3, re-plug the dongle. |
| Publisher log: `0 glove(s)` or "No glove is visible" | Glove off, empty, or too far away | Switch it on, charge it, hold it near the dongle. |
| Publisher log: "could not connect, trying again in a second" | Integrated mode: the dongle cannot be opened. Remote mode: MANUS Core is not reachable | Check the dongle and the udev rule; for remote check the address under Settings. |
| Publisher log: "don't have a valid SDK license" | The licence is tied to the lab's dongle | Use the lab's own dongle. |
| Glove publisher: "a glove is publishing, but not the one configured" | The glove is on another topic or is a right glove | Settings → Manus glove chooses what the GUI shows. The teleop scripts still need a left glove on `/manus_glove_0`. |
| Teleop log: `drop` grows, `last_side='Right'` | Right glove | Use the left glove, or change `SIDE_FILTER` in a copy of the script. |
| Teleop script stays at "waiting for the first command ..." | The command does not cross the bridge | Has the ROS bridge a green dot? Stop the teleoperation, restart the bridge, start again. |
| **Start** in the card **Teleoperation** is grey | Something is still missing | The line next to the button lists it: hand controller, glove data, bridge, or another program that commands the hand. |
| Fingers follow badly or one finger is offset | Glove calibration, or the fixed gains do not fit your hand | Calibrate the glove in the MANUS software. Try a `_wost` variant. |
| The hand jerked at the start | Your hand was not open and flat | Stop, open your hand, start again. |

Next: [Collecting data](06_DATA_COLLECTION.md)
