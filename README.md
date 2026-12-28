# CourtEdge

Follow a tennis ball through a rally, step through a missed detection and see how a tracker recovers. The live path processes one frame at a time. The older [offline analysis](RESEARCH.md) can look ahead to reconstruct a completed rally.

**[Download the offline demo](https://github.com/ASRIDK/CourtEdge/raw/refs/heads/main/CourtEdge.html)** and open it in a browser with H.264 playback. In the six-shot simulation, the Kalman tracker follows a bystander instead of the ball. Both frames 092 and 093 look like successful detections to the tracker.

1. Choose **Try a repair**. The ball is invisible on frame 092. Choose **Mark hidden**.
2. Step forward with **›**. On frame 093 the estimate is 588.8 pixels off. Click the yellow ball or enter X 711 and Y 365 and choose **Place**.
3. Export **Reviewed CSV**. Only two rows change. The raw tracker score stays at 93.8%. **Undo** walks back through your changes and **Restore frame** clears a single correction.

![CourtEdge after repairing the bystander error on frame 093](preview.png)

## What deserves attention?

**Next gap** visits the start of each gap. **Next flag** steps through every inferred or missing point and every frame where the selected tracker places the ball more than 16 pixels from another tracker. At that separation the two positions cannot both be within 8 pixels of the same center. Either tracker could be wrong.

On the synthetic example, inspecting all 15 Kalman gap frames exposed **12 of 24** issues. Adding disagreements exposed **20 of 24** in 23 frames. Four hidden-ball estimates still escaped review. For the strongest-spot method, 14 of 22 flags pointed to acceptable frames. [See the counts and limitations](CHECKS.md#manual-review-experiment).

Use **Repair track** at any paused frame. Green marks on the timeline show edits. The original methods, flags, coverage and benchmark stay intact. The edits apply to all methods until reload. **Export before closing** to keep the reviewed positions. No files are sent to a server.

## First run

Python 3.13 was used for the measured runs. Only NumPy and OpenCV are needed for the live tracker. No account, model download, database or API key is required.

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install numpy==2.2.6 opencv-python==4.12.0.88
python3 live.py
python3 live.py --show
python3 make_review.py
```

The first command after installation runs a 252-frame simulation and prints a score. The preview closes with Q or Escape. The last command builds a separate interactive page at `output/Review.html` and requires an H.264 encoder.

## Use your own footage

Choose a stable landscape camera angle and start with 30 fps. Use one uninterrupted shot. The tracker processes a stream without waiting for later frames.

```sh
python3 live.py --video practice.mp4 --show --log output/points.jsonl
python3 live.py --video practice.mp4 --save output/annotated.mp4
python3 make_review.py --video practice.mp4 --out output/session.html
python3 live.py --camera 0 --show
```

Only the final command opens a camera. Output paths must be new. A review embeds up to 900 frames of re-encoded footage, so keep private sessions under the ignored `output/` directory. Camera capture was not tested on a physical device. No external service receives the video.

A log row contains the zero-based frame number and a ball position in input pixels, or null. The status `observed` means a spot contributed to the estimate. The status `coast` means the model bridged a gap. The route score is a heuristic, not a probability.

The browser CSV gives the zero-based frame, seconds, x and y in 1280 × 720 review coordinates, and status. Display frame 093 corresponds to CSV frame 92. A missing estimate is `missing`, a placed point is `manual` and a deliberately suppressed position is `hidden` with blank coordinates. Edited downloads end in `-reviewed.csv`. The CSV contains positions only. Reloading the HTML starts a fresh session.

## What worked on real clips

Three local [TrackNet](https://arxiv.org/abs/1907.03698) clips were kept out of the new tracker’s development. They had been used in earlier offline work. These are regression results on known footage, not evidence of performance on every court. All 591 visible labels count, including missing estimates.

| Method | Within 8 px | Accuracy | No position on a visible frame | p95 tracking time |
|---|---:|---:|---:|---:|
| Strongest moving spot | 64 | 10.8% | 10 | 1.858 ms |
| Path tracking | 440 | 74.5% | 67 | 1.918 ms |
| Path + Kalman | 441 | 74.6% | 63 | 1.988 ms |

The Kalman stage gained **one** correct frame. Its 95th-percentile error on frames with estimates increased from 38.41 to 45.07 pixels. The difference is too small to conclude it improves tracking generally. The historical offline result was 483/591 and uses later frames.

Measurements are from one replay per method on an Apple M5, macOS arm64, Python 3.13.8, NumPy 2.2.6 and OpenCV 4.12.0. The timer wraps the tracker update only. Capture, decoding, drawing, encoding and display are excluded. A physical camera may incur additional latency. [Development results](benchmarks/live-dev.json) · [Evaluation results](benchmarks/live-eval.json) · [Review record](CHECKS.md)

## How the tracker works

1. [Spot detection](live_candidates.py) measures changes in brightness and color against earlier images. Small moving regions compete as possible balls. Local movement helps penalize moving clothes and rackets.
2. [Path tracking](live_track.py) maintains up to 28 competing trajectories. A region can extend an existing trajectory or start a new one. The tracker only reports a location after repeated evidence.
3. [Motion filtering](live_motion.py) estimates position and velocity in each axis. A missing measurement allows up to two extrapolations. Estimated points are never fed back as measurements.

Pass `--mode peak`, `--mode beam` or `--mode kalman` to compare methods. Fixed thresholds and per-frame velocity assumptions limit portability to new angles, lighting and frame rates. Restart after a camera cut. The tracker is not a line judge or a calibrated speed gun.

## Reproduce the benchmark

Use permitted clips from the [dataset mirror](https://huggingface.co/datasets/oweng/tracknet_preprocessd_data). The [preparation script](prepare_samples.py) selects exact games and clips from a local archive. The repository excludes source videos, frame labels, models and private session data.

```sh
python3 prepare_samples.py /path/to/tennis.zip
python3 live_benchmark.py --split development --prefix-check --out output/dev.json
python3 live_benchmark.py --split evaluation --prefix-check --out output/eval.json
python3 -B -m unittest discover -s tests -p test_live.py
```

The replay is scored after inference. Visibility labels 1 and 2 enter the denominator. The prefix check reruns the tracker on shortened clips and requires every earlier estimate to match exactly. Timings and video hashes can vary across encoders.

For the full historical research suite, install `requirements.txt` and use Node 22 or newer.

```sh
python3 -m pip install -r requirements.txt
python3 -B -m unittest discover -s tests
node --test tests/*.test.cjs
```

Media-dependent checks skip on a fresh checkout. The old [market simulations](RESEARCH.md) and [capture utilities](CAPTURE.md) are separate, optional experiments. The live tracker needs neither. For the proposed coaching workflow, see [the pilot plan](PILOT.md).
