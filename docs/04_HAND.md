# 4 · The hand

Starting the controller, moving the hand with pose buttons and sliders, checking the joint zeros,
and stopping. Everything here is on the [Hand](gui:hand) page (menu **Control**).

![The Hand page with joint control switched on](img/hand_page.png)

## Before you start

- The 12 V power supply of the hand is on, and its USB cable (PEAK adapter) is plugged in.
  `ls /dev/pcanusb*` must show a device.
- Nothing is within reach of the fingers.
- You know where **E-STOP** is: the red button at the top right, or the <kbd>Esc</kbd> key. The
  key works on every page, also while a dialog covers the button.

The hand does **not** need the sensor CAN bus. It has its own adapter.

## Start the controller

**In the GUI.** In the card **Controller** press **Start** and answer the safety question
(practice mode does not ask). If no ROS master is running, the GUI starts `roscore` first. After
a few seconds the line of the controller says "joint_states at 333 Hz" and the 3-D hand takes
the pose of the real hand.

The controller starts with the **motors off**. Nothing moves until you press a pose button or
switch the joint control on.

**In a terminal** — the launcher:

```bash
source ~/allegro_uskin_userguide/scripts/env_ros1.sh
cd ~/allegro_uskin_userguide/terminal/launcher
python3 allegro_launch.py --config ./allegro_config/config.yaml
```

or the single command behind it:

```bash
source ~/allegro_uskin_userguide/scripts/env_ros1.sh
roslaunch allegro_hand_controllers allegro_hand.launch HAND:=left CONTROLLER:=grasp VISUALIZE:=true
```

In the terminal method this terminal also reads your keys (see the table below), and RViz opens
with a model of the hand. Stop with <kbd>Ctrl</kbd>+<kbd>C</kbd>.

| Argument | Meaning |
|----------|---------|
| `HAND:=left` | Which hand. The lab's hand is a **left** hand. (The old lab manual says `right`; that was the earlier set-up.) |
| `CONTROLLER:=grasp` | The controller with the grasp library. Only this one knows all pose buttons, and the lab always uses it. The others exist but are not needed for the lab's work: `pd` and `velsat` are plain position controllers that know only Home, Save pose, PD hold and Motors OFF; `torque` takes torque commands only: the pose buttons, the sliders and the glove do not move the hand, and the GUI offers only Motors OFF for it. The Hand page greys out the buttons the chosen controller does not know. |
| `VISUALIZE:=true` | Also open RViz. The GUI uses `false` because it has its own 3-D view; on the real hardware the **RViz** button opens it when you want it. |
| `KEYBOARD:=false` | Do not start the keyboard node. The GUI uses this, because its buttons replace the keys. |
| `JSP_GUI:=false` | Do not open the ROS slider window. Leave it `false`, see the warning below. |

`allegro_launch.py` takes the side of the hand (`hand_type`), the controller, `rviz` and
`slidebar` from `terminal/launcher/allegro_config/config.yaml`. The GUI takes the first three
from its own settings file, `config/system.yaml`, section `hand` (see [Settings](gui:settings)).

> **Warning** `slidebar: true` (roslaunch `JSP_GUI:=true`) opens a ROS window with one slider per
> joint. That window sends joint commands from its first second: the motors switch **on** and the
> hand moves to the pose of those sliders as soon as the controller starts. It also keeps sending,
> so "Motors OFF" lasts only a moment. It is switched off. The GUI never starts it; use the
> sliders of the [Hand](gui:hand) page, which are speed-limited and obey E-STOP.

## Pose buttons

Each button sends one word to the controller on `/allegroHand_0/lib_cmd`. These are the same
words the keyboard node sends in the terminal method. **The hand moves when you press one.**

| Button | Key | Word sent | What the hand does |
|--------|-----|-----------|--------------------|
| Home | <kbd>H</kbd> | `home` | Moves to the home pose of the grasp library. |
| Ready | <kbd>R</kbd> | `ready` | Fingers pre-shaped for grasping. |
| Grasp 3 | <kbd>G</kbd> | `grasp_3` | Three-finger grasp. |
| Grasp 4 | <kbd>F</kbd> | `grasp_4` | Four-finger grasp. |
| Pinch I-T | <kbd>P</kbd> | `pinch_it` | Pinch with index and thumb. |
| Pinch M-T | <kbd>M</kbd> | `pinch_mt` | Pinch with middle and thumb. |
| Envelop | <kbd>E</kbd> | `envelop` | Power grasp around an object. |
| Gravity comp | <kbd>Z</kbd> | `gravcomp` | The fingers float; you can move them by hand. |
| Motors OFF | <kbd>O</kbd> | `off` | No torque. The fingers go limp. |
| Save pose | <kbd>S</kbd> | `save` | Remembers the present joint angles. |
| PD hold | <kbd>Space</kbd> | `pdControl` | Holds the remembered pose. |

- The keys work in the GUI only after you switch on **Keys** in the header of the card
  **Poses**, and only while the Hand page is open. This prevents an accidental key press
  from moving the hand.
- **Hold pose** in the card **Controller** is "Save pose" followed by "PD hold".
- The slider *Envelop* changes how hard the envelop grasp squeezes (1.0 is the
  factory value). Press **Set** to send it.
- While the glove teleoperation or a lab script drives the hand, the pose buttons are locked.
  *Motors OFF* and E-STOP always work.

From a terminal you can send the same words yourself:

```bash
source ~/allegro_uskin_userguide/scripts/env_ros1.sh
rostopic pub -1 /allegroHand_0/lib_cmd std_msgs/String "data: 'home'"
rostopic pub -1 /allegroHand_0/lib_cmd std_msgs/String "data: 'off'"
```

## Joint control with the sliders

Switch **Joint control** on and confirm (practice mode does not ask). The motors switch
on and the hand **holds the pose it has at that moment** — it does not jump. Then:

- Each slider moves one joint. The number on the left is the joint number (see the table in
  [chapter 1](01_SYSTEM_OVERVIEW.md#the-16-joints)).
- The **green mark** on a slider is where the joint really is. The knob is where you asked it to
  go.
- The hand never moves faster than the **Speed** set above the sliders (0.8 rad/s by default).
  Lower it for your first tries.
- *rad / deg* switches the display.
- A slider that has the focus can be moved in small steps with the arrow keys.

Switch it off when you are done. The hand keeps holding its last pose until you press another
pose button or **Motors OFF**.

While the sliders are on, the GUI sends the 16 target angles on `/allegroHand_0/joint_cmd` at
100 Hz. The top bar then says "Sliders drive".

## Saved poses

Type a name and press **Save** to store the present pose of the hand. **Go** moves the hand to a
saved pose at the speed limit; it needs the joint control switched on. Two poses are built in:
"Straight (zero pose)" and "Half curl". Your poses are kept in `config/poses.json`. Practice mode
has its own list (`data/_simulation/poses.json`), so a pose you saved while practising never
appears next to the real hand.

## Reading the page

- **3-D view:** the solid hand is the measured pose, the amber outline is the commanded pose. A
  fingertip lights up when its sensor feels contact. Drag to rotate, shift-drag to move, wheel to
  zoom, double-click to reset. The buttons under the view (3-D, Palm, Back, Side, Top) choose a
  fixed viewpoint.
- **Motor effort:** 16 bars, one per joint. A bar that stays high means the joint is
  pushing against something. Open the hand or press E-STOP.
- **In control:** who is sending joint targets right now — nobody, the sliders, the glove, or a
  lab script.
- **Last command:** the last word that went out on `lib_cmd`.

## Stopping

| You want | Do this | What happens |
|----------|---------|--------------|
| Let go **now** | **E-STOP** or <kbd>Esc</kbd> | Every program that sends joint commands is stopped, then the motors are switched off. The fingers go limp. |
| Let go, calmly | **Motors OFF** | The motors are switched off. |
| Stop the controller | **Stop** in the controller card | The GUI sends Motors OFF first, then ends the controller program. |
| Stop everything | Home → the round **Stop** button (or Start-up → **Stop all**), or Settings → **Quit the GUI** | Motors off, then every program in the right order. |

The <kbd>Esc</kbd> key works on every page, also while a dialog is open. For about a second
after an E-STOP the GUI refuses commands that would switch the motors on again, so that a click
that was already on its way cannot undo the stop.

In the terminal method, press <kbd>O</kbd> (motors off) **before** you stop the controller with
<kbd>Ctrl</kbd>+<kbd>C</kbd>. When the driver ends it only stops the status messages of the hand
and closes the adapter; it does not send a servo-off command.

> **Danger** E-STOP is a software stop. If the PC hangs, or the hand does something you do not
> understand, switch off the 12 V power supply of the hand.

## The zero check

The Allegro Hand V4 measures its joint angles itself. There is no calibration routine to run and
nothing is zeroed when the controller starts. What you can and should do is **check** that
"0 rad" really means "finger straight":

1. Press **Motors OFF**.
2. Straighten the index, middle and ring finger by hand, flat against a ruler or the table edge.
   Stretch the thumb.
3. Choose a tolerance (± 0.10 rad is a sensible start) and press **Read**.

The table lists the 16 joints with the angle each one reports and how far that is from zero.

- `ok` — within the tolerance.
- `off` — outside the tolerance. First make sure the finger was really straight and try again.
- `cannot reach 0` — the thumb rotation (joint 12) has no zero inside its range; it is not judged.
- `outside its range` — the joint reports an angle it cannot physically have. Read the next
  section.

Do the check when you take over the set-up, after the hand was repaired, and whenever the
teleoperation or a replayed pose looks wrong on one finger. Every check is also saved as
`zero_check_<time>.json` in the log folder of the session (`logs/<date_time>/`).

## What to do if a joint is off

Do not change anything on your own the first time. Tell the person responsible for the hand, and
bring the table of the zero check.

Background for that conversation:

- The driver in this folder can correct single joints. It reads four
  optional settings per joint when the controller starts: `joint_position_offset` (an angle that
  is added to the reading, in rad), `joint_position_direction` (+1 or −1),
  `joint_motor_direction` (+1 or −1) and `joint_zero_on_start` (take the pose at start as zero).
- The launcher's `allegro_config/config.yaml` still contains such corrections for the **ring finger**
  (joints 9, 10 and 11), measured on 2026-09-09, and `allegro_launch.py` still passes them on.
- But the launch file `allegro_hand.launch` no longer hands them to the driver: the lines were
  added on 2026-09-24 and removed again on 2026-09-28.
  **So today these corrections have no effect**.
  The GUI passes exactly the same arguments as `allegro_launch.py`, so it behaves the same.

If the lab decides that a correction is needed again, there are two ways to switch it back on.
Both need a restart of the controller.

1. Put the lines back into
   `ros_ws/src/allegro_hand_packages/allegro_hand_controllers/launch/allegro_hand.launch`
   (one `<arg>` and one `<param>` per setting). No rebuild is needed for a launch file.
2. Or write the values into
   `ros_ws/src/allegro_hand_packages/allegro_hand_parameters/zero.yaml`, which the launch file
   loads into the controller:

   ```yaml
   joint_position_offset:
     joint_9: 0.059648843
   ```

> **Warning** A wrong `joint_motor_direction` makes a joint push the wrong way and run into its
> end stop at full force. Test any such change with the fingers free, one hand on the power
> switch, and start with **Gravity comp**, not with a position command.

## The same from your own program

The Python helper `allegro_package` is part of `ros_ws`. This example reads the joint angles
and sends them back as the command, so the hand holds its pose:

```python
from py_node_exec import NodeExec
from allegro_package import AllegroHand

node = NodeExec(freq=5)
node.spin_thread_start()
robot = AllegroHand(hand_topic_prefix="allegroHand_0", ctrl_freq=5)

while node.ok():
    obs = robot.get_obs()               # obs["jnt_pos"] = 16 angles in rad
    robot.set_joint_cmd(obs["jnt_pos"])
    node.sleep()

node.spin_thread_finish()
```

Run it in a ROS 1 terminal (`source scripts/env_ros1.sh`).

> **Warning** `set_joint_cmd` switches the motors **on**: every joint command starts the position
> control. With this example the hand stiffens in its present pose. `robot.torque_off()` sends
> "off" again.

`terminal/script/example_motion.py` only prints the angles and is a safe first test; the
[Tools](gui:tools) page can run it for you.

## Troubleshooting

| What you see | Likely cause | What to do |
|--------------|--------------|------------|
| "The PEAK PCAN-USB adapter of the hand is not visible" | USB cable of the hand unplugged | Plug it in; `ls /dev/pcanusb*`. |
| Controller runs, but its line says "no joint_states" | The 12 V supply of the hand is off, or the cable between adapter and hand is loose | Switch the supply on, check the cable, press **Stop** then **Start**. |
| "This controller was started outside the GUI" | A hand controller already runs in a terminal (not from this GUI) | The GUI can show and command it, but only that terminal can stop it. Never start a second controller. |
| "Another program is sending joint commands" | A script in some terminal publishes on `joint_cmd` | Stop that script. Two senders make the hand jump. |
| Pose buttons are grey | The teleoperation or a lab script is in control, or the controller is not running | Stop the teleoperation, or start the controller. |
| One finger closes late or not fully | The joint is at its limit, or blocked | Look at the effort bars; open the hand. |
| The 3-D hand and the real hand disagree on one joint | That joint's zero is off | Do the zero check. |

Next: [Manus glove and teleoperation](05_MANUS_TELEOP.md)
