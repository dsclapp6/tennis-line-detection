# Build log: Tennis Line Detection

Back to the [README](README.md).

## The idea

Big tournaments no longer argue about close line calls. A ring of fixed cameras follows the ball, and a computer shows
where it landed. Those systems are expensive and stay bolted to one stadium. I wanted to know how close three ordinary
cameras could get, if the software did the hard part.

The goal was more than an answer. The program also had to know **how wrong it might be**, and say "too close to call"
when it couldn't be sure.

The first part of this log was built and tested on **simulated video**: a small program films an imaginary bounce, so the true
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

![Three camera views, the bounce mark and the call](multicam/demo/still.jpg)

## What went wrong

### The sunny side pulled the ball sideways

The first ball finder marked pixels that were bright enough and took their middle. Sunlight makes one side of the ball
brighter, so that middle sat one to two pixels towards the sun. Two pixels can be several millimeters on the court.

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

The first 3D replay drew a flat court and a plain sphere. It was accurate but dull. The net and ball are now
ready-made models under open licenses ([credits](multicam/assets/CREDITS.md)). The court lines, the ball's path and the mark are
still calculated, so nothing decorative can move the call. The net model was the wrong height, so it was reshaped
to the rulebook's 1.07 m at the posts and 0.914 m in the middle.

### A fast serve was invisible

Later tests tried something the first 60 bounces had not: serves at 170 to 195 km/h. The program gave no answer for any
of the four. A line in the tracker refused to follow a ball that moved more than 90 pixels between two frames. That limit
was meant to keep it from jumping to other yellow things, and a serve simply moves further than that.

Raising the number would have rescued three of the four, but the last one then locked onto stray yellowish blobs. So the
limit went away. The tracker now looks at whole paths and picks the one that moves most like a ball: nearly straight,
evenly spaced, with at most a sharp turn or two. The size of the jump no longer matters. All four serves were then
called correctly.

### The margin trusted a formula too much

How wide a mark the ball leaves comes from a formula, not a measurement. The margin of error ignored that. When the
tests used a mark 20% smaller than the formula says, the stated range held the truth only a third of the time. The
margin now allows for the formula being wrong, which makes it wider for hard, slanting hits that leave a long mark.
Repeated over 60 bounces, the range held the truth 93% of the time. The cost is honesty about very close balls: under
7 mm from the edge, the program now almost always says "too close to call".

### The stadium had a football goal in it

The first replay used a ready-made stadium photo as its background. Look closely and it was a football ground. The
replay now stands on a fenced public court, and it opens by showing the idea: three cameras, three lines of sight,
meeting at the ball.

## One ordinary video

Three cameras and printed markers are a lot to ask. Most people have one clip, filmed from behind the court. So the
second version of this project was a web page that called the bounces in a clip like that, and ran entirely in the browser.
It has since been replaced.

With one camera there is no second line of sight. Two other facts fill the gap. Every tennis court has the same
measurements, so the painted lines show where the camera stands. And a ball in the air can only fall one way, so the
shape of its path shows how far away it is.

It is far less exact. Three cameras give millimeters. One broadcast-style clip gives centimeters on the near side, and
sometimes more than a meter on the far side, where the ball is only a few pixels wide.

### The first version saw ghosts and missed balls

A small neural network scores everything in the picture that could be a ball. A second step joins the best guesses into
one path. On real matches the network ranked the true ball first about nine times in ten, and the second step kept
throwing it away for moving too freely. Now the network's opinion counts for more. Together with the next fix, that raised the
bounces found on the practice clips from 146 of 260 to 220.

### Hits looked like bounces

A player near the camera hits the ball, the path turns sharply, and in the picture that looks just like a bounce. The
fix was a rule of the game, not better math: between two bounces, someone has to hit the ball back the other way. The
page now keeps the set of bounces that could all happen in one rally.

### The margin was too small

Measured against hand-marked matches, the real error was about twice what the first margins said. They are now almost
twice as wide, set on the practice matches and then checked on matches the program had never seen.

The program was tuned on five matches and scored once on five it had never seen. It found 219 of 263 bounces there,
reported 6 that weren't, and put the typical landing spot 10 cm from where a person had marked it. That mark is a click on the video, placed with the
program's own idea of where the court is, so a mistake in finding the court would not show up in the 10 cm.

### The page was about the program

The first page explained itself at length: four numbered steps, a list of limits, two panes side by side. The new one
asks a question, drops a ball on a line, and answers. Everything it used to explain is in the README.

### Half a file

A tester gave the page a clip that had stopped copying halfway. It worked on it for 52 seconds, found one bounce, and
never said anything was wrong. A video file lists its own length near the start, so the page now compares that with what
is really there, and says "It's damaged" in about a tenth of a second. The Python program got the same treatment: a missing
folder, a broken settings file or a damaged video now gets one plain sentence.

### A ball that was really out

All four balls in the first sample rally landed in, so nobody saw the page say "Out". The rest of the same filmed match
was searched with the program exactly as it was. It called 11 balls out. Six had a small enough margin to be worth checking by eye: one
was a real shot, three were a player bouncing or tapping a ball between points, and two were the same serve toss, which it took for a bounce.
The real one is the sample now: a return that floats wide, 86 cm out, give or take 21. The scoreboard in the
film gives the point to the other side.

### Real close calls

The page's game was a drawn ball, and the user called it a terrible example. The point of the project is to take a video
of a really close bounce and let people go through it slowly in 3D. So the page now opens on real clips: watch, call it,
look again in a held 3D view, then see the answer.

The hard part was honesty. One broadcast-style camera is about 10 cm off at best, so the answers could not come from our
own program. The 2026 US Open films by Oleg Yunakov (CC BY-SA 4.0, 4K at 60 frames a second) were the way in: that event
used electronic line calling, and the net posts glow red on every out call. Dark posts and play going on means in. I first
tried reading the umpire's calls from the sound, but the speech recognizer invented words on quiet clips, so sound is not
used. An automatic red-light finder missed a lit post too, so every light was checked by eye.

Five bounces looked as if they touched the line. Measuring them on the 4K frames, with the page's own camera and flight fit,
cut that to three. In two serves the frame I had picked as the bounce showed the ball on the service line, but the ball's
path turned two frames earlier: it had already landed 1.7 m inside and was in the air above the line. The same trap makes
all three remaining balls look closer than they are: in 3D they are 48 cm in, 27 cm out and 26 cm out. The last one's fit
is loose enough that the page says our 3D can't tell, and the round keeps that rather than being nudged.

Smaller fixes on the way: the ball finder took the ball's shadow as part of the ball, which pulled every mark towards the
camera, so it now keeps only the bright part. A fast second click during the big IN/OUT wipe could cancel the next wipe
and leave the page stuck; the newest wipe now owns the screen.

## Film of real bounces, with the answer in the clay

The page above still had a weak spot: the closest ball was 26 cm from the line, and the 3D could not settle the calls.
The point of the project is a really close call that a visitor can walk around in slow motion. So the page was rebuilt
from nothing around two stock films of tennis balls dropping onto a clay court. They are 4K, sharp, sunny, and some of the
balls land on the line. Best of all, clay keeps a mark, so there is an answer that does not come from my program.

### The sun is the second camera

One camera cannot tell a small near ball from a big far one. But in bright sun every ball also has a shadow, and the
sunlight arrives from one known direction. A ball and its shadow in one picture fix the ball in space, the way two
cameras would. The two sidelines, 1.37 m apart by the rules, set the scale. The cameras, the sun, the ball size, the
width of the line and every flight are solved together.

The films play at 25 frames a second, but the balls fell far too slowly for that. Gravity says they were shot at 50, so
the clips on the page are played at 50.

### Which ball?

Several balls fall at once, and at first the program paired balls with the wrong shadows. Now four rough clicks per bounce
say which ball is meant. They only choose the ball. The fit replaces them with outlines it finds itself.

### Saving the answers before looking

The measured gaps were written to a file before the marks in the clay were measured. The gaps have stayed within 1.5 mm
of that file. Several things about the check still need saying:

- The first plus-or-minus values were wrong. They included test fits that used only the ball or only the shadow, and
  neither can fix a position alone. I changed how the plus or minus is worked out, once, before measuring the marks. The gaps
  did not change.
- I had already seen the dust fly up in the film, and by eye I thought two of the balls had missed. I was wrong: I had
  taken the dust's shadow for the dust. The lasting marks showed that both had touched, as the fit had said.
- I changed the way the marks are measured twice after seeing results. For ball I the "after" frames had another ball
  in them, which put the mark 45 mm away, so I chose clear frames for balls H and I. And a small change along the whole length of
  the tape pulled the marks towards it, so what is the same all along the line is now taken off for every ball.

So the marks are a check made afterwards and not a blind test.

One bounce was dropped. Its shadow fell partly in shade, and its plus or minus came out at 36 mm. A resting ball that
helps to place the camera was dropped too, because its shadow ran into a bigger one.

### The error was too small

The fit gave its own plus or minus for each ball, 4 to 7 mm. For a while I thought all eight marks agreed with the film
within 7 mm. That was wrong: ball I's mark is 8.8 mm away, and two of the eight marks fell outside the fit's own range.

The error now comes from the marks. They differ from the film by 4.2 mm (root mean square), which with only eight balls
makes a 95% range of 10 mm. The marks are uncertain themselves. Measuring them again from half the frames, or from a shifted
search window, moves them by about 4.4 mm. That is as large as the differences, so subtracting it would have
left almost nothing. I left it in. The fit itself was not touched.

One rule then gives every verdict. Beyond the error is a clear call, between half the error and the whole error is "probably",
and less than half is too close to call. Ball I, 7.9 mm off the line, came out as "probably out". Its mark is too faint and
too close to the tape to settle it, and the page says so.

### A clear miss

Eight balls gave six touches and two hard calls, so nothing on the page ever plainly missed. I went through every bounce
in both films for one that landed a little further out. Only one could be measured, and it is 10 cm from the line.

Its mark took several tries. The ball's own shadow crosses the spot, and the search kept finding the shadow, about
50 mm away. Leaving out shadowed pixels put the mark 2 mm from the film's answer. I was looking at the results while doing that, and
the mark is weaker than other changes near it, so it proves little. This ball has no part in setting the error, and a miss
of 10 cm is not in doubt.

### One bounce per clip

The ring on the page left the ball near the ends of some clips. The fitted flight has one bounce in it, and the balls kept
bouncing. Each clip now stops short of the bounce before and the bounce after. That also makes the question clear, since
only one landing is shown. Ball 5 was bouncing so low that its clip lasts a fifth of a second.

### What a stranger could not find

Someone who had never seen the page tried it. They hunted for the moment of contact with the slider, did not know what my two
black circles meant, and thought 33 mm looked wrong. So there is a "Landing" button now, and the answer stops there. The
circles are gone. A dimension line runs from the edge of the line to the edge of the flattened patch, with the 10 mm error as a
light band. For a ball that touched, the number runs to the far side of the patch, which is why it is bigger than it looks at first.

### Tidying up

The old page read a visitor's own clip in the browser and was about 10 cm off at best. That is no use for a close call, so
it is gone, along with its ball-finding network. The several-camera program in simulation is still here, in
[`multicam/`](multicam). Everything in this log before "One ordinary video" is about that one.

## What it taught

- **Solve for everything at once.** Finding the cameras, then the clocks, then the ball lets each step inherit the last
  one's mistakes. Fitting them together halved the typical error, from 2.2 to 1.1 mm, and cut the worst from 13.4 to 3.7.
- **A third camera helps less than expected.** The typical error is 1.3 mm with two and 1.1 with three. Its real value is
  trust: the worst case fell from 5.6 mm to 3.7.
- **An honest "don't know" is worth a lot.** In 100 bounces, serves included, there were no wrong calls and 24 "too close
  to call". All 24 were within 7 mm of the edge.
- **A simulator is only as good as its flaws.** Blur, noise, flicker and clocks that disagree had to be put in on purpose.
- **Look for an answer you did not make yourself.** The marks in the clay showed that my own error
  estimate was too small.

## A scorecard

The page asks for a call twice, at full speed and after the replay, and forgot both when you moved on. It now keeps them, on one ruler with every measured landing. Balls too close to call are drawn but not scored, because there is no right answer to compare with.

## The 3D view was mostly empty

A first-time visitor said the 3D replay had no ball in it. They were right: the camera was fixed 40 cm from the landing spot, so the ball was in view for about two frames of film. The camera now stands back while the ball is high and moves in as it lands, and a thin line shows the measured flight for six frames each way. From far back the photographed patch of court looked like a small mat, so it now repeats along the line in mirror image. Only the middle 60 cm is the real spot, and the answer is only ever shown there.

## What's next

- One fixed camera with a fast shutter at a real match, with served balls. (still open)
- Three real cameras on a real court. (still open)
