# 2 · Quick start

Two parts. First you learn the whole procedure in **practice mode**, where nothing can break.
Then you do the same on the **real** hand.

## Part A — your first hour, in practice mode

### A1. Start

```bash
cd ~/allegro_uskin_userguide
./start_gui.sh --sim
```

A window opens. The amber **SIM** tag beside the name says that this is practice mode. The
terminal you started it from stays busy; leave it open.

What you see on every page:

- **The menu.** [Home](gui:home) is the console for everyday work. **Setup**, **Control** and
  **System** hold two pages each; a small tab strip under the menu switches between the two.
  [Data](gui:data) replays what you recorded, and [Learn](gui:learn) trains a policy on it
  ([chapter 10](10_LEARNING.md)).
  **Data** shows your recordings. The **?** button opens this guide.
- **Status dots:** Hand, Sensors, Glove. A green dot means the data is really arriving. While
  something commands the hand, the bar also says who, for example "Glove drives".
- **Top right:** the red **E-STOP** button. The <kbd>Esc</kbd> key does the same.
- **Terminal:** most cards end with this line. Click it to see the commands that do the same
  thing by hand.

### A2. Start-up: bring the system up, step by step

On [Home](gui:home) the round **Start** button does this whole section with one click. Do it by
hand once, so that you know what Start does and where to look when a part does not come up.

Open [Setup → Start-up](gui:mission). The list **Steps** is the terminal procedure of the lab,
in order. **More** under a step shows what the step is for and its commands. Work from the top:

1. **Power and cables** and **Software is built** are already green.
2. **Bring the CAN bus up** → press *Bring up*. On the real PC this asks for the administrator
   password; in practice mode it just switches four pretend interfaces on.
3. **Sensor configuration files** → *Sensors* opens the Sensors page. Do this once now (step A3).
4. **ROS master**, **Hand controller**, **Tactile publishers** → press *Start* on each
   (*Start all* for the publishers), or press **Start core** at the top of the list, which does
   all three in the right order.

Watch the **System map**: a block lights up, and the line to it moves, when its data is really
flowing.

![The Start-up page](img/mission_control.png)

### A3. Sensors: configure one sensor and see the proof

Open [Setup → Sensors](gui:sensors) and, in the card **Configuration**, press **Configure** in
the *thumb* row.
(If the thumb publisher is running, the wizard tells you to stop it first: `xela_conf` and the
publisher cannot use the CAN channel at the same time.)

1. Press **Start the scan**. The tool looks for a sensor on the channel for a few seconds.
2. A sensor answers, and the tool asks **Save:**. Press **y — save: rewrite the file**.
3. The last step, **Proof**, shows the file **before** and **now**, with the new "written" time.

That new time is the whole point: the tool only offers to save when a sensor really answered. A
freshly rewritten file means the sensor is alive. [Chapter 3](03_SENSORS.md) explains it in
detail.

Now try the failure: under the thumb map in the card **Live fingertips** press **Unplug** (this
button exists only in practice mode), run the wizard again, and see what "no sensor answered"
looks like. The file is not touched. Press **Plug in** afterwards.

![The last screen of the sensor wizard: the file was rewritten](img/sensor_wizard_done.png)

### A4. Sensors: zero and touch test

1. In the card **Publishers** press **Start all** (if the publishers are not running yet).
2. In the card **Live fingertips** press **Zero** while nothing touches the fingertips.
3. Press **Touch test**. The GUI asks for one fingertip after the other. In practice mode use
   the **Press** button under the map; on the real hand you press the fingertip itself.
   The test passes when the right map lights up and the others stay quiet.

### A5. Hand: move it

Open [Control → Hand](gui:hand).

1. Press **Home**, then **Ready**, then **Grasp 3**. The 3-D hand moves. The amber outline shows
   where the hand was told to go, the solid hand where it really is.
2. Press **Motors OFF**. The fingers go limp.
3. Switch **Joint control** on. The hand holds its present pose. Drag one slider: only
   that joint moves, never faster than the speed limit.
4. Press <kbd>Esc</kbd>. This is the E-STOP: the sliders are released and the motors are off.
5. Press **Read** in the card **Zero check** to see how the check of the joint zeros looks.

### A6. Glove: drive the hand with the glove

Open [Control → Glove](gui:teleop).

1. In the card **Chain** press **Start publisher + bridge**. Wait until both boxes show a green
   dot.
2. In the card **Teleoperation** press **Start** and confirm. The hand first goes to the straight
   home pose.
3. In the card **Practice glove**, choose *fist*, *open*, *pinch*, or *manual* and move the curl
   sliders. The hand follows. On the real system your own hand does this.
4. Press **Stop**. The hand opens again.

### A7. Home: collect two episodes

Open [Home](gui:home). On the left are the **System** card with the round Start button and the
**Episode** card. In the middle are the live hand and the four fingertip maps. On the right are
the camera and the list of the episodes of this session.

1. In the *System* card choose the mode **Glove**.
2. In the *Episode* card, **Save to** is the folder the episodes go into. Press the folder
   button beside it, type a name such as `my_first_task` under the list, press **Create**, then
   **Save here**. (You can also type a folder into the field and press <kbd>Enter</kbd>.)
3. Look at the round button. If it does not say **Stop · Running**, press it. It starts whatever
   is missing; in glove mode that includes the teleoperation and the camera.
4. Keep the fingertips free and press **Arm** (or the <kbd>A</kbd> key). This stores the tactile
   zero.
5. Press **Record** (or <kbd>S</kbd>) to start an episode. Move the glove. Press <kbd>Y</kbd> to
   keep it, or <kbd>N</kbd> to throw it away. If you do nothing, the episode ends by itself at
   the number of **Steps** and is kept.
6. Record a second one.

![Home while an episode is recorded](img/home_page.png)

### A8. Data: look at them

Press **View** next to an episode in the **Session** list (or open [Data](gui:data)).

- Press <kbd>Space</kbd> to play. <kbd>←</kbd> <kbd>→</kbd> step one timestep.
- The video, the 3-D hand, the four fingertip maps and all curves move together.
- The card **Format check** tells you whether the training code can use the episode.

### A9. Shut down

Open [System → Settings](gui:settings) and press **Quit the GUI**, or press <kbd>Ctrl</kbd>+<kbd>C</kbd> in
the terminal. Both switch the motors off, stop every program in the right order, and end the GUI.

> **Important** Closing the window does **not** stop anything. The programs keep running until you
> quit. Start `./start_gui.sh --sim` again and the window comes back.

## Part B — your first real session

Do this with someone who knows the hand the first time.

### B1. Before you start the software

- [ ] The hand is mounted firmly and nothing is within reach of the fingers.
- [ ] The USB cable of the hand (PEAK adapter) is plugged in.
- [ ] The four sensor adapters (esd CAN-USB/2) are plugged in.
- [ ] For the glove: the Manus dongle is plugged in, the glove is charged and switched on.
- [ ] The 12 V power supply of the hand is switched **on**.
- [ ] You know where the power switch of the hand is.

### B2. Check the PC

```bash
cd ~/allegro_uskin_userguide
./scripts/check_system.sh
```

Every line should say `OK`. "CAN … DOWN" is normal after a reboot; you fix it in the next step.

### B3. Start the GUI and follow the Start-up page

```bash
./start_gui.sh
```

The tag beside the name is now a red **LIVE**: this is the real hardware. Work down the steps of
the Start-up page exactly as in Part A. The differences from practice mode:

| Step | What is different on the real system |
|------|--------------------------------------|
| Bring the CAN bus up | Asks for the administrator password of the PC. |
| Sensor configuration | Rewrites the real files in `/etc/xela`. Needed after a sensor or its adapter was re-plugged or replaced, and whenever a fingertip gives no data. If all four files are valid and the sensors give data, you can skip it. |
| Hand controller | Asks you to confirm. The controller starts with the **motors off**; the first pose button switches them on. |
| Touch test | Press each real fingertip with your finger. |
| Joint control on | Asks you to confirm, because the motors switch on and hold the present pose. |
| Teleoperation | Hold your gloved hand open and flat when you press Start. The hand goes to the straight home pose first. |

Once you know the procedure, the round **Start** button on [Home](gui:home) does it in one go. On the
real hand it asks for the administrator password if the CAN bus is down, then asks you once to
confirm and tells you what the hand is going to do. It does not configure the sensors (step 3 of
the list): do that on the Sensors page whenever a fingertip gives no data.

### B4. The first movements

1. On the [Hand](gui:hand) page (menu **Control**) press **Home**. Watch the real hand, not the
   screen.
2. Press **Ready**, then **Home** again, then **Motors OFF**.
3. Do the **zero check** once: motors off, straighten the fingers by hand, press **Read**.
   [Chapter 4](04_HAND.md#the-zero-check) explains what the numbers mean.

### B5. When you are done

1. **Motors OFF** (or E-STOP).
2. System → Settings → **Quit the GUI**.
3. Switch the power supply of the hand off.
4. Switch the glove off and put it on its charger.

## If something does not work

| What you see | Look here |
|--------------|-----------|
| A step stays grey or turns red | Press **Log** next to it and read the last lines; then [Known issues](08_KNOWN_ISSUES.md). |
| "TCP port … is already in use" | System → [Tools](gui:tools) → Ports → *Who is using it?* |
| The GUI says another program is sending joint commands | A script is still running in some terminal. Stop it there. |
| The window is gone | Run the same start command again. It re-opens the window of the running GUI. |
| Nothing reacts | `./stop_all.sh` in a second terminal, then start again. |

Next: [Sensors](03_SENSORS.md)
