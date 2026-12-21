# Measurements in detail

Back to the [README](../README.md). Everything here is on **simulated footage**, with the cameras moved
every 10 bounces and 2 mm of random tape-measure error in the marker positions. There are two sets: 60 bounces at 21 to
58 km/h, and 40 at serve speed, 105 to 199 km/h. Run `bench.py run`, then `bench.py report` to repeat the first, and add
`--fast` to both for the second.

## What each part adds

**21 to 58 km/h, 60 bounces**

| setup | median error, mm | 95% within, mm | worst, mm | true answer inside 95% range | no answer |
|---|---|---|---|---|---|
| **3 cameras, flash** | 1.1 | 3.2 | 3.7 | 100% | 0 |
| 3 cameras, clap only | 1.1 | 3.2 | 3.7 | 100% | 0 |
| 2 cameras, flash | 1.3 | 3.3 | 5.6 | 100% | 0 |
| flash only, ball not used to refine sync | 1.2 | 2.8 | 9.5 | 100% | 16 of 60 |
| no joint fit: triangulate each frame, two parabolas | 2.2 | 10.0 | 13.4 | none given | 0 |

**105 to 199 km/h, 40 bounces**

| setup | median error, mm | 95% within, mm | worst, mm | true answer inside 95% range | no answer |
|---|---|---|---|---|---|
| **3 cameras, flash** | 1.3 | 5.3 | 6.1 | 100% | 0 |
| 3 cameras, clap only | 1.3 | 5.4 | 5.8 | 100% | 2 of 40 |
| 2 cameras, flash | 1.6 | 5.3 | 12.7 | 98% | 0 |
| flash only, ball not used to refine sync | 1.3 | 1.4 | 1.4 | 100% | 38 of 40 |
| no joint fit: triangulate each frame, two parabolas | 8.6 | 37.2 | 62.2 | none given | 0 |

Two habits matter far more at serve speed: lining up the clocks with the ball itself, and fitting everything at once.

## If the mark is not the size the formula says

Here the ball leaves a smaller or larger mark than the program assumes. No wrong calls in any row.

| real mark | median error, slower / serve | true answer inside 95% range, slower / serve |
|---|---|---|
| 80% of the formula | 4.4 / 3.9 mm | 93% / 100% |
| 90% | 2.6 / 2.2 mm | 100% / 100% |
| 100% | 1.1 / 1.3 mm | 100% / 100% |
| 110% | 1.2 / 1.9 mm | 100% / 100% |
| 120% | 3.1 / 3.6 mm | 100% / 92% |

The range is cautious when the formula is right: it held the truth every time, where 95% was the aim. The price is more
"too close to call" under 7 mm.

## Our parts against ready-made ones

Where a ready-made version exists, ours was measured against it on the same simulated frames of the demo bounce, a
173 km/h serve (`bench.py pieces`):

| ball finder | median error, px | 95th percentile | ball missed |
|---|---|---|---|
| **ours** | 0.19 | 0.64 | 0% |
| OpenCV colour threshold + moments | 0.44 | 1.05 | 0% |
| OpenCV colour threshold + enclosing circle | 0.67 | 2.39 | 0% |
| OpenCV HoughCircles | 3.59 | 12.96 | 60% |

Triangulation uses the true path with 0.3 px of noise added, at the 934 moments every camera sees the ball:

| triangulation | median error, mm | 95th percentile |
|---|---|---|
| OpenCV `triangulatePoints`, 2 views (all it supports) | 0.99 | 2.11 |
| ours, 2 views | 0.99 | 2.11 |
| **ours, 3 views** | 0.79 | 1.69 |

## One camera, on the website

The website's own JavaScript was run on labeled broadcast clips from the TrackNet tennis set (`node single/score.mjs`).
It was tuned on games 1 to 5 and scored once, with nothing changed afterwards, on games 6 to 10:

| | tuning clips (52) | unseen clips (43) |
|---|---|---|
| bounces found | 220 of 260 | 219 of 263 |
| bounces reported that weren't there | 10 | 6 |
| landing spot, median distance from the hand mark | 0.12 to 0.28 m | 0.10 m |
| hand mark inside the stated range | 91 to 97% | 99% |
| frames showing the ball where it was found | 89 to 90% | 90% |

The hand marks are pixel clicks put on the court with the program's own court fit, so an error in the court is shared and
does not show here. The court finder was checked separately on 150 development pictures: median 1.62 px, 93.3% within 5 px.

**JavaScript against Python, same input:** court within 0.04 px on 10 pictures, ball candidates within 0.45 px, the
network's scores identical, and no disagreement on 39 bounce decisions.
