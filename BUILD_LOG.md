# Build log: Tennis Line Detection

Back to the [README](README.md).

## The idea

Big tournaments no longer argue about close line calls. A ring of fixed cameras follows the ball, and a computer shows
where it landed. Those systems are expensive and stay bolted to one stadium. I wanted to know how close three ordinary
cameras could get, if the software did the hard part.

The goal was more than an answer. The program also had to know **how wrong it might be**, and say "too close to call"
when it couldn't be sure.

Everything below was built and tested on **simulated video**: a small program films an imaginary bounce, so the true
answer is always known. A real court will be harder.

## How it works, in everyday terms

Hold a finger in front of your face and close one eye, then the other. The finger jumps against the background, and
your brain uses that jump to judge distance. Two cameras do the same. Each one can only say "the ball is somewhere
along this line of sight". Where the lines cross is where the ball is.

To make that work, the program has to settle a few things first:

- **Where each camera stands**, using printed markers at measured spots on the ground.
- **How its lens bends the picture.** Every lens curves straight lines a little. Filming a printed pattern shows how much.
- **What time it is.** Nobody can press "record" on three cameras at the same instant.
- **Where the ball is** in each frame, to about a tenth of a pixel.

Then comes the bounce. A ball touches the ground for around five thousandths of a second, and at 240 frames a second
the camera usually misses the exact moment. So the program doesn't look for the bounce in a picture. It fits the flight
in and the flight out, and works out where the two must meet.

![Three camera views, the bounce mark and the call](demo/still.jpg)

## What went wrong

### The sunny side pulled the ball sideways

The first ball finder marked pixels that were bright enough and took their middle. Sunlight makes one side of the ball
brighter, so that middle sat one to two pixels towards the sun. Two pixels can be several millimetres on the court.

The fix was to ask two questions about every pixel instead of one: how much of this pixel is covered by ball, and how
brightly is that part lit? Only the first one says where the ball is. The lean dropped below a tenth of a pixel.

### Lining up the clocks

A flash of light gives every camera one shared moment, but only to the nearest frame or so. At first the program missed
the flash completely. Electric lights flicker 120 times a second, and it took that flicker for noise so large that a
real flash didn't stand out. Comparing each frame with the one four frames earlier, rather than its neighbour, fixed that.

The best clock turned out to be the ball. All the cameras watch the same ball, so a wrong clock makes their lines of
sight miss each other. Nudging the clocks until the lines meet brought the timing error to about a twentieth of a
thousandth of a second. Without that step, 17 of 60 test bounces gave no answer at all.

### The program was too sure of itself

An early version gave a "95% sure" range that held the truth only 8 times in the first 10 bounces. For a line judge,
that is worse than being inaccurate.

There were three causes. The simulator drew its ground half a pixel out of place, which no amount of cleverness in the
caller could have fixed. The corners of the ground markers were measured too roughly. And neighbouring frames share the
same small mistakes, so ten frames are not ten independent opinions. With all three handled, the range held the truth in
95% of 60 new bounces.

### The markers were back to front

For a while no ground marker could be read. The simulator was painting them mirrored, as if seen from under the court.
Easy to fix, and a good reminder that the test equipment needs testing too.

### The first replay looked home-made

The first 3D replay drew a flat court and a plain sphere. It was accurate but dull. The net, ball and stadium are now
ready-made models under open licences ([credits](assets/CREDITS.md)). The court lines, the ball's path and the mark are
still calculated, so nothing decorative can move the call. The net model was the wrong height, so it was reshaped
to the rulebook's 1.07 m at the posts and 0.914 m in the middle.

## What it taught

- **Solve for everything at once.** Finding the cameras, then the clocks, then the ball lets each step inherit the last
  one's mistakes. Fitting them together halved the typical error, from 2.2 to 1.1 mm, and cut the worst from 13.4 to 3.7.
- **A third camera helps less than expected.** The typical error is 1.3 mm with two and 1.1 with three. Its real value is
  trust: the worst case fell from 5.6 mm to 3.7.
- **An honest "don't know" is worth a lot.** In 60 bounces there were no wrong calls, and 8 "too close to call". All 8
  were within 7 mm of the edge.
- **A simulator is only as good as its flaws.** Blur, noise, flicker and clocks that disagree had to be put in on purpose.

## What's next

- Real tennis footage from a single camera, the kind people already have. (still open)
- A web page where anyone can drop in a clip. (still open)
