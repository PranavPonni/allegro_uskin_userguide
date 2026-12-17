# 6 · Collecting and looking at data

A *demonstration* is one recording of the hand doing a task. This chapter shows how to record
demonstrations on the [Home](gui:home) page, what exactly ends up on the disk, how to check
it on the [Data](gui:data) page, and how the collector scripts of the terminal method fit in.

![Home during an episode](img/home_page.png)

## What a recording is

- An **episode** is one demonstration. It is a folder named `episode0`, `episode1`, …
- A **timestep** is one sample inside an episode: one file `timestep0.pkl`, `timestep1.pkl`, …
  Each file holds the joint angles, the fingertip readings and (with the glove) the glove angles
  of that moment.
- A **dataset** is a folder that contains episodes of the same task.

```
data/my_first_task/            <- the dataset
    episode0/
        timestep0.pkl          <- one sample every 0.1 s (at 10 Hz)
        timestep1.pkl
        ...
        timestep199.pkl
        episode_video.mp4      <- camera video (optional)
        episode_video2.mp4     <- video of the second camera (optional)
        meta.json              <- written by the GUI: settings, timing, sensor zero
    episode1/
    ...
```

This is the layout `manus_datacollection.py` of the terminal method writes and the training code reads. The
GUI adds only `meta.json`.

## Three ways to drive the hand

The three buttons under the round Start button of Home choose the **mode**. The choice decides
what **Start** brings up and what is stored as the command, `hand_jnt_cmd_pos`.

| Mode | You do | Stored as the command |
|------|--------|-----------------------|
| Glove | Wear the glove; the teleoperation runs ([chapter 5](05_MANUS_TELEOP.md)) | What the teleop script sends on `joint_cmd`. The 20 glove angles are stored too. |
| Sliders | Move the sliders of the Hand page | The slider command on `joint_cmd`. |
| Direct | Move the fingers by hand, motors off or in *Gravity comp* | The measured pose itself. With the motors off there is no command. |

## Where the episodes are saved

**Save to** in the *Episode* card of Home is the folder that holds `episode0`, `episode1`, …
The name of that folder is the name of the dataset. The number beside the label counts the
episodes that are already there; new ones are numbered after them. If the path is longer than
the field, the field shows its end with `…` in front; point at the field to read the whole
path.

- Press the folder button to choose the folder. A click opens a folder, **Create** makes a new
  one inside the folder you are in, and **Save here** takes the folder you are in.
- Or type a folder into the field and press <kbd>Enter</kbd>. A name that does not start with
  `/` or `~`, for example `my_first_task` or `tasks/newbolt`, is taken inside the present data
  folder.
- A folder name may contain letters, digits and `_ . + -`.
- The folder is created with the first episode.

The data folder is `data/` in this folder until you choose another place. Any folder you may
write to is possible, for example one on a second disk. The GUI refuses the folders of the
operating system, `/tmp` (it is emptied when the PC restarts), your home folder itself, a single
`episodeN` folder, and the program folders of this GUI. Practice mode saves only inside
`data/_simulation/datasets`. The choice is remembered in `config/gui_settings.yaml`, and the
[Data](gui:data) page lists the new place by itself.

## Before you record

Press the round **Start** button of Home unless it says **Stop · Running**. The GUI then checks
everything for you. While something is not right, a mark for it appears under the Arm button: a
red mark blocks the recording, an amber mark is a warning, and the sentence above the marks
says what is wrong. Hold the mouse over a mark to read its check. No marks means that
everything is fine. These are the checks:

- [ ] The hand controller runs ("Hand joint states are arriving").
- [ ] All four sensors deliver valid data ("thumb sensor: 30 taxels, data valid", …).
- [ ] Glove mode: the teleoperation runs ("Joint commands are arriving on joint_cmd" and
      "Manus glove angles are arriving").
- [ ] Slider mode: the joint control of the Hand page is on.
- [ ] Direct teaching: you pressed **Motors OFF** or **Gravity comp** on the Hand page.
- [ ] The cameras are open, if you want video.
- [ ] More than 2 GB of free disk space.

The switch **All sensors** decides whether a dead sensor blocks the recording
(on, the default) or only warns (off). With it off, a dead sensor is stored as `None`.

## Record, step by step

Everything is in the *Episode* card of Home.

1. **Choose the folder** under **Save to** (see above).
2. **Set the length.** *Steps* (`MAX_TIMESTEP`, default 200) and *Rate Hz* (`CTRL_FREQ`,
   default 10) give the length: 200 steps at 10 Hz are 20 s. The lab's older sets use 100 to 400
   timesteps at 10 Hz. Every change is saved by itself.
3. **Open the cameras** if you want video (cards *Camera* and *Camera 2*, button **Open**).
   Start does this for you while the switch *Video* is on. Aim the cameras at the hand. To work
   with one camera only, switch *Camera 2* off. The lists show the product name of each camera:
   check after a reboot that each card still has the right one, because Linux may number them
   differently.
4. **Arm.** Keep the fingertips free and press **Arm** (or the <kbd>A</kbd> key). The GUI
   averages the sensor readings for half a second and stores them as the **tactile zero**. From
   now on every stored fingertip value is "reading minus zero". Arming also opens the camera if
   it is not open yet.
5. **Record.** Bring the hand and the object to the start position. Press <kbd>S</kbd> or
   **Record**. The big number counts the timesteps.
6. **Do the task.**
7. **End.**
   - <kbd>Y</kbd> or **Keep** — the task worked. The episode is kept as it is now.
   - <kbd>N</kbd> or **Discard** — it went wrong. The episode folder is deleted.
   - Do nothing — when the last timestep is reached the episode is kept automatically.
8. Repeat from step 5. Episodes are numbered by themselves.

Between episodes:

- **Zero** takes a new tactile zero. Do this when the maps of the free
  fingertips are no longer dark, for example after a temperature change or after a magnet came
  close. Fingertips free!
- **Undo last** moves the newest kept episode into the folder `.trash` inside
  the dataset. Nothing is deleted; you can move it back by hand.
- **Disarm** when you are done.

The keys <kbd>A</kbd>, <kbd>S</kbd>, <kbd>Y</kbd>, <kbd>N</kbd> work while the Home page is in front. If you
want them to work in every window, as in the terminal script, switch on *S / Y / N work in every
window* under [Settings](gui:settings). Then they also fire while you type in another program.

> **Important** An episode stops by itself and is **deleted** when the data stops making sense:
> the hand controller stops sending joint states, or (glove and slider mode) no fresh command
> arrived for 0.5 s. The page tells you why. This is on purpose. A file without a real command
> is worse than no file.

## What one timestep file holds

Each `timestepK.pkl` is a Python dictionary, written with `pickle`.

| Key | Type | Meaning |
|-----|------|---------|
| `tactile_thumb_tip`, `tactile_index_tip`, `tactile_middle_tip`, `tactile_ring_tip` | integer array (30, 3), or `None` | Fingertip reading **minus the tactile zero**. 30 taxels; columns X, Y (shear) and Z (pressure). `None` when that sensor gave no valid data. |
| `hand_jnt_pos` | float array (16,) | Measured joint angles in rad. Order: index 0–3, middle 4–7, ring 8–11, thumb 12–15. |
| `hand_jnt_vel` | float array (16,) | Joint velocities in rad/s. |
| `hand_jnt_trq` | float array (16,) | The effort the controller reports per joint. |
| `hand_jnt_cmd_pos` | float array (16,) | The commanded joint angles (see the three modes above). |
| `hand_jnt_cmd_pos_source` | text | `external_topic:/allegroHand_0/joint_cmd` or `direct_teaching_measured_pose`. |
| `hand_jnt_cmd_pos_external_age_s` | float or `None` | How old the command was when the sample was taken. |
| `timestamp` | float | Unix time of the sample. |
| `manus_received` | `True` / `False` | Glove mode only: was fresh glove data there? |
| `manus_jnt_pos` | float array (20,) or `None` | The 20 glove angles in degrees, in the order of `manus_jnt_names`. |
| `manus_jnt_names` | list of 20 names | `ThumbMCPSpread`, `ThumbMCPStretch`, … `PinkyDIPStretch`. |
| `manus_ergonomics_<name>` | float | The same angles once more, one key per name. |
| `manus_ergonomics_count`, `manus_glove_id`, `manus_side` | | Details of the glove message. |

`meta.json` (GUI recordings only) holds the settings of the episode, the real timing
(`period_mean_s`, `period_max_s`, `overruns`), the tactile zero that was subtracted
(`tactile_offset`), how many timesteps had no glove or sensor data, and whether it was recorded
in practice mode (`"simulation": true`).

The video `episode_video.mp4` is 640 × 480, codec `mp4v`. The GUI writes exactly
20 frames for every second of real time, so the video is as long as the episode. It has its own
clock: at 10 Hz there are two video frames per timestep.

The second camera is written the same way to `episode_video2.mp4`. `meta.json` says which camera
made which file (`video` and `video2`). The learning tools (`hu convert`, the Learn page) read `episode_video.mp4` only; the second video is kept but
not used for training.

The terminal collector writes every frame the camera delivers and labels the file "20 fps". With a
camera that delivers 30 pictures per second its videos therefore play slower than the episode
really was (the existing set `bigbolt` has 100 timesteps but about 290 frames per episode).
The Data page shows the right frame for each timestep in both cases.

## Looking at the data

Open [Data](gui:data). On the left choose the **data folder**, the **dataset** and
the **episode**. After a recording, **View** next to the episode in the **Session** list of Home
takes you straight there.

![The Data page replaying an episode](img/data_explorer.png)

- **Time line.** Drag the slider or press <kbd>Space</kbd> to play. <kbd>←</kbd> <kbd>→</kbd>
  step one timestep, with <kbd>Shift</kbd> ten. <kbd>[</kbd> and <kbd>]</kbd> change the episode.
  A click in any chart jumps to that moment.
- **Camera.** The video frame that belongs to the timestep, from both cameras if two recorded.
- **Hand.** The measured pose in 3-D. With *Command* switched on, the commanded pose is
  drawn as an amber outline where it differs.
- **Fingertips.** The four sensor maps. *Upright / XELA* switches the orientation of the
  map, *Scale* the colour range, *Relative* shows the change since the first timestep.
- **Joints.** Angle, angle with command, velocity or torque over time, for all fingers or one.
- **Touch.** The strongest taxel, or the sum of Z (press), X or Y (shear) per finger.
- **Glove.** The glove angles over time (glove recordings only).
- **Format check.** Can the training code use this episode? A list of checks: every file readable, no gaps in
  the numbering, the four hand arrays have 16 values, each sensor has 30 × 3 values in every
  timestep, glove data present, the command really changes, the video can be decoded.
- **Timestep file.** The keys of the file. **Open timestep K** shows the numbers,
  like `data_inspect.py`.
- **Check all** (next to *Episodes*) checks a whole dataset: how many episodes, how long, which
  ones have a video, which ones have gaps.

Folders named under `extra_data_roots` in `config/system.yaml` are listed too, as **read-only**:
you can look at older recordings there, the GUI cannot change them. In your own recordings the button **Remove** moves an
episode into `.trash`. After you chose another folder under **Save to**, the list shows that
place first and keeps `data/` of this folder as "GUI data folder".

## Reading an episode in your own program

```python
import glob, os, pickle
import numpy as np

episode = os.path.expanduser("~/allegro_uskin_userguide/data/my_first_task/episode0")
files = sorted(glob.glob(os.path.join(episode, "timestep*.pkl")),
               key=lambda p: int(os.path.basename(p)[len("timestep"):-len(".pkl")]))
steps = [pickle.load(open(p, "rb")) for p in files]

pos = np.stack([s["hand_jnt_pos"] for s in steps])        # (T, 16) measured angles
cmd = np.stack([s["hand_jnt_cmd_pos"] for s in steps])    # (T, 16) commanded angles
thumb = np.stack([s["tactile_thumb_tip"] for s in steps]) # (T, 30, 3), if no sample is None
print(len(steps), "timesteps", pos.shape, cmd.shape, thumb.shape)
```

Sort the files by their number, as above. A plain alphabetical sort puts `timestep10` before
`timestep2`.

## The terminal collectors

The three original scripts are in `terminal/script/`. Run them from a terminal, or from the
[Tools](gui:tools) page, card *Lab scripts*. They listen to the keyboard in
**every** window: <kbd>s</kbd> start, <kbd>y</kbd> keep, <kbd>n</kbd> discard (deletes the
episode), <kbd>q</kbd> quit while idle.

| Script | For | Rate and length | Sensors | Video |
|--------|-----|-----------------|---------|-------|
| `manus_datacollection.py` | Glove teleoperation. `manusallegro.py` must run. | 10 Hz, 200 timesteps | all four | yes, plus a beep while recording |
| `direct_teaching_datacollection.py` | Direct teaching of thumb + middle. It switches the motors off itself. | 15 Hz, 100 timesteps | thumb, middle | no |
| `leader_datacollection.py` | The leader device (separate hardware). Needs the package `allegro_leader`, which is not part of this folder. | 15 Hz, 200 timesteps | two fingers | yes |

```bash
source /opt/ros/foxy/setup.bash
source ~/allegro_uskin_userguide/ros_ws/devel/setup.bash
cd ~/allegro_uskin_userguide/terminal/script
python3 manus_datacollection.py
```

(The glove collector needs both ROS versions in one terminal; the other two need only
`source scripts/env_ros1.sh`.)

Started from this folder, the scripts write to `data/terminal/manus`,
`data/terminal/direct_teaching` and `data/terminal/leader`, so that practising never mixes
episodes into other datasets. To record somewhere else, set `USKIN_DATA_DIR`:

```bash
USKIN_DATA_DIR=~/my_recordings/newbolt python3 manus_datacollection.py
```

The direct-teaching script also has options: `--data-dir`, `--frequency`, `--max-timestep`,
`--torque-bias`, `--command-source measured|external`. See `python3
direct_teaching_datacollection.py --help`.

## GUI recorder and terminal collectors compared

| | GUI recorder | `manus_datacollection.py` | `direct_teaching_datacollection.py` |
|---|--------------|-------------------------------|------------------------------------------|
| Layout `episodeN/timestepK.pkl` | yes | yes | yes |
| `hand_jnt_cmd_pos` | the real command from `joint_cmd` (or the measured pose in direct teaching) | **always the pose at the start of the script** — it never reads `joint_cmd` | the measured pose |
| `hand_jnt_trq` | the measured effort | the measured effort | a fixed closing-torque label (0.08 on the bending joints of thumb and middle); the measurement is in `hand_jnt_trq_measured` |
| Extra keys | `hand_jnt_cmd_pos_source`, `hand_jnt_cmd_pos_external_age_s`, `timestamp` | none | the same three, plus `hand_jnt_cmd_pos_controller_last` and a block `teaching_…` for the eight thumb and middle joints |
| Tactile zero | 0.5 s average when arming | one reading at the start of the script | one reading at the start of the script |
| Video | exactly 20 frames per second of real time | every camera frame, labelled 20 fps | none |
| Discarded episode | deleted | deleted | deleted |
| Stale command | episode stops and is deleted | not noticed | sample is skipped (external mode) |

Two consequences:

- For glove demonstrations the GUI recorder stores what the terminal collector stores, with a command
  that is real. The Data page marks old episodes whose command never changes
  ([Known issues](08_KNOWN_ISSUES.md)).
- For a thumb + middle direct-teaching set in exactly the layout of the older sets, use
  `direct_teaching_datacollection.py`. The GUI's direct-teaching mode stores the measured effort
  in `hand_jnt_trq` and has no `teaching_…` block.

Before you train on a new dataset, ask which collector the existing datasets of that task came
from, and use the same one.

## Troubleshooting

| What you see | Likely cause | What to do |
|--------------|--------------|------------|
| **Arm** is grey | The system is not running, or a mark under the button is red | Press the round **Start** button; then fix what the sentence under the Arm button says. |
| "thumb sensor: no data" | That tactile publisher is not running, or the CAN interface is down | [Sensors](gui:sensors) page; [chapter 3](03_SENSORS.md). |
| "… taxels instead of 30 (wrong model in the .ini?)" | The sensor file says `model = uSPa44` | Correct the model on the Sensors page ([chapter 3](03_SENSORS.md)). |
| "No fresh command on joint_cmd" | Glove mode: the teleoperation is not running. Slider mode: joint control is off | Start it, or choose the mode *Direct*. |
| "episodeN FAILED and was deleted: the command … is stale" | The teleoperation or the sliders stopped during the episode | Start them again, record again. |
| "N timesteps had no glove data" | The glove dropped out for a moment | Check the glove (battery, distance to the dongle). |
| "Camera is not open", "Camera 2 is not open" | No camera opened, or another program holds it | Open it in the *Camera* card; choose the other `/dev/video` device; close other camera programs. |
| The fingertip maps are not dark while nothing touches the fingertips | The tactile zero is old | **Zero** (card *Tactile*, or between episodes in the *Episode* card). |
| Keys <kbd>S</kbd> <kbd>Y</kbd> <kbd>N</kbd> do nothing | The Home page is not in front, or the cursor is in a text field | Click on the page background. |

Next: [The terminal method](07_TERMINAL_METHOD.md)
