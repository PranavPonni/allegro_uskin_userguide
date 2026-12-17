# 3 · The fingertip sensors

Everything about the four uSkin sensors: bringing the CAN bus up, configuring ("calibrating") a
sensor with `xela_conf`, starting the publishers, zeroing, and checking that each sensor works.

All of it is on the [Sensors](gui:sensors) page (menu **Setup**), one card for each part. Each section below
shows the GUI way first and the terminal way second.

## What "calibrating a sensor" means

People in the lab say "calibrate the sensor" for three different things. Keep them apart:

| Name | What happens | How often |
|------|--------------|-----------|
| **Bring the CAN bus up** | The four Linux CAN interfaces are switched on at 1 Mbit/s. | After every boot and every re-plug. |
| **Configure the sensor** (`xela_conf`) | A tool scans one CAN interface. If a sensor answers, it writes that sensor's file in `/etc/xela`. **The rewritten file is the proof that the sensor works.** | After a sensor or adapter was replaced or re-plugged, and whenever a fingertip gives no data. |
| **Zero the sensor** | The present reading of every taxel is stored as "nothing is touching". | Every session, and again before recording. |

There is no force calibration. The sensors report raw counts, not newtons.

## CAN bus — bring it up

**In the GUI.** In the card **CAN bus** press **Bring up**. A dialog shows the exact commands and asks for the
administrator password of the PC (changing a network interface needs it). The four tiles get a
green dot and show `UP`, `1 Mbit/s` and the number of frames that arrive per second.

- A healthy CAN interface is in the state `ERROR-ACTIVE`. The name is misleading: it is the
  normal state. A tile names the state only when it is a different one; hold the mouse over a
  tile to see it.
- `BUS-OFF` or a growing error count means the interface has given up. Stop the tactile
  publishers and press **Reset** (down, set the bit rate again, up).
- **Take down** switches the interfaces off. You rarely need it.

**In a terminal.**

```bash
cd ~/allegro_uskin_userguide
./scripts/can_up.sh
```

which runs, for each of `can0` … `can3`, the two lines of the lab manual:

```bash
sudo ip link set dev can0 type can bitrate 1000000 restart-ms 100
sudo ip link set dev can0 up
```

Check the result:

```bash
ip -br link show type can          # all four must say UP
ip -details link show can0         # shows the bit rate and the state
```

> **Important** The bit rate can only be set while the interface is **down**. If an interface is
> already up, the first line fails with "Device or resource busy". That is harmless when the bit
> rate is already right. `can_up.sh` and the GUI check this for you.

## Sensor configuration (`xela_conf`)

### Why the rewritten file is the proof

`xela_conf` is XELA's own configuration tool. It asks every possible controller ID on one CAN
interface "is anybody there?". This takes about 13 seconds.

- **A sensor answers** → the tool lists it and asks `Save:`. If you answer `y`, it **writes the
  file** (`[CAN]` section with the interface, `[sensor]` section with the controller ID).
- **Nobody answers** → there is no question, and the file is **not touched**.

So the file can only get a new "written" time when a real sensor answered a moment ago. That is
how the lab makes sure a sensor is actually working: *run `xela_conf`, answer `y`, see that the
file in `/etc/xela` was rewritten.* A file that still carries an old date after the run means the
sensor did not answer.

### In the GUI — the sensor wizard

The table in the card **Configuration** shows, for each finger, the file, when it was
last written, its CAN interface and its controller ID, and whether the file is valid. Press
**Configure** in the row of the finger. The wizard has four steps, named at its top.

**Prepare.** The wizard checks that the CAN interface is up and that the tactile publisher of
this finger is stopped (the tool and the publisher cannot share the interface). On the right you
see the present file and its "written" time. A copy of the file is saved before anything changes.

**Scan.** Press **Start the scan**. The live output of the tool is shown below.

**Save.** When a sensor answered, the wizard shows what was found and two big buttons:
**y — save: rewrite the file** and **n — do not save**. This is the tool's own `Save:` question.

![The wizard when the tool asks "Save:"](img/sensor_wizard_prompt.png)

**Proof.** The last screen puts the old and the new file side by side with both
"written" times. A green tick and "The file was rewritten — the … sensor is alive" is the proof.
From here you can start the publisher of this finger directly.

![The wizard after the file was rewritten](img/sensor_wizard_done.png)

Two details the wizard takes care of, which you otherwise do by hand:

- **The model line.** `xela_conf` does not know the curved fingertip. It writes
  `model = uSPa44`. The fingertips are the model `uSCu` (30 taxels), so after saving the wizard
  changes that line to `model = uSCu` and tells you so. With the wrong model the sensor delivers
  16 taxels instead of 30.
- **The channel line.** If you scan on one interface but the sensor will later live on another
  (see "one adapter at a time" below), the wizard writes the interface you chose under
  *Channel written into the file*.

Other controls:

| Control | Use |
|---------|-----|
| *CAN channel to scan* | Normally the finger's own interface. Change it to look for a sensor on another interface. |
| *Channel written into the file* | The interface the publisher will use later. Normally the same. |
| *Detect only — do not write the file* | Only answers "is a sensor there?". Nothing is written, so this is **not** the proof. |
| **File** | Shows the file and checks its `channel` and `model` lines. *Fix channel / model lines* repairs just those two lines. |
| **Backups** | Every earlier version of the file, with a *Restore* button, and the lab's reference copy. |

### In a terminal

Stop the tactile publisher of that finger first. Then, for the thumb on `can0`:

```bash
cd ~/allegro_uskin_userguide/ros_ws/src/xela_package/xela_suite_linux
ls -l --time-style=long-iso /etc/xela/thumb.ini        # note the time BEFORE
./xela_conf -d socketcan -c can0 -f /etc/xela/thumb.ini
```

The tool prints something like this:

```text
Connecting to socketcan via can0
Status: Running    Can take a while
We found 1 sensor
Sensor 1
    Model: uSPa44 (XR2244)
    ID: 0
    Size: 4x4
If all sensor data is correct, please enter y and press Enter to save the configuration. Save:
```

Type `y` and press Enter. Then check the proof and correct the model line:

```bash
ls -l --time-style=long-iso /etc/xela/thumb.ini        # the time must be NEW
cat /etc/xela/thumb.ini
sed -i 's/^model = .*/model = uSCu/' /etc/xela/thumb.ini
```

For the other fingers use `-c can1 -f /etc/xela/index.ini`, `-c can2 -f /etc/xela/middle.ini`,
`-c can3 -f /etc/xela/ring.ini`.

The lab manual only says `./xela_conf`. Without arguments the tool scans `can0` and writes
`/etc/xela/xServ.ini`, which you would then have to rename and edit. Giving `-c` and `-f` saves
that work.

### One adapter at a time

The tool's own log shows how the four files were made the last time: every sensor was scanned on
`can0`, one after the other, and the `channel` line was corrected afterwards. That is the routine
to use when you do not know which adapter belongs to which finger:

1. Unplug the sensor adapters. Plug in only the one of the finger you want to configure. It
   becomes `can0`.
2. Bring `can0` up.
3. In the wizard choose the finger, *CAN channel to scan* = `can0`, *Channel written into the
   file* = the finger's own interface (for example `can2` for the middle finger).
4. Scan, answer `y`.
5. Repeat for the next finger. At the end plug all four in, bring the CAN bus up, and do the
   **touch test** to confirm that every file points at the right finger.

### The sensor file

This is `/etc/xela/thumb.ini` (the "SAMPLE .ini file" of the lab manual):

```ini
[CAN]
bustype = socketcan
channel = can0
[viz]
max_offset = 100
max_size = 100
grid = on
origins = off
arrows = off
transparency = off
[debug]
sens_print = full
[sensor]
num_brd = 1
ctr_ver = 3
ctrl_id = 0
model = uSCu
channel = 0
```

| Line | Meaning |
|------|---------|
| `[CAN] channel = can0` | The Linux CAN interface this sensor is on. Must match the finger: thumb `can0`, index `can1`, middle `can2`, ring `can3`. |
| `[viz] …` | Display options of XELA's viewer `xela_viz`. |
| `[sensor] ctrl_id = 0` | The controller ID the tool found on the bus. It belongs to the sensor board and changes when a sensor is replaced. |
| `[sensor] model = uSCu` | The curved 30-taxel fingertip. `xela_conf` writes `uSPa44` here; it must be corrected. |
| `[sensor] channel = 0` | The sensor's port on its controller board. Not the CAN interface. Leave it. |

### When no sensor answers

The wizard says **"No sensor answered — the file was NOT rewritten"**. Work through this list:

1. Is the flat cable of the fingertip seated at both ends? Is the adapter plugged in?
2. Is the interface up and healthy (card **CAN bus**)? Press **Reset** if it shows `BUS-OFF`.
3. Is it the right interface? Try the others under *CAN channel to scan*.
4. Is another program using the interface? Stop the tactile publisher, and any `xela_server`
   that was started in a terminal.

If the tool prints **"Unable to use CAN bus"**, it could not even open the interface: it is down,
it does not exist, or another program holds it. Points 2 and 4 apply.

## Tactile publishers

**In the GUI.** In the card **Publishers** press **Start all**. The four publishers start 3 seconds apart.
Each row gets a green dot when its topic delivers valid data at about 100 Hz. **Log** shows the output
of one publisher.

One publisher is two programs: `xela_server` (reads the sensor from CAN, serves it on a TCP port)
and `xela_service` (publishes the ROS topic).

**In a terminal** — all four, with the launcher:

```bash
source ~/allegro_uskin_userguide/scripts/env_ros1.sh
cd ~/allegro_uskin_userguide/terminal/launcher
python3 tactile_launch.py --config ./tactile_config/config.yaml
```

One finger only:

```bash
source ~/allegro_uskin_userguide/scripts/env_ros1.sh
roslaunch xela_server_ros tactile_publisher.launch file:=/etc/xela/thumb.ini port:=5000 ip:=localhost ns:=thumb_tip
```

Without ROS, as in the lab manual ("Starting XELA Sensor"), one terminal per line:

```bash
cd ~/allegro_uskin_userguide/ros_ws/src/xela_package/xela_suite_linux
./xela_server -f /etc/xela/thumb.ini -p 5000
./xela_server -f /etc/xela/index.ini -p 5050
./xela_server -f /etc/xela/middle.ini -p 5100
./xela_server -f /etc/xela/ring.ini -p 5150
```

Check from a second ROS 1 terminal:

```bash
source ~/allegro_uskin_userguide/scripts/env_ros1.sh
rostopic hz /thumb_tip/xServTopic          # about 100 Hz
rostopic echo -n 1 /thumb_tip/xServTopic   # one message: 30 taxels
```

> **Important** The address in `tactile_config/config.yaml` (`192.168.11.26`) was the
> address of this PC when the launcher was set up. The PC has been moved since. `xela_server` cannot open
> its port on an address the PC does not have, so the GUI and the launcher in this folder use
> `localhost` in that case and say so. See [Known issues](08_KNOWN_ISSUES.md#the-address-of-the-tactile-server).

## Live fingertips, zero and touch test

Each of the four maps shows one fingertip:

- one circle = one taxel (30 per fingertip),
- colour and size = how far the reading is from the stored zero,
- arrow = sideways force (x, y),
- the number "peak" = the strongest taxel, in counts.

**Zero** stores the present readings as "nothing touches". Do it while the fingertips are
free. It is the same offset the terminal data collector subtracts when it starts.

**Touch test.** Press the button and follow the banner: it names one finger at a time. Press that
fingertip firmly for a moment. The test passes when *that* map reacts and the others stay
quiet. If another map reacts instead, the banner tells you which two fingers are swapped —
their adapters or their files are exchanged.

![Live fingertip maps during the touch test](img/sensors_live.png)

The other controls: **Upright** / **XELA** switch the layout of the map (fingertip up, or
 the 6 × 6 grid that `xela_server` prints), *Scale* sets how many counts give
the brightest colour, *Numbers* prints the taxel index.

The same four maps are on [Home](gui:home), so you see the touch while you record.

XELA's own viewer is still available: in the card **Publishers**, the buttons after
*xela_viz* open it for one finger. In a terminal (lab manual, "TERMINAL - DOWN"):

```bash
cd ~/allegro_uskin_userguide/ros_ws/src/xela_package/xela_suite_linux
./xela_viz -f /etc/xela/thumb.ini -p 5000
```

## Resting data (taxel health)

Press **Record** with the fingertips untouched. After 5 seconds you get, for each finger:

| Column | Meaning | Good |
|--------|---------|------|
| Samples | How many readings arrived, and the rate | about 100 Hz |
| Mean raw x, y, z | The resting level | roughly 30 000 – 40 000 |
| Noise σ | How much an untouched taxel flickers | a few counts |
| Worst taxel σ | The flicker of the noisiest taxel | close to the others |
| Drift | How far the level moved during the recording | small |
| Dead taxels | Taxels that read 0 or do not change at all | none |
| Noisy taxels | Taxels that flicker far more than the others | none |

The raw data is saved as `data/calibration/resting_<time>.npz` (one array per finger, samples ×
30 × 3). Do this once when you take over the set-up, and again when a sensor behaves strangely.
A dead taxel means a damaged sensor or cable.

## Troubleshooting

| What you see | Likely cause | What to do |
|--------------|--------------|------------|
| No CAN tiles at all | The esd adapters are not plugged in | `lsusb -d 0ab4:` must list four devices. |
| A tile says `DOWN` | Normal after boot or re-plug | **Bring up**. |
| A tile says `BUS-OFF`, or errors grow | Wrong bit rate, loose cable, or sensor without power | Stop the publishers, **Reset**, check the cable. |
| Publisher starts, then stops; log says the address cannot be assigned or the port is in use | An old `xela_server` still holds the port, or the server address is wrong | System → [Tools](gui:tools) → Ports → *Who is using it?* → *End process*. |
| A map says "no data" | Publisher not running, or the sensor does not answer | Start it; if it runs, do the sensor configuration for that finger. |
| Row says "16 taxels instead of 30" | `model = uSPa44` in the file | **File** → *Fix channel / model lines*, restart the publisher. |
| The wrong map reacts in the touch test | Two adapters or two files are swapped | Swap the adapters, or reconfigure both fingers. |
| All values of one finger are 0 or 1 | The sensor is not answering | Check its cable, then run the sensor configuration. |
| `xela_conf` says "Unable to use CAN bus" | Interface down, or in use | Bring the CAN bus up; stop the publisher of that finger. |

Next: [Hand](04_HAND.md)
