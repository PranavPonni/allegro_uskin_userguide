# 1 · System overview

This chapter explains what is on the table and which program talks to which device. Read it once;
the other chapters assume you know the words used here.

## The hardware

| Part | What it is | Connected through | Seen by Linux as |
|------|-----------|-------------------|------------------|
| **Allegro Hand** (V4, left hand) | Robot hand: 4 fingers × 4 joints = 16 motors. Needs its own 12 V power supply. | One **PEAK PCAN-USB** adapter | `/dev/pcanusb32` |
| **uSkin fingertips** (XELA, model `uSCu`) | Four curved touch sensors, one per fingertip. 30 sensing points ("taxels") each. | Four **esd CAN-USB/2** adapters, one per finger | `can0`, `can1`, `can2`, `can3` |
| **Manus glove** | Data glove. Measures how far each of your finger joints is bent. | Its **USB dongle** (wireless link to the glove) | a USB HID device |
| **Camera** | Webcam that films the hand while you record. | USB | `/dev/video0` |
| **Camera 2** | Second webcam, another view of the hand (optional). | USB | `/dev/video2` |
| **PC** | Ubuntu 20.04 with ROS 1 Noetic and ROS 2 Foxy. | | |

Two different CAN systems are in use and they have nothing to do with each other:

- The **hand** uses the PEAK adapter with PEAK's own driver. There is nothing to "bring up"; the
  controller opens `/dev/pcanusb32` by itself.
- The **sensors** use the esd adapters as normal Linux network interfaces (`can0` … `can3`).
  These are **down after every boot** and must be brought up at 1 Mbit/s before anything works.

Which finger is on which interface is written in the sensor files:

| Finger | CAN interface | Sensor file | TCP port | ROS namespace | `ctrl_id` in the file today |
|--------|---------------|-------------|----------|---------------|-----------------------------|
| thumb  | `can0` | `/etc/xela/thumb.ini`  | 5000 | `thumb_tip`  | 0  |
| index  | `can1` | `/etc/xela/index.ini`  | 5050 | `index_tip`  | 11 |
| middle | `can2` | `/etc/xela/middle.ini` | 5100 | `middle_tip` | 7  |
| ring   | `can3` | `/etc/xela/ring.ini`   | 5150 | `ring_tip`   | 11 |

> **Important** Linux hands out the names `can0` … `can3` in the order in which it finds the
> adapters. If the adapters are plugged into other USB sockets, the numbers can change, and then
> `thumb.ini` may point at the sensor of another finger. The **touch test** on the Sensors page
> finds this in a minute: press each fingertip and see which map lights up.

## The programs

```text
   YOUR HAND                                                            ROS 2 (Foxy)
   Manus glove ··· USB dongle ──► manus_data_publisher ──► /manus_glove_0
                                                                │
                                                     manusallegro.py   (teleoperation script, 40 Hz)
                                                                │
                                                     /allegroHand_0/joint_cmd
                                                                │
                                              ros1_bridge  dynamic_bridge
   ─────────────────────────────────────────────────────────────┼──────────────────────────────
                                                                ▼                   ROS 1 (Noetic)
   Allegro Hand ◄── PCAN-USB ──► allegro_node_grasp ◄── /allegroHand_0/joint_cmd   (joint targets)
                                        │           ◄── /allegroHand_0/lib_cmd     (home, ready, off ...)
                                        └──────────► /allegroHand_0/joint_states   (333 Hz)

   fingertip ◄── can0 ──► xela_server :5000 ◄── websocket ──► xela_service ──► /thumb_tip/xServTopic
   fingertip ◄── can1 ──► xela_server :5050 ◄── websocket ──► xela_service ──► /index_tip/xServTopic
   fingertip ◄── can2 ──► xela_server :5100 ◄── websocket ──► xela_service ──► /middle_tip/xServTopic
   fingertip ◄── can3 ──► xela_server :5150 ◄── websocket ──► xela_service ──► /ring_tip/xServTopic
                                                                                   (100 Hz each)
   roscore  = the ROS 1 master (port 11311). Every ROS 1 program registers there.
```

| Program | Comes from | What it does |
|---------|-----------|--------------|
| `roscore` | ROS Noetic | The ROS 1 master. Start it first and leave it running. |
| `allegro_node_grasp` | `ros_ws` (Allegro driver + BHand library) | Reads the 16 joint angles and drives the motors. Starts with the **motors off**. |
| `xela_server` | XELA (a ready-made program in `ros_ws/src/xela_package/xela_suite_linux`) | Reads one sensor from its CAN interface and serves the data on a TCP port. |
| `xela_service` | `ros_ws` (`xela_server_ros`) | Connects to one `xela_server` and publishes the ROS topic. |
| `xela_conf` | XELA | Scans a CAN interface for a sensor and writes its `.ini` file. This is the sensor "calibration" step. |
| `xela_viz` | XELA | XELA's own viewer window for one sensor. |
| `manus_data_publisher` | `manus_ros2_ws` (MANUS SDK) | Talks to the glove through the dongle, publishes the finger angles. |
| `dynamic_bridge` | `ros-foxy-ros1-bridge` | Copies topics between ROS 2 and ROS 1. |
| `manusallegro.py` | `terminal/script` | Turns the 20 glove angles into 16 joint targets for the hand. |
| The GUI | `app/` | Starts and stops all of the above, shows their output, and adds the live views, checks and recorder. |

## Why two ROS versions

The hand driver and the sensor programs were written for **ROS 1** (Noetic). The MANUS software
only exists for **ROS 2** (Foxy). A ROS 1 program cannot see a ROS 2 topic, so the **bridge**
carries the joint commands from the glove side to the hand side.

A terminal can be set up for ROS 1 or for ROS 2. Mixing both in one terminal is the most common
source of strange errors. On this PC `~/.bashrc` sets up **ROS 2 Foxy in every new terminal**, so
for ROS 1 work you must switch first. This folder gives you one line for each:

```bash
source ~/allegro_uskin_userguide/scripts/env_ros1.sh     # a clean ROS 1 terminal
source ~/allegro_uskin_userguide/scripts/env_ros2.sh     # a clean ROS 2 terminal
```

The GUI does this for every program it starts, so inside the GUI you never have to think about it.
[The terminal method](07_TERMINAL_METHOD.md) shows which terminal needs which.

## The topics

| Topic | Message | Rate | Meaning |
|-------|---------|------|---------|
| `/allegroHand_0/joint_states` | `sensor_msgs/JointState` | 333 Hz | Measured angle (rad), speed and motor effort of the 16 joints. |
| `/allegroHand_0/joint_cmd` | `sensor_msgs/JointState` | sender decides | 16 target angles. The controller switches to position control and moves there. |
| `/allegroHand_0/lib_cmd` | `std_msgs/String` | on demand | One word: `home`, `ready`, `grasp_3`, `grasp_4`, `pinch_it`, `pinch_mt`, `envelop`, `gravcomp`, `off`, `save`, `pdControl`. |
| `/allegroHand_0/envelop_torque` | `std_msgs/Float32` | on demand | Strength of the envelop grasp. |
| `/thumb_tip/xServTopic` (and `index_tip`, `middle_tip`, `ring_tip`) | `xela_server_ros/SensStream` | 100 Hz | 30 taxels, each with x, y, z as raw counts. |
| `/manus_glove_0` (ROS 2) | `manus_ros2_msgs/ManusGlove` | set by the glove software | Glove id, side, 20 "ergonomics" angles in degrees. |
| `/manus_glove_0/vibration_cmd` (ROS 2) | `manus_ros2_msgs/ManusVibrationCommand` | on demand | Makes the glove's fingertips vibrate. |

> **Warning** Sending anything on `joint_cmd` switches the motors **on**, even after "Motors OFF".
> That is why E-STOP first stops every program that sends joint commands and only then switches
> the motors off.

## The 16 joints

The joint order is the same everywhere: in the topics, in the recorded data and on the sliders.

| # | Finger | Joint | Range (rad) | | # | Finger | Joint | Range (rad) |
|---|--------|-------|-------------|---|---|--------|-------|-------------|
| 0 | index | sideways (abd) | −0.47 … 0.47 | | 8 | ring | sideways (abd) | −0.47 … 0.47 |
| 1 | index | knuckle (MCP) | −0.196 … 1.61 | | 9 | ring | knuckle (MCP) | −0.196 … 1.61 |
| 2 | index | middle joint (PIP) | −0.174 … 1.709 | | 10 | ring | middle joint (PIP) | −0.174 … 1.709 |
| 3 | index | end joint (DIP) | −0.227 … 1.618 | | 11 | ring | end joint (DIP) | −0.227 … 1.618 |
| 4 | middle | sideways (abd) | −0.47 … 0.47 | | 12 | thumb | rotation | 0.263 … 1.396 |
| 5 | middle | knuckle (MCP) | −0.196 … 1.61 | | 13 | thumb | sideways (abd) | −0.105 … 1.163 |
| 6 | middle | middle joint (PIP) | −0.174 … 1.709 | | 14 | thumb | knuckle (MCP) | −0.189 … 1.644 |
| 7 | middle | end joint (DIP) | −0.227 … 1.618 | | 15 | thumb | end joint (IP) | −0.162 … 1.719 |

All angles are in radians (1 rad = 57.3°). Zero means "finger straight". The thumb rotation
(joint 12) cannot reach zero; its smallest value is 0.263 rad.

The Allegro Hand has four fingers. The glove has five; its little finger is not used.

## The fingertip sensors

- One fingertip has **30 taxels**. Each taxel reports three numbers: **x** and **y** (sideways
  force, "shear") and **z** (pressing force).
- The numbers are **raw counts**, not newtons. An untouched taxel reads roughly 30 000 – 40 000 on
  each axis. A firm press changes z by a few hundred to a few thousand counts.
- Because the resting value is different for every taxel, all programs first store a **zero**
  (the resting reading) and then work with the difference. In the GUI this is the "Zero"
  button; the terminal data collector does the same when it starts.
- A reading in which half or more of the values are 0 or 1 is treated as a **dead sensor**, both
  by the terminal collectors and by the GUI.

## Two ways to run everything

**The GUI** (`./start_gui.sh`) starts every program with the right environment, in the right
order, and shows you whether each one really works. Use it for daily work.

**The terminal method** is what the lab did before the GUI existed: seven terminals, one program
in each. You should be able to do it, because it is what you fall back on when something is
broken, and because it is how you understand error messages. The GUI shows the terminal commands
next to every button, and [chapter 7](07_TERMINAL_METHOD.md) lists the whole procedure.

Both ways use the same programs and the same topics. A hand controller that was started in a
terminal shows up in the GUI as "started outside the GUI": the GUI can use it, but only the
terminal can stop it.

## Practice mode

`./start_gui.sh --sim` replaces the three hardware programs (hand controller, `xela_server`,
glove publisher) by simulated ones. Everything else is the real program: `roscore`,
`xela_service`, the bridge, the teleoperation scripts, the recorder.

Practice mode is kept apart from the real system in four ways:

| | Real | Practice |
|---|------|----------|
| ROS 1 master port | 11311 | 11411 |
| ROS 2 domain | default (0) | 77, this PC only |
| Sensor ports | 5000, 5050, 5100, 5150 | 15000, 15050, 15100, 15150 |
| Sensor files | `/etc/xela/*.ini` | `data/_simulation/etc_xela/*.ini` |
| Recordings | `data/` | `data/_simulation/datasets/` |
| Settings changed in the GUI | `config/gui_settings.yaml` | `data/_simulation/gui_settings.yaml` |

So a simulated command cannot reach the real hand, even if the real system is running in other
terminals at the same moment.

Next: [Quick start](02_QUICK_START.md)
