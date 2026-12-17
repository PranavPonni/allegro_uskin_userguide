# 10 · Learning: from episodes to a policy

A **policy** is a neural network that looks at the hand — joint angles, fingertip sensors, camera
— several times a second and decides where the 16 joints go next. It learns this from the
episodes you recorded. The [Learn](gui:learn) page makes a policy out of your episodes and lets
it drive the hand.

This chapter is the manual of that page. The course that goes with it lies beside this folder:
`~/hu_env/README.md`, then `~/hu_env/docs/1_FIRST_POLICY.md` (twenty minutes on the practice hand;
do it first), `2_REAL_TASK.md` (a task on the real hand) and `3_REFERENCE.md`.

![The Learn page](img/learn_page.png)

## What you need

- **Recorded episodes** ([Data collection](06_DATA_COLLECTION.md)). Fifteen are enough to try the
  page on the practice hand; a real task needs 50 or more.
- **The training environment** of `~/hu_env`. If it has not been built on this PC, the page says
  so and names the command that builds it (`~/hu_env/learning/setup_env.sh`, once, about ten
  minutes).
- For the third card, **the running system**: [Home](gui:home), **Start**.

## The page

Three cards, used from left to right, and below them the **Output** of the running step.

| Card | You choose | Button | You get |
|------|------------|--------|---------|
| **01 Data set** | a recorded folder and the task as a sentence | **Convert** | a data set in `~/hu_env/datasets/` |
| **02 Train** | the data set, the policy type, the number of steps | **Train** | a run in `~/hu_env/runs/` |
| **03 Policy** | a run | **Evaluate**, **Dry run**, **Run** | the error of the policy; the policy on the hand |

Two words: a *recorded folder* is what chapter 6 calls a dataset — a folder of episodes, as the
recorder wrote them. A *data set* on this page is that folder converted into the form the trainer
reads. Converting never changes your recordings.

Every button starts one command of the learning tools. The **Output** card shows what the command
prints, a bar while it works, and a line **Terminal** with the command itself — click it to see
what you would type in a terminal.

## 01 Data set

1. **Recorded**: the folders with episodes. The one the recorder saves to is chosen for you; the
   line below says where it is. Folders of practice mode are marked *practice*.
2. **Task**: one sentence that says what the hand does ("pick up the bolt and hold it").
3. **Convert**.

The converter reads and checks every timestep, cuts the still time at the start of each episode
(between **Record** and your first movement), writes the data set and compares it with your files
again. When an episode cannot be used, it stops and names it.

Under **Options**:

| Field | Meaning |
|-------|---------|
| **Name** | Name of the data set. Empty: the name of the folder. If the name exists, you are asked whether to replace it. |
| **Rate Hz** | Only for recordings that do not say their rate (the terminal collectors). The options open by themselves for such a folder. |
| **Camera**, **Tactile** | Switch off to leave the pictures or the fingertip readings out. |
| **Cut still start** | Switch off only when waiting is part of the task. |
| **Touch in state** | Adds the mean reading of each fingertip to the joint state. This is how SmolVLA gets a sense of touch. |
| **Skip bad episodes** | Leave unusable episodes out instead of stopping. |

## 02 Train

1. **Data set**: the line below says what it contains. The bin deletes it (your recordings stay).
2. **Policy**:

   | | Choose it when |
   |---|---|
   | **ACT** | First. It trains fastest (35 to 45 minutes for a real task) and is the easiest to get working. |
   | **Diffusion** | The task can be done in several ways, or ACT moves "between" two ways. 1½ to 3 hours. |
   | **SmolVLA** | You have few episodes, or want one model for several tasks told apart by the sentence. Needs the camera. ¾ to 1½ hours. |

   A type that does not fit the data set is greyed out; point at it to read why.
3. **Steps**: empty means the usual length, the grey number. For the fifteen-episode exercise
   type `3000` (about four minutes).
4. **Train**.

Under **Options**: **Batch** (examples per step; make it smaller if the graphics memory runs
out), **Name** (of the run; empty: data set, policy, date and time) and **Vary the pictures**
(brightness, contrast and colour are varied a little; helps when the light changes).

![The Learn page during a training](img/learn_training.png)

While it trains, the line under the bar shows the step, the **loss** (the error on the episodes
the policy trains on) and the error **on set-aside episodes** (one episode in ten is never
trained on). Both should fall and then level out.

- The menu shows the progress on every page (**Learn 40 %**). Use the other pages meanwhile.
- The training belongs to the GUI, not to the browser tab: close the tab, come back later, the
  page shows the same job.
- **Stop** ends it. So does quitting the GUI. **Stop everything** on Home does not.
- A training that was stopped goes on from its last checkpoint: button **Continue** in the third
  card.

When the training ends, the policy is tested at once on the set-aside episodes.

## 03 Policy

**Run** lists the trainings, the newest first. Below it:

- the large number: the **mean error on unseen episodes**, in degrees per joint. For every
  timestep of a set-aside episode the policy was given what it would see on the hand, and its
  command was compared with the recorded one. A few degrees or less is good;
- **Evaluate** repeats that test, **Plots** shows recorded and predicted commands for all 16
  joints;
- **Continue** (a run that is not finished) or **Train longer** (a finished one);
- the bin deletes the run.

The test does not move the hand. Whether the policy can do the task shows only on the hand.

## A policy on the hand

A policy never talks to the hand itself. It hands its joint targets to the **joint control** of
this GUI — the path the sliders of the [Hand](gui:hand) page use. Therefore:

- every target is cut back to the joint limits, and no joint moves faster than the speed limit;
- every target also stays inside the range your episodes cover;
- **E-STOP** (<kbd>Esc</kbd>, or the red button) switches the motors off, and the policy stops;
- the policy is not started while the glove drives the hand, nor when the hand is far from the
  pose your episodes start from;
- a policy trained on *practice* recordings is not started on the real hand.

**Dry run** is the test without risk: the policy sees the live hand, sensors and camera and
computes its commands, and nothing is sent. Once a second the Output card says how far the
policy's target is from the hand. Small numbers that change smoothly are what you want.

**Run on the hand** (in practice mode: **Run on the practice hand**) first asks:

![The question before a policy may move the hand](img/learn_confirm.png)

Read it. **Start — the hand will move** starts the policy; **Cancel**, closing the dialog or
<kbd>Esc</kbd> do not.

While the policy drives, the top bar says **Policy drives**, and the sliders, the pose buttons
and the glove are locked. To stop it:

| | What happens |
|---|---|
| **Stop** in the Output card | The policy stops; the hand holds its pose. |
| <kbd>Esc</kbd> / **E-STOP**, or **Motors off** on the Hand page | Motors off; the policy stops. |
| The **Joint control** switch on the Hand page | The policy stops; the hand holds its pose. |
| The time is up | The policy stops; the hand holds its pose. |

Under **Options**:

| Field | Meaning |
|-------|---------|
| **Seconds** | Length of the run. Empty: as long as your episodes on average. |
| **Speed rad/s** | The speed limit. Empty: a little above the fastest commands in your episodes. |
| **Re-plan steps** | The policy predicts several steps at once; it uses this many, then looks again. Fewer reacts faster, more moves more smoothly. |
| **Go to the start pose** | First move slowly to the pose the episodes start from. |
| **Keep the tactile zero** | The run normally captures a new tactile zero at its start, so nothing may touch the fingertips then. Switch this on when something already does. |
| **Blend predictions** | ACT only: predict at every step and blend the overlapping predictions. |
| **Task** | SmolVLA only: another sentence than the one of the data set. |

### On the real hand, the first time

Work up to it in four steps and do not skip one. `~/hu_env/docs/2_REAL_TASK.md` explains each.

1. Rehearse in practice mode (`./start_gui.sh --sim`): the dialog, **Stop**, <kbd>Esc</kbd>.
2. On the real system, with hand and object where an episode starts: **Dry run**. Large numbers
   at the start (0.5 rad or more) mean that the policy does not recognise what it sees.
3. Empty hand, slow: **Speed rad/s** `0.3`, **Seconds** `5`, then **Run on the hand**. Keep a
   finger on <kbd>Esc</kbd>.
4. With the object, the two fields empty again.

## Where the files are

| Path | Content |
|------|---------|
| `~/hu_env/datasets/<name>/` | A converted data set. |
| `~/hu_env/runs/<run>/checkpoints/` | The policy, saved about five times during the training. |
| `~/hu_env/runs/<run>/train.log` | The output of the training. |
| `~/hu_env/runs/<run>/eval/` | The numbers and pictures of **Evaluate**. |
| `~/hu_env/runs/<run>/rollouts/` | A log of every time the policy ran: time, joint angles, commands. |

Nothing is uploaded anywhere. A run takes 3 GB (ACT) to 16 GB (Diffusion) of disk space; delete
runs you no longer need with the bin button.

## When something goes wrong

| You see | Do |
|---------|----|
| *The training environment is not built yet* | Run the command the page names, once, in a terminal. |
| *… is still running - wait for it, or stop it first* | The page runs one job at a time. Wait, or press **Stop**. |
| A red line in the Output card, the job *failed* | The message above the output says why; the full text is in the output. |
| *CUDA out of memory* | A smaller **Batch** (half it). Another program may be using the graphics card. |
| The error on set-aside episodes rises while the loss falls | The policy learns your episodes by heart. Record more; switch on **Vary the pictures**. |
| *Start the system first* | A policy needs the running system: Home, **Start**. |
| *The hand is … rad away from the pose the recorded episodes start from* | Switch on **Go to the start pose**, or move the hand there on the Hand page. |
| **Run on the hand** is grey | Point at it. The system is not started, or the policy was trained on practice recordings. |
| *A policy is driving the hand - stop it first* | The sliders and pose buttons are locked while a policy drives. **Stop** it on the Learn page, or press E-STOP. |
| The hand does not start moving, or stops halfway | The policy learned a pause. Record episodes without pauses; try a larger **Re-plan steps**, or **Blend predictions** for ACT. |

More in `~/hu_env/docs/3_REFERENCE.md`.

## From a terminal

Everything the page does is a command of `~/hu_env/hu`, and both ways can be mixed:

```bash
cd ~/hu_env
./hu datasets                                   # what is recorded, what is converted
./hu convert my_first_task --task "close the hand halfway"
./hu train my_first_task --policy act --steps 3000
./hu runs
./hu eval <run>
./hu run <run> --sim                            # practice mode; without --sim on the real hand
```

The GUI must be running for the last one. `./hu <command> --help` lists the options.
