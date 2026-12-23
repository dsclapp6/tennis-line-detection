# Tennis Line Calls

Turns film of a close bounce into a 3D replay, and measures how far the ball landed from the line.

![The page during the slow replay: the film on the left with the ball ringed, and on the right the same ball in 3D above the line, with its measured flight drawn in white](docs/page.jpg)

The page shows five real bounces on a clay court. You watch each one at full speed and call it, go through it slowly
beside a 3D version, call it again, and then see the measured distance and its error. A scorecard keeps your calls at full speed and after the replay. **[Try it: tennissim.darioushclapp.com](https://tennissim.darioushclapp.com)**
To see the page on your own machine:

```bash
python3 -m http.server 8000 --directory web
```

Then open http://localhost:8000.

## How it works

One camera cannot tell a small ball nearby from a big one far away. In bright sun every ball also has a shadow, and the
sunlight arrives from one known direction, so a ball and its shadow together fix the ball in space.

| | |
|---|---|
| ![One frame, and the same court with the balls gone](web/steps/1.jpg) | **1. Hold the court still.** The camera was handheld. Every frame is lined up with the next by matching specks in the clay. Averaging many frames makes the moving balls vanish. |
| ![Outlines over the lines, resting balls and shadows](web/steps/2.jpg) | **2. Find the camera and the sun.** The two sidelines are 1.37 m apart by rule. Those lines, and balls lying still with their shadows, fix where the camera was and where the sunlight came from. |
| ![A ball and its shadow outlined, with the fitted flight](web/steps/3.jpg) | **3. Follow the ball and its shadow.** Their outlines are found in five frames on each side of the bounce. A flight with gravity and one bounce is fitted to them. All the flights, the cameras, the sun, the ball size and the line are solved together. |
| ![The ground from above, with a rough patch where the clay changed](web/steps/4.jpg) | **4. Check it against the clay.** The court before the bounce is compared with the court well after it. The mark that stays behind is a second measurement of where the ball landed. |

A ball is on the ground for about 5 thousandths of a second, and a film frame lasts 20. The moment of contact is
therefore calculated from the flight before and after it. The size of the flattened patch is calculated from the ball's
speed with a simple spring model.

No trained model is used. The measuring code is my own, written in Python with NumPy, SciPy, OpenCV and PyAV. The 3D view
uses three.js.

## Results

Negative means the ball overlapped the line. **The error on every distance is 10 mm.**

| ball | distance from line | verdict | clay mark minus film | the mark, measured again, moves by |
|---|---|---|---|---|
| D (ball 1 on the page) | −33.3 mm | touched | −7.0 mm (outside the first error estimate) | 3.0 mm |
| E | −17.9 mm | touched | +0.9 mm | 3.6 mm |
| B | −16.2 mm | touched | −0.6 mm | 1.7 mm |
| A (ball 4 on the page) | −16.1 mm | touched | +0.8 mm | 2.8 mm |
| F | −14.7 mm | touched | +1.9 mm | 1.6 mm |
| C | −12.0 mm | touched | +1.7 mm | 2.0 mm |
| H (ball 2 on the page) | −3.5 mm | too close to call | +2.2 mm | 5.0 mm |
| I (ball 5 on the page) | +7.9 mm | probably out | +8.8 mm (outside the first error estimate) | 9.6 mm |
| J (ball 3 on the page) | +103.4 mm | missed | +2.2 mm | 10.6 mm |

- **Where 10 mm comes from.** On the first eight balls the clay marks differ from the film by 4.2 mm (root mean square).
  Allowing for having only eight, that gives a 95% range of 10 mm. The marks have an error of their own, about 4.4 mm,
  and it is not subtracted, so the film gets the blame for all of the difference.
- **The verdict rule.** Beyond 10 mm the ball touched or missed. Between 5 and 10 mm it "probably" did. Below 5 mm it is
  too close to call.
- **The marks are not a blind test.** I changed the way the clay marks are measured twice after seeing results, so the
  marks are a check made afterwards. The distances from the film were saved first and that fit was not adjusted to the marks.
- **Ball J was added last,** because the page needed a clear miss. It plays no part in setting the error. Its first mark
  was wrong because the ball's own shadow crossed the spot, so shadowed pixels are left out for that ball. The mark is
  faint, and other changes nearby are stronger, so it says little. A miss of 103 mm does not depend on it.
- **Ball I's mark cannot settle its call.** It is faint and close to the line.
- **Not tested:** served balls, cloudy days, other courts. All nine balls were tossed for a film shoot and fell slowly.
  The method needs hard sunlight and a visible shadow.

### How the clips were chosen

Both films were picked because they are sharp, sunny and show balls landing on or near a line. The first eight balls
are bounces close to a line where the ball and its shadow could both be followed. One more was dropped because its shadow
fell partly in shade and its error came out at 36 mm. The page shows five of the nine: two that touched, the two hardest
calls, and the only clear miss that could be measured.

## Run it

Needs Python 3.13 and about 1 GB of disk space.

```bash
git clone https://github.com/dsclapp6/tennis-line-detection.git
cd tennis-line-detection
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Then run these in order. The first downloads the two films from Pexels.

| command | what it does |
|---|---|
| `.venv/bin/python pipeline/footage.py` | downloads the films and unpacks the frames |
| `.venv/bin/python pipeline/ground.py` | holds the court still |
| `.venv/bin/python pipeline/calibrate.py` | first estimate of the cameras and the sun |
| `.venv/bin/python pipeline/bounce.py` | measures every bounce, writes `results.json` |
| `.venv/bin/python pipeline/clay.py` | measures the marks, sets the error, writes `clay.json` |
| `.venv/bin/python pipeline/export.py` | makes the clips and pictures in `web/` |
| `.venv/bin/python pipeline/selfcheck.py` | checks the math on made-up flights, and that the page matches the results |

Which ball is meant is set by hand in `pipeline/bounces.json`, with a rough click on the ball and its shadow in four frames.
On a Mac, OpenCV and PyAV each bring a copy of the same video library, and the first lines may be `objc` warnings about it.

## Also here

[`multicam/`](multicam) is the first version of this project: three cameras, high-speed bounces and a replay, tested on
simulated video only. The [build log](BUILD_LOG.md) tells how one led to the other.

## Credits

Film: [Tennis Balls Bouncing on Clay Court](https://www.pexels.com/video/tennis-balls-bouncing-on-clay-court-5740599/) by
cottonbro studio and [Tennis Balls Bouncing](https://www.pexels.com/video/tennis-balls-bouncing-5740606/), both under the
[Pexels License](https://www.pexels.com/license/). The films are cropped, held steady and played at the speed they were shot.
[three.js](https://threejs.org) is MIT, and the Mona Sans font is OFL. Texts are in [`web/licenses.txt`](web/licenses.txt).

The code is under the [MIT license](LICENSE).
