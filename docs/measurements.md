# Measurements in detail

Back to the [README](../README.md). Everything here is on **simulated footage**: 60 bounces at 21 to 58 km/h, with the cameras moved
every 10 and 2 mm of random tape-measure error in the marker positions. Run `bench.py run`, then `bench.py report` to repeat it.

## What each part adds

| setup | median error, mm | 95% within, mm | worst, mm | true answer inside 95% range | no answer |
|---|---|---|---|---|---|
| **3 cameras, flash** | 1.1 | 3.2 | 3.7 | 95% | 0 |
| 3 cameras, clap only | 1.1 | 3.2 | 3.7 | 95% | 0 |
| 2 cameras, flash | 1.3 | 3.3 | 5.6 | 93% | 0 |
| flash only, ball not used to refine sync | 1.2 | 2.9 | 9.5 | 98% | 17 of 60 |
| no joint fit: triangulate each frame, two parabolas | 2.2 | 10.0 | 13.4 | none given | 0 |

## Our parts against ready-made ones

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
