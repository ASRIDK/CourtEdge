# CourtEdge capture guide

[Open Sessions](output/Research.html#sessions) to review saved recordings. Select a session, then drag the slider or use the arrow buttons. On a public recording, the chart follows the first player named on the two books. Each score button opens the first snapshot that had that update available before polling. **Export session** saves the selected review as JSON.

## What the recording showed

The [local rehearsal](output/Research.html#sessions/1797510157852-ef4126da) played the test reel at 30 fps. It recorded 973 frames and generated 65 synthetic price snapshots at half-second intervals. Of 46 usable motion readings, 42 were active and four were quiet. The median age of the sampled frame at the start of those polls was 105 ms. The detector withheld a reading on 19 snapshots. Playback timing cannot recover the original match time. Test prices are excluded from public sessions and trading research.

The public sample on 17 December 2026 covered four fixtures in five runs. A short repeat of the Limoges fixture found it had already ended. Automatic selection now refreshes individual events before choosing one.

| Recorded fixture | Polls | Passed quote checks | Later bid observations |
|---|---:|---:|---:|
| [Ma RuoXi vs Andre Lukosiute](output/Research.html#sessions/1797510232396-34846825) | 42 | 22 | 6 |
| [Anna Snigireva vs Anna Kartseva](output/Research.html#sessions/1797510057017-23f7b3c9) | 45 | 36 | 25 |
| [Lavinia Luciano vs Maria Andrienko](output/Research.html#sessions/1797509816365-b16687e1) | 44 | 25 | 16 |
| [Shuai Zhang vs Vendula Valdmannova](output/Research.html#sessions/1797509790172-f8f3354e) and [repeat check](output/Research.html#sessions/1797510037236-d4aa1243) | 20 | 0 | 0 |
| **Total** | **151** | **83** | **47** |

Median polling time was 351 ms. Of the excluded observations, 49 had timing warnings, 17 had a one-sided book and two reported the match had ended. In 43 timing warnings a source clock was ahead of local receipt. Network delay and differences between clocks limit what can be inferred about the order of events.

Point streaming was added during the experiment. Two fixtures yielded six messages. During Ma–Lukosiute the point stream reported 5–2 while the event snapshot still showed 5–1. All 13 polls with a recent point message in that recording disagreed. These polls can still show recorded prices, but a disagreement blocks a video link. No public run had matching video, so this sample cannot measure a predictive advantage from court movement.

## Record a bounded session

Use Python 3.13 with the packages in [requirements.txt](requirements.txt). Commands run from the project directory. A local demo needs the validation clips and the trained motion threshold in [vision-study.json](output/vision-study.json). The existing test reel can be regenerated with `python3 tests/make_reel.py`. The archive workflow in the [README](README.md) produces the motion threshold.

```sh
python3 courtside.py --demo
python3 research.py
```

For a public run, list candidates and select the first still-live match by Kalshi volume. Alternatively, pass the event ticker and slug printed by the list command to `--match`. The recorder only reads public exchange data. It requires no account. Each run stops after the chosen poll count or when the match ends or its identity changes.

```sh
python3 courtside.py --list
python3 courtside.py --auto --rounds 42 --interval 3
python3 research.py
```

The default is 12 polls three seconds apart. A slow request can delay the next poll. Polls never overlap. Rebuild and reopen the dashboard after a run. Opening the dashboard starts no background recording.

## Clocks and data quality

- Each poll requests the [Kalshi book](https://docs.kalshi.com/api-reference/market/get-market-orderbook), both [Polymarket books](https://docs.polymarket.com/api-reference/market-data/get-order-book), venue status and the two events concurrently. The recorder rechecks the player order, event, ticker, exchange, outcome tokens, condition, slug and available game ID. A scheduled start alone cannot confirm play.
- The [Polymarket sports WebSocket](https://docs.polymarket.com/market-data/realtime-data) supplies independent updates. The recorder matches the exact event slug, checks the game ID when present and retains home and away side labels. The feed can omit player names. A message receipt time measures when CourtEdge saw the update. The actual point may have happened earlier. The event metadata timestamp is not a point timestamp.
- Quote checks require confirmed book identity, open trading, reported live state and a score, two-sided books, a poll of at most five seconds, local clock drift at most 250 ms and Polymarket book times no later than their receipt and at most five seconds old at poll completion. Kalshi did not supply an order book source timestamp. Local receipt times remain available. Passing these checks says nothing about settlement equivalence or trade execution.
- A later observation uses the first request starting five to seven seconds after the first poll completed. Intermediate quote checks must pass. Gaps larger than the requested interval plus one second break continuity. The report includes the response time and displayed bid size. This diagnostic never creates a fill.
- A video link also requires a score message received within ten seconds before the request, agreement between both reported scores, and a valid frame processed before the request. The oldest plausible frame time must be within two seconds. A missing, stale or invalid sample cannot be replaced with a prior quiet reading. Later feed interruptions do not erase already recorded samples.

## Optional continuous input

The local test is self-contained. For a future authorized direct HTTPS video stream, use `python3 courtside.py --match EVENT SLUG --feed data/recordings/feed.json --rounds 42 --interval 3`. Use the fixture identity from a public run's `meta.json`. Set `source` to a direct video URL and include `ticker`, `slug` and `gameId`. For fixtures without a game ID use the exact `condition` instead. Keep private feed configuration under the ignored `data/recordings/` directory.

Without a verified clock, the video is available for receipt-time review only. For verified continuous footage additionally provide `verifiedContinuous` set to true, `firstFrameUtcMs` for the first decoded frame and a nonnegative `clockErrorMs` bound. Do not substitute the scheduled start or the connection time for a frame timestamp. The decoder requires a constant rate of 5–240 fps and checks every presentation timestamp. A discontinuity greater than two milliseconds from nominal timing ends video acquisition. H.264 recording requires an OpenCV build with an encoder. The capture stores video without audio.

Live HTTPS input was tested with a mocked source backed by a real local clip. The public runs used scores and prices only. No external tennis video was recorded.

## Output

Each run gets its own directory in [output/sessions](output/sessions). The recorder writes metadata, full book levels and receipt times in `books.jsonl`, and available point messages in `scores.jsonl`. A video run also writes `court.mp4`, `frames.jsonl` and `video.json`. The viewer checks the recording identifier and both file digests. Source URLs are omitted from the session files. A final incomplete log line is ignored. The compact [sessions.json](output/sessions.json) contains the reviewed snapshots. Sessions stay local and separate from the historical paper ledger.

Run `python3 -m unittest discover -s tests -q`, `node --test tests/paper.test.cjs` and `npx playwright test tests/replay.spec.js --output=/tmp/courtedge-tests` to verify the project.
