# Film your own bounce

Back to the [README](../README.md). Nobody has tried this on a real court yet, so treat the first result as a test.

You need two or three phones on tripods, a printer, a tape measure and a torch.

1. Run `.venv/bin/python board.py` or use the files in [`print/`](../print). Glue the lens board to something flat and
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
