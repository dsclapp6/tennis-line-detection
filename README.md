# Tennis Line Detection

Finds where a tennis ball bounced from two or three videos and calls it in, out or too close to call.

[![Simulated footage: three camera views, then a 3D replay of the ball landing on the line, and the call IN by 13 mm](demo/demo.webp)](demo/demo.mp4)

The three small pictures are the camera views. The 3D replay follows the ball's measured path, then looks straight down
at the mark it left. The yellow band is the margin of error. If the band crosses the line's outer edge, the call is
"too close to call". Click the picture for the full video.

**The footage is simulated.** A program in this repository films an imaginary bounce, and the caller sees only the
video files. That makes it possible to check every answer against the truth. **It has not been tested on a real court**,
and real footage should be expected to be less accurate.

## How it works

1. **Calibrate.** A printed pattern shows how each lens bends the picture. Markers at measured spots on the ground show
   where each camera stands.
2. **Sync.** The cameras start at different moments. A flash or a clap lines up their clocks roughly, and the ball itself
   lines them up to a small fraction of a frame.
3. **Find the ball.** For each pixel the program works out how much of it is covered by ball, separately from how
   brightly it is lit. Otherwise the sunny side would drag the measured position sideways.
4. **Fit the bounce.** The lines of sight cross at the ball. One fit covers the flight in, the squash on the ground and
   the flight out, because the bounce itself happens between two frames.
5. **Call.** A ball is in if any part of its mark touches the line. The fit carries the uncertainty of everything above,
   and that becomes the margin of error.

## Try it

Needs Python 3.13 and a graphics chip (any recent Mac or PC) for the replay.

```bash
git clone https://github.com/dsclapp6/tennis-line-detection.git
cd tennis-line-detection
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python synth.py clips/demo
.venv/bin/python call.py clips/demo
```

The last command prints the call and writes `replay.mp4`, `replay.png` and `report.json` into `clips/demo`.

| command | what it does |
|---|---|
| `.venv/bin/python selfcheck.py` | checks every stage against known truth |
| `.venv/bin/python call.py <folder> --no-replay` | the call only, without drawing the replay |
| `.venv/bin/python board.py` | makes the printable targets in [`print/`](print) |
| `.venv/bin/python click.py <clip>` | mark the ground points by hand, if a marker can't be read |
| `.venv/bin/python bench.py run`, then `report` | repeats the accuracy tables; slow, and resumes if stopped |

To film your own bounce, follow the [filming guide](docs/filming.md).

## Accuracy and limits

On 60 simulated bounces at 21 to 58 km/h, the typical (median) error was **1.1 mm**. It was under 3.2 mm for 95% of
bounces and 3.7 mm at worst. The 95% range held the true answer 95% of the time.

| true distance from the line | bounces | right | wrong | too close to call |
|---|---|---|---|---|
| under 7 mm | 16 | 8 | 0 | 8 |
| 7 to 13 mm | 8 | 8 | 0 | 0 |
| 13 to 25 mm | 15 | 15 | 0 | 0 |
| 25 to 40 mm | 7 | 7 | 0 | 0 |
| over 40 mm | 14 | 14 | 0 | 0 |
| **real court** | 0 | not tested | not tested | not tested |

- No wrong calls in 60 does not mean never. The true rate could still be a few percent.
- A few noise settings were adjusted after looking at early simulated bounces like these, and there is a small lean of
  0.5 mm towards "in".
- The simulator leaves out stabilization, focus shifts, tripod shake, a fuzzy ball and wind.
- How far the ball squashes is calculated from its speed with a simple spring model, not measured.
- It looks for a yellow ball, and calls the first bounce that every camera sees. The cameras must not move.
- The replay always shows the line as a baseline, with the net 11.885 m away. Only the bounce and its distance to the line are measured.

[More measurements](docs/measurements.md): two cameras against three, and our parts against OpenCV's.

## The story

The program's first error bars were confidently wrong, and the cause was half a pixel: [read the build log](BUILD_LOG.md).

## Credits

**Built here:** sync, ball finding and tracking, triangulation, the bounce and mark model, the joint fit and its margin
of error, the call, the simulator and the replay.

**Built on:** [OpenCV](https://opencv.org) (Apache 2.0) reads the printed patterns and calibrates the lens.
[SciPy](https://scipy.org) (BSD) runs the optimizer. [NumPy](https://numpy.org) (BSD) does the arithmetic.
[PyAV](https://pyav.basswood-io.com) (BSD) reads and writes video. [pygfx](https://pygfx.org) (BSD) draws the 3D models.
[Pillow](https://python-pillow.org) (MIT-CMU) and [Matplotlib](https://matplotlib.org) (BSD-style) draw text and the
printable sheets.

**3D models:** ball by Tentrox and net by RS (both CC BY 4.0, adapted); stadium and asphalt from Poly Haven (CC0).
[Details and changes](assets/CREDITS.md).

The PyAV package that `pip` installs includes x264, which is GPL. Nothing from it is copied here, but anyone shipping
this program *bundled with* that package would have to follow the GPL for the bundle.

[MIT license](LICENSE).
