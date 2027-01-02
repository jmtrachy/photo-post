# Which detection model to use

Issue [#13](https://github.com/jmtrachy/photo-post/issues/13).

**YOLO26 size l, at 1280 px.** It found nearly everything that the largest size did, in half the time.

## What was compared
94 consecutive photos from one indoor game (`DSC_1118`–`DSC_1211`), read from copies, as 2048 px previews. Run on an M4 Pro with PyTorch 2.16 on the GPU (`mps`), 16 photos at a time. "Found" means a confidence of at least 0.25. Boxes of two sizes were paired one to one where they overlap by more than half. A box of x without a partner counts as missed, though not every box of x is right.

| Size | File | Time per photo | 1,500 photos | People found | Balls found | Missed of what x found |
|---|---|---|---|---|---|---|
| m | 44 MB | 55–61 ms | 1.5 min | 713 | 95 | 31 people, 6 balls |
| **l** | 53 MB | 66 ms | **1.7 min** | 732 | 96 | 17 people, 3 balls |
| x | 119 MB | 135 ms | 3.4 min | 736 | 96 | – |

- Size l costs about 15 seconds more per game than m, and misses about half as many of x's people.
- Half precision found exactly the same boxes with x and was about 20% faster. It isn't used, because l is fast enough without it.
- The GPU and the CPU gave the same boxes on the 8 photos tried. The CPU took 184 ms per photo with size m.

## What it looks like
On 12 of the photos, spread over the set, the boxes were checked by eye with size x, and on 6 more pictures drawn from what size l stored. All the players in play and the ball were boxed, including partly hidden players. People on the sideline are boxed too, so choosing the primary subject ([#17](https://github.com/jmtrachy/photo-post/issues/17)) has to tell them apart.

Of 24 boxes between 0.05 and 0.25 from size l, most were wrong: blurred round things in the background taken for a ball, or equipment taken for a person. A few were real, such as a mostly hidden player. They are stored anyway, down to 0.05, so that each later check can choose its own limit.

## Not verified
- Outdoor games, other light, and a ball far away or in the air against the sky. These were all from one indoor game.
- How often something is missed, which needs photos labelled by hand.

To check another game by eye, run `uv run tools/draw_detections.py <game folder> <new folder>` after `photopost run`.
