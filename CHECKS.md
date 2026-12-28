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
