# Tennis Line Detection

Finds where a tennis ball bounced from two or three videos and calls it in, out or too close to call.

<a href="demo/demo.mp4"><img src="demo/demo.webp" width="100%" alt="Simulated footage. Three cameras sight a 173 km/h ball, a 3D replay follows it down, and the call is in by 19 mm, plus or minus 10."></a>

The replay follows the ball's measured path, then looks straight down at the mark it left. The yellow band is the margin
of error. If it crosses the line's outer edge, the call is "too close to call". Click for the full video.

**[Try it on one clip in your browser.](https://tennissim.darioushclapp.com)** The website is a simpler version, with
[its own numbers](#the-website).

**The footage is simulated.** A program in this repository films an imaginary bounce, and the caller sees only the
video files. That makes it possible to check every answer against the truth. **It has not been tested on a real court**,
and real footage should be expected to be less accurate.

## How it works

<p>
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/how-it-works-phone-dark.webp">
  <source media="(max-width: 600px)" srcset="docs/how-it-works-phone-light.webp">
  <source media="(prefers-color-scheme: dark)" srcset="docs/how-it-works-dark.webp">
  <img src="docs/how-it-works-light.webp" width="100%" alt="Five steps on simulated footage. Calibrate: six markers found on the ground. Sync: the same flash seen at three different times. Find the ball: its pixels, and how much of each is ball. Fit the bounce: lines from three cameras meet along one path. Call: the mark reaches 19 mm past the line's outer edge, give or take 10, so it is in.">
</picture>
</p>

1. **Calibrate.** A printed pattern shows how each lens bends the picture. Markers at measured spots on the ground show
   where each camera stands.
2. **Sync.** The cameras start at different moments. A flash or a clap lines up their clocks roughly, and the ball itself
   lines them up to a small fraction of a frame.
3. **Find the ball.** For each pixel the program works out how much of it is covered by ball, separately from how
   brightly it is lit. Otherwise the sunny side would drag the measured position sideways.
4. **Fit the bounce.** Each camera gives one line of sight, and the ball is where they cross. One fit covers the flight in, the squash on the ground and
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
On a Mac, OpenCV and PyAV each bring their own copy of the same video library, so the first lines may be `objc` warnings about
duplicate classes. They have caused no trouble in any test here.

| command | what it does |
|---|---|
| `.venv/bin/python selfcheck.py` | checks every stage against known truth |
| `.venv/bin/python call.py <folder> --no-replay` | the call only, without drawing the replay |
| `.venv/bin/python board.py` | makes the printable targets in [`print/`](print) |
| `.venv/bin/python click.py <clip>` | mark the ground points by hand, if a marker can't be read |
| `.venv/bin/python bench.py run`, then `report` | repeats the accuracy tables; slow, and resumes if stopped |

To film your own bounce, follow the [filming guide](docs/filming.md).

## Accuracy and limits

On 100 simulated bounces, from slow shots to fast serves, there were no wrong calls.

<p>
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/calls-phone-dark.svg">
  <source media="(max-width: 600px)" srcset="docs/calls-phone-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/calls-dark.svg">
  <img src="docs/calls-light.svg" width="100%" alt="Each simulated bounce as a dot at its true distance from the line's outer edge. Every bounce called out was out and every bounce called in was in. The 24 that were too close to call all lie within 7 mm of the edge.">
</picture>
</p>

Speeds are at the bounce.

| | 60 slower bounces, 21 to 58 km/h | 40 serve-speed bounces, 105 to 199 km/h |
|---|---|---|
| typical (median) error | 1.1 mm | 1.3 mm |
| 95% of errors under | 3.2 mm | 5.3 mm |
| worst error | 3.7 mm | 6.1 mm |
| true answer inside the stated range | 60 of 60 | 40 of 40 |

| true distance from the line | bounces | right | wrong | too close to call |
|---|---|---|---|---|
| under 7 mm | 26 | 2 | 0 | 24 |
| 7 to 13 mm | 13 | 13 | 0 | 0 |
| 13 to 25 mm | 25 | 25 | 0 | 0 |
| 25 to 40 mm | 12 | 12 | 0 | 0 |
| over 40 mm | 24 | 24 | 0 | 0 |
| **real court** | 0 | not tested | not tested | not tested |

- **Speed limit:** nothing above 199 km/h at the bounce was tested, and nothing between 58 and 105.
- No wrong calls in 100 does not mean never. The true rate could still be a few percent.
- A few noise settings were adjusted after looking at early simulated bounces like these, and the slower ones lean
  0.5 mm towards "in".
- The simulator leaves out stabilization, focus shifts, tripod shake, a fuzzy ball and wind.
- How far the ball squashes is calculated from its speed with a simple spring model, not measured. The margin allows for
  that formula being 15% off. If the real mark is 20% smaller or larger, the typical error grows to 3 to 4.4 mm and the
  range still held the truth at least 92% of the time.
- The range depends on the shot. A hard ball crossing the line at an angle leaves a long mark: one simulated serve that
  truly landed 12 mm in came out as 10 mm, plus or minus 10, and was too close to call.
- It looks for a yellow ball, and calls the first bounce that every camera sees. The cameras must not move.
- The replay always shows the line as a baseline, with the net 11.885 m away. Only the bounce and its distance to the line are measured.

[More measurements](docs/measurements.md): two cameras against three, a wrong mark size, and our parts against OpenCV's.

## The website

[tennissim.darioushclapp.com](https://tennissim.darioushclapp.com) does this with **one ordinary clip**, filmed from
behind the court, in the browser. The painted lines give the camera's position, a small neural network finds the ball,
and gravity turns its path into 3D. One camera is far less exact than three, so the distances come in centimeters, and
each has its own plus or minus.

It was tuned on clips from five broadcast matches, then scored once on 43 clips from five other matches, against hand
marks:

| on 43 unseen clips | |
|---|---|
| bounces found | 219 of 263 (83%) |
| bounces reported that weren't there | 6 |
| landing spot, typical (median) distance from the hand mark | 10 cm |
| 95% of distances under | 31 cm |
| hand mark inside the stated range | 99% |

The hand marks are clicks on a video frame, and they were put on the court with the program's own court fit. So these
distances leave out any error in finding the court, which was checked separately: a median of 1.6 pixels on 150 pictures.
Nobody measured where these balls really landed.

- **Filming:** from behind a baseline, high enough to see the whole court. Side views and courtside close-ups usually fail.
- It misses balls that are blurred, hidden behind a player, or smaller than about 3 pixels.
- Serves are judged against the whole court, not the service box.
- It reads 20 seconds at a time.
- A clip that was cut off while copying is refused at once. Damage in the middle of a complete file isn't noticed.
- The first bounce on the page is drawn, not filmed.

### The close calls

The page opens on real bounces. A visitor watches each clip stop just after the bounce, calls it, looks again in a held 3D
view (time slider, turn, zoom), and then gets the answer with a slow close-up and the real frame at contact.

The clips come from Oleg Yunakov's films of Carlos Alcaraz against Wu Yibing at the 2026 US Open, shot from the stands in
4K at 60 frames a second (Wikimedia Commons, CC BY-SA 4.0). That event used electronic line calling, and the net posts
glow red on every out or fault call, a moment after the bounce. That light, not our program, is each round's answer:

| clip | ball | answer and how it is known | our 3D, from the 4K frames |
|---|---|---|---|
| 13 | serve, far service line | in: posts stay dark and the point is played on | 48 cm in, ± 16 |
| 9 | rally ball, far baseline | out: posts light red just after the bounce | 27 cm out, ± 16 |
| 16 | rally ball, far baseline | out: posts light red just after the bounce | 26 cm out, ± 41: too close for our 3D |

From the stands all three look as if they touched the line, because the camera looks along the court, so a ball
just above the ground appears over paint that lies beyond it. In 3D they are a quarter to half a meter away. No closer calls turned up in the
46 clips of this match that were checked: two other serves that looked on the line (clips 51 and 54) turned out, frame by frame, to have
landed two frames earlier and 1.7 m inside, so they were dropped.

The 3D is the page's own camera and flight fit (`flight.js`, `rally.js`), run by `rounds/fit.mjs` on ball positions
that `rounds/measure.py` found on the 4K frames: the court lines are fitted to the paint (a quarter of a pixel typical),
the handheld frames are registered onto the bounce frame, and the ball is the small bright patch that moved, starting
from a hand-placed guess and checked by eye. The plus or minus is the page's usual one, with the camera's error set to
one 4K pixel and each fit's own scatter. Nothing was adjusted towards the known answers. To rebuild: `rounds/get.sh`, then
`rounds/measure.py`, `node rounds/fit.mjs`, `rounds/clips.py`.

`web/` is the finished site, with no build step. `node single/score.mjs` scores its code on labeled matches.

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

**Website:** [three.js](https://threejs.org) (MIT) draws the 3D. The fonts are Unbounded and Archivo (OFL). The close-call clips and stills are cut from
[Carlos Alcaraz vs. Wu Yibing (2026 US Open)](https://commons.wikimedia.org/wiki/File:Carlos_Alcaraz_vs._Wu_Yibing_(2026_US_Open)_-_13.webm)
by Oleg Yunakov (CC BY-SA 4.0; shortened, cropped, made smaller, without sound, and shared under the same licence).
`single/sample.json` holds ball and court positions read from
[Bella Cup 2019](https://commons.wikimedia.org/wiki/File:KOVINIC_-_PIGOSSI_vs_FALKOWSKA_-_KUBKA_-_Bella_Cup_2019_-_Quarterfinal_Double.webm)
by KPSPORT.PL (CC BY 3.0) for a test. The court finding, ball network, tracking and calls are built here.
The network was trained on labeled frames from two public research sets, TrackNet and RacketVision, which are not included.

**3D models:** ball by Tentrox and net by RS (both CC BY 4.0, adapted); surroundings and asphalt from Poly Haven (CC0).
[Details and changes](assets/CREDITS.md).

The PyAV package that `pip` installs includes x264, which is GPL. Nothing from it is copied here, but anyone shipping
this program *bundled with* that package would have to follow the GPL for the bundle.

[MIT license](LICENSE).
