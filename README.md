# Allegro Hand · uSkin fingertips · Manus glove — user guide

This folder is everything you need to run the lab's robot hand:

- the **Allegro Hand** (16 joints, left hand),
- the four **XELA uSkin** touch sensors on its fingertips,
- the **Manus glove** that lets you drive the hand with your own hand,
- the recording of demonstrations, with one or two cameras,
- and the training of policies on those demonstrations.

It contains the necessary programs, an operator console (a GUI) that runs the whole system, and
this guide. The set-up can be extended to other hands and sensors, see
[Other hands and sensors](#other-hands-and-sensors).

![Home, the first page of the GUI, while an episode is recorded](docs/img/home_page.png)

## Safety first

Read these six lines before you switch anything on.

> **Danger** The hand is strong enough to pinch a finger or break a cable. Keep hands, hair,
> sleeves and cables out of its reach whenever the motors are on.

1. **Know your stop.** The red **E-STOP** button at the top right of the GUI, or the <kbd>Esc</kbd>
   key, switches the motors off at once. The fingers go limp and drop whatever they hold. If the
   PC does not react, switch off the 12 V power supply of the hand.
2. **The hand moves when you ask it to.** Every pose button moves it. Starting the glove
   teleoperation first moves it to the straight "home" pose. Stopping the teleoperation does the
   same.
3. **One commander only.** Never let two programs send joint commands at the same time (for
   example the glove script and a second script in a terminal). The hand then jumps between the
   two targets. The GUI refuses to start a second commander and warns you when it sees one.
4. **Motors off before you touch the fingers**, unless you deliberately use "Gravity comp" or
   direct teaching.
5. **Be gentle with the fingertips.** The sensors are soft and their flat cables are thin. They
   measure a magnetic field, so a magnet or a steel tool close to a fingertip disturbs them.
6. **Start in practice mode.** `./start_gui.sh --sim` gives you a simulated hand, simulated
   sensors and a simulated glove. Nothing there reaches the real hardware.

## Start in one minute

Open a terminal and type:

```bash
cd ~/allegro_uskin_userguide
./start_gui.sh --sim
```

A window opens. The amber **SIM** tag beside the name says that this is practice mode. The
first page, [Home](gui:home), is the console for everyday work: press the round **Start** button
and the whole system comes up in the right order. Around the button you see the live hand, the
four fingertip maps, the pictures of two cameras and the episode recorder.

To learn what Start does, open [Setup → Start-up](gui:mission). It lists the same procedure step
by step. Every step has its own button, and **More** shows what the step is for and the exact
commands you would type by hand.

When you are comfortable, close practice mode (System → Settings → **Quit the GUI**, or
<kbd>Ctrl</kbd>+<kbd>C</kbd> in the terminal) and start the real system:

```bash
cd ~/allegro_uskin_userguide
./start_gui.sh
```

[Quick start](docs/02_QUICK_START.md) walks you through both, step by step.

## The order of work on the real system

Each line is one step on the Start-up page and one chapter of this guide. The round **Start**
button on Home does steps 2 and 4 for you, and in glove mode step 7 as well.

| # | Step | Page | Chapter |
|---|------|------|---------|
| 1 | Power, cables, adapters | [Setup → Start-up](gui:mission) | [System overview](docs/01_SYSTEM_OVERVIEW.md) |
| 2 | Bring the CAN bus up (needed after every boot) | [Setup → Sensors](gui:sensors) | [Sensors](docs/03_SENSORS.md) |
| 3 | Configure the sensors with `xela_conf` — the file in `/etc/xela` is rewritten, which proves the sensor is alive | [Setup → Sensors](gui:sensors) | [Sensors](docs/03_SENSORS.md) |
| 4 | Start roscore, the hand controller and the four tactile publishers | [Setup → Start-up](gui:mission) | [Hand](docs/04_HAND.md) |
| 5 | Zero the sensors and do the touch test | [Setup → Sensors](gui:sensors) | [Sensors](docs/03_SENSORS.md) |
| 6 | Move the hand: pose buttons, joint sliders, zero check | [Control → Hand](gui:hand) | [Hand](docs/04_HAND.md) |
| 7 | Glove: publisher, bridge, teleoperation | [Control → Glove](gui:teleop) | [Manus glove](docs/05_MANUS_TELEOP.md) |
| 8 | Record demonstrations | [Home](gui:home) | [Data collection](docs/06_DATA_COLLECTION.md) |
| 9 | Look at what you recorded | [Data](gui:data) | [Data collection](docs/06_DATA_COLLECTION.md) |
| 10 | Train a policy on the episodes and let it drive the hand | [Learn](gui:learn) | [Learning](docs/10_LEARNING.md) |

## The menu of the GUI

The menu has six entries. **Setup**, **Control** and **System** hold two pages each; a small tab
strip under the menu switches between the two.

| Menu | Page | What you do there |
|------|------|-------------------|
| **Home** | [Home](gui:home) | The console for everyday work. The round **Start** button brings the whole system up. Around it: the live hand, the four fingertip maps, two cameras, and the episode recorder with the folder the episodes are saved in (<kbd>A</kbd> arm, <kbd>S</kbd> record, <kbd>Y</kbd> keep, <kbd>N</kbd> discard). |
| **Setup** | [Start-up](gui:mission) | The same start-up step by step, with the terminal command behind every step, and a live map of the whole system. |
| | [Sensors](gui:sensors) | CAN bus, sensor configuration (`xela_conf`), tactile publishers, live fingertip maps, zero, touch test, resting data. |
| **Control** | [Hand](gui:hand) | Start the controller, pose buttons (the keyboard keys of the terminal method), joint sliders, saved poses, zero check. |
| | [Glove](gui:teleop) | Glove publisher, ROS 1 ↔ ROS 2 bridge, the teleoperation scripts, live glove view. |
| **Data** | [Data](gui:data) | Replay an episode: video, 3-D hand, fingertips, joint curves, glove angles, format check. |
| **Learn** | [Learn](gui:learn) | Turn recorded episodes into a data set, train a policy on it (ACT, Diffusion Policy or SmolVLA), read its error, and let it drive the hand. |
| **System** | [Tools](gui:tools) | Every running program with its log, ports and who uses them, the lab scripts. |
| | [Settings](gui:settings) | Hand side, sensor ports and channels, glove options, recorder defaults, Quit. |
| **?** | [Guide](gui:guide) | This guide, inside the GUI. Press <kbd>/</kbd> to search. |

The bar at the top is the same on every page: the tag **SIM** (practice mode) or **LIVE** (the
real hardware), the menu, the status dots for hand, sensors and glove, and the red **E-STOP**.

## The chapters

1. [System overview](docs/01_SYSTEM_OVERVIEW.md) — the hardware, the programs, the topics, the joint numbers.
2. [Quick start](docs/02_QUICK_START.md) — your first hour in practice mode, then your first real session.
3. [Sensors](docs/03_SENSORS.md) — CAN bus, `xela_conf`, the `.ini` files, publishers, zero, touch test.
4. [Hand](docs/04_HAND.md) — controller, poses, sliders, the zero check, stopping.
5. [Manus glove and teleoperation](docs/05_MANUS_TELEOP.md) — the glove chain, the scripts, installing the glove software.
6. [Data collection](docs/06_DATA_COLLECTION.md) — recording, the dataset format, the Data page.
7. [The terminal method](docs/07_TERMINAL_METHOD.md) — the whole system by hand, terminal by terminal.
8. [Known issues and troubleshooting](docs/08_KNOWN_ISSUES.md) — what goes wrong and how to fix it.
9. [Reference](docs/09_REFERENCE.md) — settings, scripts, files, ports, keys, installing on a new PC.
10. [Learning](docs/10_LEARNING.md) — the Learn page: data set, training, evaluation, a policy on the hand.

## Training a policy on your recordings

The [Learn](gui:learn) page turns recorded episodes into a training data set, trains ACT,
Diffusion Policy or SmolVLA on it and lets the trained policy drive the hand — through the joint
control of this GUI, so the limits and E-STOP hold for a policy as they do for you.
[Chapter 10](docs/10_LEARNING.md) is the manual of the page.

The training itself is done by the learning tools of the lab PC's `~/hu_env` folder. **They are not
part of this repository**: without them everything except the Learn page works. They bring their own
course: `~/hu_env/README.md`, then the three chapters in `~/hu_env/docs/`.

## What is in this folder

| Path | What it is |
|------|------------|
| `start_gui.sh`, `stop_all.sh` | Start and stop the GUI. |
| `scripts/` | `can_up.sh`, `can_down.sh`, `check_system.sh`, `build_all.sh`, `fetch_vendor_libs.sh` (after a `git clone`), and `env_ros1.sh` / `env_ros2.sh` for terminal work. |
| `app/` | The GUI: `server.py` (start), `uskin/` (back end), `web/` (pages), `nodes/` (two small ROS helper nodes), `sim/` (the simulated hand, sensors and glove of practice mode). |
| `app/web/fonts/` | The typefaces of the GUI: Overused Grotesk for text and Geist Mono for numbers, both under an open licence (`bundled/`). Licensed Neue Haas Grotesk files placed here are used instead (see the `README.txt` there). |
| `config/system.yaml` | The description of the lab set-up. Edit by hand; the GUI never rewrites it. |
| `config/xela_reference/` | A copy of the four `/etc/xela/*.ini` files from the day this folder was made. |
| `ros_ws/` | ROS 1 workspace: hand controller, BHand grasp library, `xela_server_ros`, XELA programs, Python helpers. |
| `manus_ros2_ws/` | ROS 2 workspace: the Manus glove publisher and its messages. |
| `terminal/` | The launchers and scripts for the terminal method (`launcher/`, `script/`). |
| `data/` | Your recordings, unless you choose another folder on Home (**Save to**). `data/_simulation/` belongs to practice mode. |
| `logs/` | One folder per GUI session with the output of every program. |
| `docs/` | The chapters of this guide. |

## Other hands and sensors

Out of the box this folder runs **one Allegro Hand with four XELA uSkin fingertips, a Manus glove
and two cameras**. It can be customised for other hardware:

- **other hands**, for example Sharpa, Tesollo or Wuji,
- **several hands** at once, for example a left and a right one,
- **other or additional sensors**, for example GelSight camera fingertips.

No driver for this other hardware is included; you add it. These are the places to change:

| Part | Where | What to add |
|------|-------|-------------|
| Programs to start | `app/uskin/units.py`, `app/uskin/steps.py` | The driver of the new hand or sensor, and its step on the Start-up page. |
| Live data and commands | `app/nodes/` | The topics of the new device, its number of joints, its limits. |
| Settings | `config/system.yaml`, `app/uskin/config.py` | Names, ports and topics. `hand.num` already chooses the topic `/allegroHand_<num>`; a second hand needs a second section. |
| 3-D view | `app/uskin/urdf.py`, `app/web/js/hand3d.js` | The URDF and the meshes of the new hand. |
| Touch display | `app/web/js/tactile.js` | The layout of the new sensor. A GelSight delivers a picture, so `app/uskin/camera.py` is the model to follow. |
| Recording | `app/uskin/recorder.py` | One key per hand and sensor in every timestep, or one more video. |
| Practice mode | `app/sim/` | A simulated version, so that you can test without the hardware. |
| Glove | `terminal/script/manusallegro.py` | The mapping from the glove angles to the joints of the new hand. |

Test every change in practice mode first (`./start_gui.sh --sim`). A new hand has its own joint
limits and its own way to stop: make sure that **E-STOP** works before anything else.

## Where the commands come from

The commands come from the lab manual "Manual for hand & sensor". Where a command in the manual no
longer works, [Known issues](docs/08_KNOWN_ISSUES.md) says so.
