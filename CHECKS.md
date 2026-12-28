# Live tracking review

Recorded on 28 December 2026. Development used games 1, 3, 4 and 9. Games 2, 5 and 7 were reserved for the final test of this route. The previous offline tracker had already been measured on the latter clips.

| Pass | Question | Observation or change |
|---|---|---|
| 1 | Can the old detector run live? | It reads two later frames and backtracks. Preserved it and implemented an independent past-only detector. |
| 2 | Can a fresh checkout run tests? | Fixed two media prerequisites that originally raised file errors. Reran the suite in an isolated copy with the originals available. |
| 3 | Is brightness alone sufficient? | The strongest size-weighted spot found only 89 of 749 visible positions in development. Added competing paths. |
| 4 | Why did the first paths fail? | Candidate tracks attached to clothes and other motion. The initial beam found 342/749. Penalizing local clutter and revising the path score brought this to 485/749. |
| 5 | How sensitive is the route score? | Compared 120 sampled combinations of eight parameters on the four development clips. Kept the configuration with 564 correct positions. This creates selection risk on development data. |
| 6 | Can the filter survive a missed spot? | Added independent constant-velocity updates, a two-frame coast limit and a reset. The Kalman variant found 567/749. |
| 7 | Is there any look-ahead? | Truncated each of seven clips at three points and checked all earlier Kalman outputs for equality. Also tested all three routes on shortened synthetic segments. |
| 8 | What transfers to real footage? | The frozen tracker found 441/591 on the three evaluation clips. The path-only variant found 440/591. The Kalman variant’s tail error increased. |
| 9 | Can a reader try it immediately? | Added an original six-shot example with ten deliberately hidden frames. The Kalman route found 227 of 242 visible centers. The synthetic score overstates real performance. |
| 10 | Does the application protect files and handle gaps? | Exercised missing positions, no-overwrite behavior, resets, frame sizes, test log lengths and malformed inputs. No physical camera was activated. |
| 11 | Does the review work at different sizes? | Checked 320, 390, 820 and 1360 px widths. Verified video playback, single-frame stepping, gap navigation, three method selections and all 252 CSV data rows. |
| 12 | Are historical behaviors still covered? | With local fixtures, 185 Python tests and 27 Node tests passed. The clean copy skips ten tests requiring recordings or previous analyses. |

The most useful next check is an unseen outdoor practice recording with independently marked centers. Freeze the current settings first. Report errors around contacts and missed detections separately.

## Manual review experiment

28 December 2026 · [Offline exercise](CourtEdge.html) · [Queue benchmark](benchmarks/review_flags.cjs) · [Browser check](tests/review_browser.py)

The Kalman tracker reproduced 227/242 visible centers within 8 px across 252 synthetic frames. It emitted 237 observations and 12 inferred positions, leaving 3 frames without estimates. Two adjacent observations captured the wrong object. The ball was hidden on display frame 092 and the tracker missed the visible center by 588.8 px on frame 093. A gap search skips both.

The new queue compares the selected output with each available alternative. It flags separations **over** 16 px, plus all inferred and missing positions. It reads no reference labels. Counts use each frame once, including every frame within each gap. The benchmark scores the queue afterward. It counts a missing or inaccurate visible point and any estimate during a known occlusion as issues for manual review. A hidden estimate can be a reasonable extrapolation. This inspection rule is separate from tracker accuracy.

| Method | Queue | Frames to inspect | Visible issues caught | Hidden estimates caught | Extra checks | Issues missed |
|---|---|---:|---:|---:|---:|---:|
| Kalman | Gaps | 15 | 7/15 | 5/9 | 3 | 12 |
| Kalman | Gaps + disagreement | 23 | 15/15 | 5/9 | 3 | 4 |
| Path | Gaps | 15 | 7/15 | 6/10 | 2 | 12 |
| Path | Gaps + disagreement | 23 | 15/15 | 6/10 | 2 | 4 |
| Strongest spot | Gaps | 2 | 1/3 | 0/9 | 1 | 11 |
| Strongest spot | Gaps + disagreement | 22 | 3/3 | 5/9 | 14 | 4 |

The Kalman queue adds eight checks and finds eight more issues. On the strongest-spot route it adds twenty checks for seven more issues. The trackers can agree on the wrong object. This is one synthetic example, and the behavior on a new recording remains unknown.

```sh
node benchmarks/review_flags.cjs
node --test tests/review*.test.cjs
python3 -B -m unittest discover -s tests -p test_review.py
# Optional UI test with Python Playwright and local Chrome
python3 -B tests/review_browser.py
```

In offline Chrome at widths 320, 390, 820 and 1360 px, a scripted repair changed only CSV frames 91 and 92, persisted across method switches and undid back to the original bytes. The browser ignored attempts to place points mid-seek and during playback. A single-frame review and a 120-frame review built by passing synthetic footage through the local video path also accepted and undid edits.

On an Apple M5 with Chrome 159, three automated runs from opening the editor through CSV download took 2.02, 2.09 and 1.98 seconds. Each script already knew which 24 frames to edit and the correct answers. Each checked the entire export against 15 placed points, 9 suppressed estimates and 228 untouched rows. This measures browser and automation overhead. Human review time remains unmeasured.
