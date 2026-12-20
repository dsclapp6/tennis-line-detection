# Tennis Line Detection

![The replay: three camera views, the mark from above, and the call](demo/replay.png)

**[Watch the 15-second replay](demo/replay.mp4)**

Three ordinary cameras film a tennis ball bouncing near a line. This program works out where the ball landed,
to within a few millimetres, and calls it **in**, **out** or **too close to call**. It is a small version of the
systems used at professional tournaments.

> **The footage is simulated.** The videos are rendered by `synth.py`, with blur, noise, lens distortion and clocks
> that disagree. The pipeline then treats them like any other video files: it only sees pixels and sound.
> Accuracy on real footage has **not been tested**, because nobody has filmed any yet.

## Run it

Needs Python 3.13.

```bash
git clone https://github.com/dsclapp6/tennis-line-detection.git
cd tennis-line-detection
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Make a simulated bounce, then call it:

```bash
.venv/bin/python synth.py clips/demo
.venv/bin/python call.py clips/demo
```

`call.py` takes one folder of clips. It prints the call and writes `replay.mp4`, `replay.png` and `report.json` there.

## How it works

1. **Lens.** A short clip of a printed test pattern (a ChArUco board) shows how each camera's lens bends the picture.
2. **Position.** Printed markers on the ground, at measured spots, show where each camera stands.
3. **Sync.** The cameras start at different moments. A torch flash, or a clap corrected for the speed of sound, lines
   up their clocks roughly. The ball itself then lines them up to a fraction of a frame.
4. **Ball.** For every pixel the program solves for how much of it is ball and how brightly that part is lit. Keeping
   the two apart stops the sunny side of the ball from dragging its measured centre sideways.
5. **3D path.** The lines of sight from the cameras cross at the ball (triangulation).
6. **Bounce.** One fit covers the flight in, the squash on the ground and the flight out, with gravity, air drag and an
   allowance for spin. The ball lands *between* frames, so the bounce has to be solved for, not looked up.
7. **Call.** The ball flattens and slides while it touches the ground, so the mark is a short smear. Under the rules a
   ball is in if any part of that mark touches the line.

Step 6 fits everything together: ball, clocks, rolling shutter (phones scan the picture top to bottom, not all at
once), camera positions, lenses, and the tape-measure error in the marker positions. Each comes with its own
uncertainty, so the error margin on the call includes all of them. If the 95% range crosses the line's edge, the
answer is "too close to call".

## Accuracy, on simulated footage

60 simulated bounces, with the cameras moved every 10. Ball speeds were 21 to 58 km/h, and the marker positions were
"measured" with 2 mm of random tape error.

**Bounce error: 1.1 mm median, 3.2 mm for 95% of bounces, 3.7 mm at worst** (distance from the mark to the line).

| true distance from the line | bounces | right | wrong | too close to call |
|---|---|---|---|---|
| under 7 mm | 16 | 8 | 0 | 8 |
| 7 to 13 mm | 8 | 8 | 0 | 0 |
| 13 to 25 mm | 15 | 15 | 0 | 0 |
| 25 to 40 mm | 7 | 7 | 0 | 0 |
| over 40 mm | 14 | 14 | 0 | 0 |

The error margin can be trusted here: the true distance was inside the 95% range for 95% of the bounces.

| setup | median error, mm | 95% within, mm | worst, mm | true answer inside 95% range | no answer |
|---|---|---|---|---|---|
| **3 cameras, flash** | 1.1 | 3.2 | 3.7 | 95% | 0 |
| 3 cameras, clap only | 1.1 | 3.2 | 3.7 | 95% | 0 |
| 2 cameras, flash | 1.3 | 3.3 | 5.6 | 93% | 0 |
| flash only, ball not used to refine sync | 1.2 | 2.9 | 9.5 | 98% | 17 of 60 |
| no joint fit: triangulate each frame, two parabolas | 2.2 | 10.0 | 13.4 | none given | 0 |

How to read these numbers:

- They come from the simulator, so they show that the method works, not how it does on a real court. Expect real
  footage to be worse.
- No wrong calls in 60 does not mean never. The true rate could still be a few percent.
- A few noise settings were adjusted after looking at early simulated bounces like these.
- There is a small lean of 0.5 mm towards "in".

## Built here, and what comes from libraries

Written for this project: sync, ball detection and tracking, triangulation, the bounce and mark model, the joint fit
and its error margin, the call, the simulator and the replay renderer.

From libraries: [OpenCV](https://opencv.org) (Apache 2.0) finds the printed patterns, calibrates the lens, makes the
first estimate of each camera's position, and does basic image operations. [SciPy](https://scipy.org) (BSD) runs the
least-squares optimiser. [NumPy](https://numpy.org) (BSD) does the arithmetic. [PyAV](https://pyav.basswood-io.com)
(BSD) reads and writes video. [Pillow](https://python-pillow.org) (MIT-CMU) and [Matplotlib](https://matplotlib.org)
(BSD-style) draw the text and the printable sheets.

Where a ready-made version exists, ours was measured against it on the same simulated frames (`bench.py pieces`):

| ball finder | median error, px | 95th percentile | ball missed |
|---|---|---|---|
| **ours** | 0.10 | 0.24 | 0% |
| OpenCV colour threshold + moments | 0.25 | 0.50 | 0% |
| OpenCV colour threshold + enclosing circle | 0.45 | 1.04 | 0% |
| OpenCV HoughCircles | 1.66 | 11.80 | 23% |

| triangulation | median error, mm | 95th percentile |
|---|---|---|
| OpenCV `triangulatePoints`, 2 views (all it supports) | 1.00 | 1.97 |
| ours, 2 views | 1.00 | 1.97 |
| **ours, 3 views** | 0.74 | 1.41 |

The PyAV package that `pip` installs includes x264, which is GPL. Nothing from it is copied into this repository, but
anyone shipping the program *bundled with* that package would have to follow the GPL for the bundle.

## Film your own

You need two or three phones on tripods, a printer, a tape measure and a torch.

1. Run `.venv/bin/python board.py` or use the files in [`print/`](print). Glue the lens board to something flat and
   stiff. Print scale does not matter.
2. Tape six ground markers flat around the spot, three on each side of the line, about a metre apart. Measure each
   marker's **centre**. This is the most important measurement, so use a tape measure and a square corner.
3. Put the phones 2.5 to 3.5 m away at chest height or higher, spread around the line. All markers and the last half
   metre of flight must be in view of every phone.
4. Use 240 frames a second in bright light. Lock focus and exposure, turn off stabilisation and don't zoom.
5. On each phone, in that same mode, film the lens board for about 20 seconds. Tilt it, turn it, and take it into every
   corner of the picture.
6. Start all phones. Switch a torch on once, where all of them can see it, then bounce the ball. If it is too sunny for
   the torch to show, clap once at a measured spot. Use a yellow ball, and have only one ball moving.

Put the original files (not re-exported ones) in a folder:

```
clips/mine/
  A.mov  A_lens.mov
  B.mov  B_lens.mov
  C.mov  C_lens.mov
  session.json
```

`session.json` holds the measurements. Stand on the out side, facing the court: `x` runs to the right, `y` runs into
the court, and `y = 0` is the line's **outer** edge.

```json
{
  "points_mm": {"0": [-900, -450], "1": [0, -500], "2": [900, -450], "3": [-900, 550], "4": [0, 600], "5": [900, 550]},
  "point_sigma_mm": 2,
  "line_width_mm": 50,
  "clap_at_mm": [0, 0, 1000]
}
```

`point_sigma_mm` is how far off your tape measuring might be; be honest, because it feeds the error margin. If a
phone saved its slow motion as an already slowed-down file, add `"fps": {"A": 240}`. If a marker cannot be read,
mark it by hand with `.venv/bin/python click.py clips/mine/A.mov`.

**Check it against reality.** Dust the ground with chalk or flour. The ball leaves a real mark. Measure the mark's edge
from the line and compare it with the program's answer.

## Checks

```bash
.venv/bin/python selfcheck.py     # every stage against known truth, on one simulated bounce
.venv/bin/python bench.py run     # the accuracy tables above; slow, and resumes if stopped
.venv/bin/python bench.py report
```

## Limits

- Real clips will have things the simulator leaves out: stabilisation that warps the picture, focus shifts, tripod
  shake, a fuzzy ball, wind.
- How far the ball squashes is calculated from its speed with a simple spring model. It has not been measured.
- It looks for a yellow ball and calls the first bounce that every camera sees.
- The cameras must not move between the markers being seen and the bounce.

## Files

| file | job |
|---|---|
| `call.py` | the command: clips in, call out; the joint fit |
| `vision.py` | reads pixels and sound: lens, markers, flash, clap, ball |
| `model.py` | camera and ball physics |
| `replay.py` | draws the replay |
| `synth.py` | renders simulated clips |
| `board.py`, `click.py` | printable targets; marking ground points by hand |
| `selfcheck.py`, `bench.py` | checks and accuracy tables |

MIT licence, see [LICENSE](LICENSE).
