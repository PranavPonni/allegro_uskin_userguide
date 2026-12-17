# 8 · Known issues

Things about this set-up that surprise people. Each one says what happens, how it was found,
and what to do. Read the first section before your first session on the real hardware.

## What still needs a check on the real hardware

The GUI was built and tested in **practice mode**: against simulated programs that speak the
same ROS topics, the same WebSocket protocol and the same `xela_conf` dialogue as the real ones.
The real programs were not driven by the GUI during development, because the hardware was in
use. The first session on the real system should therefore be done by someone who knows the
terminal method, in this order, with a hand on the power switch:

- [ ] `./scripts/check_system.sh` shows no `FAIL` line (apart from CAN `DOWN` after a reboot).
- [ ] [Sensors](gui:sensors): **Bring up** asks for the password and the four tiles turn green.
- [ ] Sensor wizard on one finger: the scan runs, the `Save:` question appears, `y` rewrites the
      file, the model line is corrected to `uSCu`.
- [ ] Tactile publishers: four rows green, 30 taxels at about 100 Hz. Touch test passes.
- [ ] [Hand](gui:hand): the controller starts, *Joint states* shows about 333 Hz, the 3-D hand
      matches the real one. **Motors OFF**, **Home**, **Gravity comp** behave as in the terminal.
- [ ] Joint sliders at a low speed limit (0.2 rad/s): one joint follows, **E-STOP** lets go.
- [ ] [Glove](gui:teleop): chain green, teleoperation follows, **Stop** opens the hand.
- [ ] **E-STOP** during teleoperation, then start the teleoperation again: the hand follows the
      glove again.
- [ ] [Home](gui:home): one short episode in each mode, saved in the folder chosen under
      **Save to**; the [Data](gui:data) page shows every check green.

If a step behaves differently from this guide, stop, use the terminal method
([chapter 7](07_TERMINAL_METHOD.md)), and note what happened.

The [Learn](gui:learn) page was added later and has been tested in **practice mode only**: no
learned policy has driven the real hand yet. The first time, follow the four steps of
[chapter 10](10_LEARNING.md#on-the-real-hand-the-first-time) and check on the way:

- [ ] **Dry run** on the real system: a line `furthest joint target …` appears once a second,
      and the hand does not move.
- [ ] **Run on the hand** opens the dialog **The real hand will move**. **Cancel** starts
      nothing.
- [ ] The first run with **Speed rad/s** `0.3` and **Seconds** `5`: the hand moves slowly.
      **Stop** leaves it holding its pose; <kbd>Esc</kbd> lets it go limp.
- [ ] While the policy drives, the sliders and pose buttons of the [Hand](gui:hand) page are
      locked.
- [ ] For a run that was trained on practice recordings, the button **Run on the hand** is grey.

## The address of the tactile server

**What happens.** `tactile_config/config.yaml` gives every sensor `ip: 192.168.11.26`.
`xela_server` opens its port on that address, so it must be one of this PC's own addresses. The
PC gets its addresses in the 192.168.11.x network from the network (DHCP), so they change: on
2026-12-14 it had 192.168.11.3 and 192.168.11.19, not 192.168.11.26. On a PC that does not have
the address, `xela_server` fails with

```text
Error in WS: OSError: [Errno 99] error while attempting to bind on address ('192.168.11.26', 5000): cannot assign requested address
```

and no fingertip data arrives. (Checked with `xela_server` 1.7.7 on this PC on 2026-12-14.)

**What this folder does.** Server and ROS node run on the same PC, so `localhost` always works.

- The GUI uses the configured address only if the PC really has it, otherwise `localhost`
  (*Settings → Fingertip sensors → Address mode → auto*).
- `terminal/launcher/tactile_launch.py` in this folder does the same and prints a note.
  `--strict-ip` switches that off.

## The ring-finger corrections are not applied

**What happens.** `allegro_config/config.yaml` contains corrections for the ring finger (a motor
direction for joint 11 and offsets for joints 9, 10 and 11, "captured from this hand on
2026-09-09"). `allegro_launch.py` passes them to `roslaunch`. But the launch file
`allegro_hand.launch` has no matching arguments any more, so they never reach the driver. They
were added on 2026-09-24 and removed on 2026-09-28.

**How it was found.** Printing the parameters the launch file would give the controller
(`roslaunch --dump-params …`) shows none of the `joint_*` settings.

**What to do.** Nothing, as long as the zero check ([chapter 4](04_HAND.md#the-zero-check)) is
fine. If the ring finger is off, read
[What to do if a joint is off](04_HAND.md#what-to-do-if-a-joint-is-off) and decide together with
the person responsible for the hand. The GUI behaves exactly like the launcher here.

## `xela_conf` writes the wrong model

**What happens.** `xela_conf` does not know the curved fingertip sensor. It writes
`model = uSPa44` (a flat 4 × 4 sensor). With that line the publisher delivers 16 taxels instead
of 30. The line must say `model = uSCu`.

**How it was found.** XELA's own log of the configuration runs shows `uSPa44` every time, and
each time the file was edited to `uSCu` shortly afterwards.

**What to do.** The sensor wizard corrects the line by itself. In a terminal:
`sed -i 's/^model = .*/model = uSCu/' /etc/xela/thumb.ini`. The Sensors page and the Home page
warn about "16 taxels instead of 30".

## Old glove recordings hold no real command

**What happens.** `manus_datacollection.py` stores `hand_jnt_cmd_pos` from the helper
class `AllegroHand`. That value is set once, to the pose at the moment the script starts, and
changes only when the script itself sends a command. The collector never sends one; the command
comes from `manusallegro.py` in another terminal. So in these recordings `hand_jnt_cmd_pos` is
the same 16 numbers in every timestep.

**How it was found.** In all ten older glove datasets of the lab (sampled at three
timesteps in four episodes each) the command is constant. The same is true for `newsmallbolt`,
which has no glove keys. In `bolt`, `smallbolt/M2` and `smallbolt/M3` the command changes.

**What to do.** Do not train a model on `hand_jnt_cmd_pos` of those sets. The GUI recorder reads
the real command from `/allegroHand_0/joint_cmd`. The Data page shows the check
"hand_jnt_cmd_pos is identical in every timestep" for affected episodes.

## Most old glove recordings hold no glove angles

**What happens.** In nine of those ten glove datasets `manus_received` is `False` in every
sampled timestep: the files hold no glove angles. Only `old/rugby_rotation` has them. When no
glove data arrives, the terminal collector prints one line at its start ("[manus] WARNING: No Manus
glove data received yet!") and records anyway.

**What to do.** If you need the glove angles in the data, look at [Home](gui:home) before you
record: there must be no mark **Glove** under the Arm button (it means "No Manus glove data").
After recording, the check "Manus glove data in every timestep" on the Data page must be green.

## The videos of the terminal collector play too slowly

The terminal collector writes every frame the camera delivers and labels the file 20 frames per
second. The lab camera delivers more, so the video of a 10-second episode is about 14 seconds
long (`bigbolt`: 100 timesteps, about 290 frames). Nothing is lost; only the playing speed is
off. The GUI recorder writes exactly 20 frames per second of real time.

## The lab manual: two mistakes

- **`HAND:=right`.** The hand in the lab is a left hand. The launcher uses `HAND:=left`. With `right`
  the controller sets its grasp library up for a right hand.
- **`sudo kill -9 5000`.** `5000` is the port. `kill` needs the process id from the `PID` column
  of `sudo lsof -i :5000` ([chapter 7](07_TERMINAL_METHOD.md#checking-and-repairing)).

## The log of `xela_server` grows without limit

`xela_server` appends everything it does to `/etc/xela/LOG/xela_server.log`. On 2026-12-14 that
file had 6.6 GB. The Start-up page and `./scripts/check_system.sh` warn when it is larger than 1 GB.

To empty it, stop all tactile publishers first, then:

```bash
: > /etc/xela/LOG/xela_server.log
```

This empties the file and keeps it in place. Do not delete the folder `/etc/xela/LOG`.

## Only one program may command the hand

Every message on `/allegroHand_0/joint_cmd` switches the controller to position control and sets
all 16 targets. Two programs that publish there at the same time make the hand jump between two
poses. The GUI therefore

- switches its sliders off when the teleoperation starts,
- locks the pose buttons while the teleoperation or a lab script is in control,
- shows a red mark **Other commander!** in the top bar when a program it did not start publishes on
  `joint_cmd`, and refuses to start a second one.

A terminal has no such guard. Before you start a script that commands the hand, check
`rostopic info /allegroHand_0/joint_cmd`.

For the same reason an E-STOP first stops the programs that send commands and only then switches
the motors off: a command that arrives after "off" would switch them on again.

## E-STOP is software

The red button and <kbd>Esc</kbd> send "motors off" through the PC. They need a working PC, a
working ROS master and a running controller. They are not a safety device. The power switch of
the hand's 12 V supply is.

## A killed ROS 2 program can make the next one deaf

ROS 2 Foxy passes data between the programs on one PC through shared memory (the files
`/dev/shm/fastrtps_port…`). A program that ends normally (**Stop**, <kbd>Ctrl</kbd>+<kbd>C</kbd>)
hands its two ports back. A program that is killed does not, and Foxy's Fast DDS does not always
notice. The next program that gets the same port starts normally but receives nothing. In
practice mode this showed up as a teleoperation that ran while the hand stood still, with
`recv=0` in its log.

The GUI kills the teleoperation script on purpose at every **E-STOP** and every
stop of the whole system, so it guards against this itself: it keeps the ports of a killed program out
of use and deletes them once no running program has them open. The activity log then shows a
line that starts with `ROS 2 shared memory:`. Nothing needs doing.

A terminal has no such guard. If a ROS 2 program that you started in a terminal stays deaf after
another one was killed (`kill -9`, a closed terminal window), stop all ROS 2 programs and restart
the PC: `/dev/shm` is emptied at every boot.

## Every new terminal loads ROS 2

`~/.bashrc` on this PC ends with `source /opt/ros/foxy/setup.bash`. A ROS 1 program started in
such a terminal sees two ROS versions. Sourcing a ROS 1 workspace on top prints "ROS_DISTRO was
set to 'foxy' before. Please make sure that the environment does not mix paths from different
distributions." The lab's Python scripts work that way; C++ tools and `roslaunch` are safer in a
clean terminal. `source scripts/env_ros1.sh` and `source scripts/env_ros2.sh` give you one.

## Smaller things

- **`zero.yaml` says "Right".** `allegro_hand_parameters/zero.yaml` is the template of another
  hand (right, serial `SAH040A080R`) and holds no offsets. The launch file overrides the side
  with `HAND:=`; the controller really gets `which_hand: left`.
- **`70-manus.rules`.** `/etc/udev/rules.d/70-manus.rules` calls the USB id `0ab4:0010` a
  "MANUS transceiver". That id is the esd CAN-USB/2 sensor adapter. The rule only opens the
  device permissions and does no harm. The rule the glove needs is `70-manus-hid.rules`.
- **`taxel_calib.py`** listens to `/xela/0/values` and `/xela/1/values`. These topics do not
  exist in this set-up, so the script records nothing. The card **Resting data** of the Sensors page
  does that job.
- **The leader device.** `teleop.py` and `leader_datacollection.py` need the leader device and
  its package `allegro_leader`. The package is not part of this folder.
- **The teleop scripts have their settings inside the file.** Topic `/manus_glove_0`, side
  `Left` and output topic are constants ([chapter 5](05_MANUS_TELEOP.md)).
- **Do not run two copies of the lab software at the same time.** They share the hand, the CAN
  interfaces, the ports and the ROS master.

Next: [Reference](09_REFERENCE.md)
