# CourtEdge · Tennis vision and market research 0.11

This is the original research log. Links under `output/` refer to locally generated reports. Recordings, account configuration, trained models and databases are excluded from the repository. No existing jobs or services are installed by a checkout. See the [current guide](README.md) for a self-contained synthetic demo.

## Execution risk

**[Open the order book replay](output/Execution.html)** · **[Method and controls](EXECUTION.md)** · **[Forecasts](output/risk/history.json)** · **[Recorded exit tests](output/risk/depth.json)**

Select a recording and use **First forecast** to compare the estimate saved during capture with the later paper replay when available. Change **Regular** to **Stress** to see how latency, queue size, slippage and fees affect the result. The hourly recorder uses verified Kalshi order book streaming when enabled. It falls back to public snapshots when the signed connection cannot start.

The risk study runs independently of the registered Challenger rule. It predicts three outcomes for five contracts per side and checks the cost of closing an unmatched position. The local test reel stays separate. All results are simulations.

The **Resting hedge** study measures what happens if the original unmatched order remains available for one additional minute. The scheduled job also handles [quiet monitoring](LOOP.md#quiet-monitoring). Only a reproducible pass in the registered experiment requests a local notification.

## Hourly paper research

**[Open the research loop](output/Lab.html)** · **[Method and controls](LOOP.md)** · **[Latest cycle](output/lab/latest.json)**

The local job replays public Kalshi Challenger matches hourly while this Mac is awake and logged in. It reviews unmatched contracts and fees, learns which quotes to skip and locks one experimental rule for 30 future matches. Only those future batches can pass the research checks. An incomplete result stays unknown. No trading account, live orders or automatic increases in size are involved.

Run `python3 research_loop.py --status` for progress or `python3 research_loop.py --pause` to pause. The original paper replay and capture commands also produce their own reviews. Local video stays separate from the public market study.

## Capture sessions

**[Open the local replay](output/Research.html#sessions)** · **[Review Ma RuoXi vs Andre Lukosiute](output/Research.html#sessions/1797510232396-34846825)** · **[Capture guide](CAPTURE.md)** · **[Session data](output/sessions.json)**

Use the slider to inspect the last motion sample available before a snapshot. The test reel pairs 973 local frames with 65 synthetic snapshots. Court motion was usable at 46 of them. The real market sessions are separate. Select a public recording to inspect both venues or jump to a score update.

On 17 December 2026, five short public runs across four fixtures recorded 151 snapshots. Of these, 83 passed the quote checks and 47 had continuous coverage through a later Kalshi bid request. No public recording had matching video. No orders were placed.

## Earlier market research

**[Research review and sources](benchmarks/v08/README.md)** · **[Market watch](output/Research.html#markets)** · **[Paper replay](output/Research.html#paper)**

The replay now evaluates all 124 qualifying minutes before looking for an exit price. The 115 priced minutes lost $18.33 in the baseline. Nine lack a next quote, so the complete result is unknown. The market watch flags different settlement language on 91 of 129 comparable price observations. No observed pair had a positive modeled gap after costs.

## Can waiting rescue a losing position?

**[Open the guarded replay](output/Research.html#paper)** and select **Inspect recoveries**. The first panel shows what the guarded simulation would have allowed. The chart and ledger below it show the baseline that quotes every qualifying spread. The guarded simulation starts with a $10 loss budget. Changing the budget affects only the guarded and market-only comparisons.

Of the 54 losing baseline exits with unmatched contracts, 52 had another consecutive minute available. With the same quantity and no new orders, **one of those 52 recovered to break-even or better**. Ten improved, eight worsened and 34 were unchanged. On that same subset, immediate exits totaled −$18.7620 after fees. Exiting one minute later totaled −$19.2222. Each comparison replaces the first hypothetical exit and fee with the later one. These are isolated alternatives and can overlap. They cannot be combined into an executable portfolio.

The guarded model made **zero entries**. No recording with verified timing matched the market sample. The market-only comparison also made zero entries. It skipped 69 windows for insufficient history and 55 for lack of a positive result under the entry test. Abstaining gives no evidence that the filters can select profitable trades. Future losses are possible.

### Rules used by the simulator

1. Use a single open position, a fixed order size, and a cumulative loss budget per run. Reserve the cost of the more expensive leg plus a conservative estimate of both maker fees and rounding. Skip orders outside the remaining budget. Profits never replenish it. This bound assumes the model's fee schedule and 0.01-contract precision. It makes no guarantee about live trading.
2. The main rule requires a quiet recording of the same fixture, available by decision time and no more than two seconds old. Missing, stale, future or active footage blocks entry. The separate market-only comparison omits this requirement.
3. Use prior baseline windows that had a fill, including skipped opportunities, grouped by the whole-cent part of the spread. Exclude the current ticker and all windows whose two-minute evaluation horizon has not elapsed. Require 20 or more filled windows from at least three other fixtures and a positive combined result after dropping the most profitable fixture. These thresholds are research assumptions chosen after inspecting the original study. They need validation on new matches. A missing outcome in the relevant earlier group blocks an otherwise positive decision.
4. An exception can use a recovery history from the same group. At least 20 earlier losing residuals across three or more other fixtures must have complete follow-ups. A majority must reach break-even or better after waiting and the combined delayed result must remain positive after dropping the best fixture. The all-fill entry test must pass for immediate exits or for the strategy allowing a single extension. The position can only be extended when the current net exit is negative, inventory remains and the video requirement still passes. No averaging down or extra contracts. Exit at the following close. An unpriced extension stops new entries and makes the guarded total unavailable.

The exported JSON contains all qualifying minutes in `candidates` as a count. The priced subset appears in `rows`, with its net in `net`. The `unresolved` array lists each unpriced candidate and the missing data. The full baseline result in `baselineNet` stays null if any candidate is unpriced. Both policies decide on every candidate. When a policy would enter and the outcome is unavailable, the policy stops entering and its total becomes null. Skipped candidates carry zero policy exposure. The guarded result is in `guard.net` and the market-only result is in `guard.marketOnly.net`. Selecting a match scopes results and decision counts to that fixture. The loss budget and entry history still cover all fixtures.

### Court motion experiment

In the [match library](output/Research.html#archive), select an **Active** or **Quiet** timestamp. The video seeks to the decision frame. The annotation shown alongside it answers whether a swing or serve followed in the next second. The clips and labels here are for noncommercial research and are separate from the market history.

[The detector](vision_guard.py) tracks image features at about five samples per second on 256 × 144 frames. It follows the projected sidelines, with a 15% court-width buffer on each side for lateral movement. It subtracts approximate camera translation and takes the mean speed of the five fastest tracked features on each side, then the median across three trailing intervals. The larger value is the motion score. It uses only frames available through the current sample. The score is a visual activity measure in pixels per second. It can pick up spectators or camera motion and cannot measure player intent or physical speed.

The threshold of 13.35 px/s maximized sensitivity minus false-positive rate on the training clips. The [evaluation](output/vision-study.json) covers all 592 clips, with usable samples from 503. On two held-out matches, 1,037 of 1,805 one-second samples were usable. Of 511 high-motion samples, 297 had a serve or swing within a second (58.1%). Of 526 low-motion samples, 197 did (37.5%). Labels are used only for training or evaluating the motion threshold. This experiment does not establish a relationship to execution risk.

Run `python3 vision_guard.py` after preparing the film archive, then `python3 research.py` and `node simulator.js`. For an optional time-aligned study, place a continuous constant-frame-rate recording and an `alignment.json` array under `data/recordings/`. Each entry must include the exact `ticker` and `label` from the paper input, relative `file`, lowercase `sha256`, `verifiedContinuous` set to true, and integer `firstFrameUtcMs`, `availabilityDelayMs` and `clockErrorMs`. The first timestamp is the UTC frame origin in Unix milliseconds. The delay must include feed and processing latency. The error bound is added before a signal becomes available. The program checks identity fields and file digest. For market alignment it also reads every decoded presentation timestamp, including skipped frames. It rejects missing or non-increasing timestamps and drift greater than two milliseconds from the declared constant frame rate, measured from the first decoded frame. Capture timing and absence of edits require independent verification. Edited highlights cannot establish that alignment.

**[Open the paper trading replay](output/Research.html#paper)** in Chrome. Try **Exposed at exit** and select a minute. The replay shows the limit prices, which historical trades would have reached those orders under the model, and the estimated cost to close the remaining position. The slider follows the cumulative result. Changes to entry spread, size, delay, queue or slippage recalculate the study. A match selection preserves decisions across the full timeline. The minute filter changes only the display. **Export replay** saves the entire current scenario with its settings, fill timestamps, source trade IDs and fee breakdown.

## What happened when we tried to capture the spread

The initial test used one Kalshi ATP contract for each of ten matches from 10–13 December 2026. Out of 1,606 two-sided quote closes, 1,507 had valid quotes exactly one minute later. The other 99 include the last available observation of each match and gaps in coverage. All 1,507 following minutes matched the published trade volume. The archive contains 35,453 unique on-book [public trades](https://docs.kalshi.com/api-reference/market/get-trades), of which 34,888 fall in those consecutive minutes. Some observations can precede play.

The baseline posts up to ten contracts per side at a spread of at least 2¢. It assumes a one-second entry delay, 50 contracts ahead at each limit and 1¢ of adverse slippage per unmatched contract at exit. Of 124 qualifying minutes, 115 from nine matches could be priced. Two matches accounted for 63 priced minutes. The table covers the priced subset. The figures describe scenarios for this sample, with no live orders or account access.

| Assumptions | Windows with a fill | Balanced at exit | Exposed at exit | Simulated net |
|---|---:|---:|---:|---:|
| Baseline | 61 | 7 | 54 | −$18.33 |
| Zero exit slippage | 61 | 7 | 54 | −$13.01 |
| First in line at each price | 79 | 10 | 69 | −$20.43 |
| Require a trade through each limit | 24 | 4 | 20 | −$9.06 |
| Instant entry, first in line and zero slippage | 84 | 12 | 72 | −$15.93 |

With the baseline settings, the spread narrowed to 1¢ in 50 windows. Seven ended balanced, 22 left unmatched inventory and 21 had no fill. The modeled net for those 50 alone was −$9.07. Across all 115, 70 matched pairs earned $1.40 gross. Exiting 531.66 unmatched contracts cost $9.4166 before fees. Estimated maker fees of $2.4016 and exit fees of $7.9150 brought the [baseline result](output/paper-study.json) to **−$18.3332**. The different scenarios take different amounts of risk. Comparing their dollar totals alone cannot identify a profitable strategy.

### Execution model and limitations

1. At each eligible minute close, quote YES at its bid and NO at 100¢ minus the YES ask. Each window starts flat. Only the starting quote determines the spread threshold. A trade strictly through either limit during the delay cancels both simulated orders. Queue position at arrival is assumed independently on each side.
2. A NO taker can fill a resting YES bid. A YES taker can fill a resting NO bid. Trades at the limit consume the assumed queue first. A trade strictly through a limit clears the queue. The stricter option ignores trades exactly at the limit. Each fill occurs at the resting limit and cannot exceed either the observed trade quantity or the unfilled order quantity. Partial fills retain their fractional size. A change in the quote alone never fills an order.
3. Cancel remaining orders at the next minute boundary. Credit the spread on paired quantities and value unmatched contracts at their new bid less slippage, floored at zero. This assumes an immediate exit with adequate depth. The actual order book, queue, cancellations, trading interruptions, latency and the effect of inserting these orders are unknown. Missing next quotes leave the baseline return unknown. Reporting only the priced subset can bias results. No match outcomes or retrospective vision features enter the strategy.
4. Apply the [Kalshi fee formula](https://kalshi.com/docs/kalshi-fee-schedule.pdf) using the [ATP series](https://external-api.kalshi.com/trade-api/v2/series/KXATPMATCH) fee assumptions of 1.75% for resting fills and 7% for exits, each times quantity × price × (1 − price), using [direct-member rounding](https://docs.kalshi.com/getting_started/fee_rounding). Round the trade fee up to $0.000001, align the signed cash change down to $0.0001, and carry rounding credits across fills of the same order. Model a residual exit as one sale. Other account types or fragmented exits can produce different fees. Drawdown uses the combined result at each minute close. There is no modeled starting balance, leverage, capital constraint or return percentage.

### Rebuild or adjust the simulation

The dashboard works offline with the prepared data. To rebuild with Python, curl and Node 24, run the following commands. If starting with an empty database, first collect recent closes with `python3 markets.py --limit 0 --history 10`.

```sh
python3 markets.py --tape
python3 research.py
node simulator.js
python3 -m unittest discover -s tests -q
node --test tests/paper.test.cjs
```

The collector fetches each contract's trade history using pagination, excludes block trades, checks direction and removes duplicate IDs. Complete compressed trade files in `data/tapes` are reused. The simulator and trade files stay local. The dashboard and Node program use the same [simulation code](simulator.js). The command writes `output/paper-study.json` and accepts a JSON settings object. For example, `node simulator.js '{"size":50,"queue":250,"delay":3000,"spread":3,"slip":2}'` replaces that report. Run `node simulator.js` again to restore the baseline. Delay is in milliseconds. Spread and slippage are in cents. Set `strict` to true for trade-through fills only.

The [reconciled input](output/paper-input.json) stores Unix seconds for window starts. Within a window, trades contain elapsed microseconds, YES price in $0.0001 units, quantity in hundredths, taker outcome and trade ID. In the exported study, prices keep the $0.0001 unit, quantities use whole or fractional contracts, and cash flows use dollars.

## Market watch and video library

**[Open the research dashboard](output/Research.html)** in Chrome. Expand **Compare all captures** to see how size changes the modeled gap. Select a timestamp, then a fixture to see both books, fees, depth and settlement terms. **Spread history** explores a different question, how often the bid and ask on one market move closer together. **Match library** and **Broadcasts** give access to the footage and vision results.

The local dashboard contains a saved snapshot. The public market collector runs for a finite number of rounds and has no trading credentials or order entry. No background job runs when the page is open.

## Initial study · 17 December 2026

The [saved market data](output/market-study.json) covers ten captures between 09:08 and 10:05 UTC. The 270 comparisons each contain three order books. Kalshi reported tennis trading paused for 72 comparisons, including 14 with an apparent positive gap. An earlier 42 had no contemporaneous status check. Both groups are excluded from the cost model.

With Kalshi trading open, 156 observations across 84 candidate fixtures included six positive raw gaps across five fixtures. Twelve observations lacked both sides of a book and 15 failed the timestamp check. The remaining 129 had at least one direction with enough depth and size. Repeated observations of a fixture count separately. Of the 129 price comparisons, 79 preceded the scheduled start and 50 were at or after it. Actual play was unconfirmed. The captured rules show 89 differences in walkover payouts and two differences in cancellation payouts. The other 38 remain unverified. A filter in Market watch shows the flagged cases. The following table compares prices under the hypothetical $1 pair payout.

| Pairs | Median modeled gap per pair | Best modeled gap per pair | Positive observations |
|---:|---:|---:|---:|
| 10 | −3.59¢ | −0.71¢ | 0 / 129 |
| 50 | −3.61¢ | −0.46¢ | 0 / 129 |
| 100 | −3.95¢ | −0.46¢ | 0 / 129 |

Two captures illustrate the sensitivity of these results.

- **10:02:37 UTC, Sornlaksup vs Cui.** The 39¢ and 60¢ opposing asks implied a 1¢ raw gap. Estimated taker fees of 2.866¢ per pair reduced the gap to −1.866¢ at ten pairs.
- **10:01:17 UTC, De Felipe Garcia vs Bertrand.** A 98¢ and 1.5¢ pairing would leave 0.2881¢ per pair after estimated fees at ten pairs if the model allowed a 15¢ Polymarket purchase. This was the only positive observation removed by the $1 assumption. Just 12.33 shares were displayed at 1.5¢. At 50 pairs, the average purchase price of both legs exceeded $1 and the modeled gap fell to −0.89514¢ per pair.

The historical sample uses one outcome per finalized Kalshi ATP fixture and the last three hours before market close. Of 1,606 valid two-sided [one-minute closes](https://docs.kalshi.com/api-reference/market/get-market-candlesticks) across ten fixtures, 1,482 (92.3%) had a one-cent spread. Of 115 closes at least two cents wide with a valid observation exactly one minute later, 50 (43.5%) returned to one cent. These minutes can include pre-match activity. The data cannot establish queue position, actual fills, adverse price moves between trades or profit.

## Collect and evaluate public markets

Run from the project directory with Python 3.11–3.13 and curl. The first command appends three captures and refreshes the historical sample. Use `--limit 0 --history 10` to refresh only the history. The second regenerates the HTML and JSON.

```sh
python3 markets.py --limit 24 --rounds 3 --interval 25 --history 10
python3 research.py
```

- Match active Kalshi tennis binaries and Polymarket winner markets by exact normalized player names. Require an unambiguous pair and a Kalshi expected end from one hour before to six hours after the Polymarket start. Rank by Kalshi volume for the matched first outcome. These are candidate matches. Check tournament, round and settlement terms manually. For example, a pre-match walkover in the sampled Monastir contracts had a 50¢ Kalshi settlement and a last-fair-price Polymarket rule.
- Collect a [Kalshi book](https://docs.kalshi.com/api-reference/market/get-market-orderbook) and [both Polymarket books](https://docs.polymarket.com/api-reference/market-data/get-order-book) concurrently. Infer Kalshi asks from opposing bids. Subtract the cost of the two opposite outcomes from a hypothetical 100¢ total payout. Screen both directions, assuming equivalent settlement and one dollar per winning share. Keep the highest raw and highest eligible modeled gap separately.
- Require open [Kalshi exchange and group status](https://external-api.kalshi.com/trade-api/v2/exchange/status), two-sided books, at most five seconds for book collection, Polymarket timestamps from two seconds ahead to 30 seconds behind the last receipt, and known fee rates. The sampled Kalshi response lacked a book timestamp, so local receipt cannot establish freshness. Reject locked or crossed books. Snapshots within a round are sequential across fixtures.
- Walk displayed asks at `--size` pairs (default 10) and at 10, 50 and 100. Estimate taker fees at each price using the [Kalshi schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf) with series multiplier and [Polymarket fee parameters](https://docs.polymarket.com/trading/fees). Model each price level as one fill. Use direct-member Kalshi rounding across levels of one order and conservatively round Polymarket fees upward to $0.00001 per level. Actual rounding, rebates, settlement, currency conversion, order delays and execution can differ. The model omits funding and withdrawal costs.
- Apply a conservative $1 minimum per Polymarket buy based on [reported order rejections](https://github.com/nautechsystems/nautilus_trader/blob/develop/docs/integrations/polymarket.md#minimum-order-size). The all-captures table shows sensitivity to removing this assumption. Check the reported share minimum when available. It was five for all 84 fixtures in the last round. Earlier captures lack that field.

## Film and point archive

The library has 6,298 point records across 28 Wimbledon and US Open matches with 3,445 annotated segments and 33,791 video events. The ten shortest published collections are cached locally, totaling 592 edited 256 × 144 clips. The audit decoded 212,525 frames, found a midpoint court fit in 443 clips and flagged 163 clips one frame longer than the annotation metadata. A fit alone cannot validate geometry or shot estimates.

These are edited collections. Uninterrupted broadcasts still need testing. Video and point records are linked only at match level, with independent timelines. The historical footage predates these order books. No vision data or point logs entered the market study.

```sh
python3 fetch_archive.py --scores --videos 10
python3 library.py
python3 audit_archive.py
python3 research.py
```

Video labels and research clips come from [OpenSportsLab](https://huggingface.co/datasets/OpenSportsLab/soccernetpro-localization-tennis) and [Hong et al.](https://github.com/jhong93/spot/tree/main/data/tennis). The separate point logs are by Jeff Sackmann via the [research archive](https://huggingface.co/datasets/Aneeshers/tennis-sackmann-archive), used here for noncommercial research under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Keep those logs separate from commercial use.

## Process a longer recording

Use a constant-frame-rate video with a clear end-court camera. The Swift build enables optional on-device scoreboard text recognition on macOS. Omit the build on other platforms. The test reel uses three existing validation clips with black cutaways and a repeat of the first.

```sh
mkdir -p .build
swiftc -module-cache-path .build/modules scoreboard.swift -o .build/scoreboard
python3 tests/make_reel.py
python3 ingest.py data/recordings/test-reel.mp4
python3 research.py
```

Substitute a local recording for the test reel. Use `--scan-only` for extracted windows and crops without running the tracker, `--limit 5` for the first five detected windows, or `--score-region .02 .795 .32 1` for normalized left, top, right and bottom coordinates. Results go to `output/broadcast` by source digest and starting frame.

The detector samples roughly twice per second and refines sharp cuts. It separates windows using court visibility, motion and a 90-second cap. It can split or combine points, retain ads and miss modified replays. Five thumbnails and duration identify near-identical repeats. In the short test it found all four windows, marked the repeat and estimated the serving end in two of three distinct rallies. One score reading was incomplete. Check the crop and serving side before assigning player names or treating text as a score.

## Local store and Neon

The staging database is `output/courtedge.sqlite3`. The [schema](schema.sql) separates archival labels, points, inferred shots and tracks, broadcast windows and order books. Structured rows can optionally be synced to a user-provided database. Videos and scoreboard images stay local. The dashboard reads from the local snapshot.

Use Node 24 with `COURTEDGE_DATABASE_URL` in the environment or private, git-ignored `.env`. Run `npm ci --ignore-scripts` for a fresh installation, then `npm run sync` after imports to upsert records over HTTPS. This operation preserves remote rows absent locally. The Python alternative in [database.py](database.py) requires [psycopg](requirements-db.txt) and native Postgres network access.

**[Open player analysis](output/Players.html)** to compare estimates across rallies. Select a player, filter by rally or stroke, then select a line on the court. The arrows step through all detected contacts, including those without a usable placement. **Open contact** and **Opponent reply** open the corresponding frames. Use the player analysis link in the replay to return with your filters.

## Compare placement and recovery

The current collection covers 10 named players in seven short clips. Djokovic appears in four and Federer in two. All others appear in one each. The anonymous clay-court clip remains available for replay. These are small samples of detected events. The profiles include all predicted shots, even when a reference label is missing. They cannot establish a lasting preference or identify fatigue, intent, reaction time or pressure.

- **Placement** rotates the court so that the hitter always plays from left to right. The upper half of the diagram is the hitter's left. Lines connect estimated ball contact and bounce. The comparison counts crosscourt shots among mapped placements, including serves unless filtered.
- **Recovery** shows the same player's ground track up to the next detected opponent contact. The ring marks the starting position. A filled dot marks the end. Toward center equals the starting distance from the center line minus the ending distance, in meters. A positive change means the player ended closer to center. Moving toward center can be appropriate or inappropriate depending on the point.
- **Evidence limits** exclude weak court fits from placement and recovery. Recovery also needs a continuous position track, an opposing contact with a visible player and an interval of 0.30–2.00 seconds. The time limit is a heuristic. Missing contacts can distort the pairing. The tables report medians over qualifying intervals. The source data has no independent ground truth for these movement estimates.

For example, the Vienna opening forehand places Djokovic about 2.7 m from center at contact and 0.2 m away at the reply 1.53 seconds later. The four Djokovic rallies yield 12 contacts, 10 mapped placements and eight continuous recovery tracks. Across those eight intervals the median movement toward center is about 0.8 m.

Run `python3 profiles.py` after generating or updating replays. The tool scans the output directory, groups exact player names and counts each video digest once. Use consistent names and put each rally in a separate subdirectory. Preview stills use matching source MP4s under data. You can override these folders with `--root` and `--media`. Keep the replay folders with the dashboard so the links work. **Export shots** saves the current selection. [players.json](output/players.json) contains the full set, with frame indices starting at zero and positions in meters from the hitter's perspective.

## Inspect one rally

**[Open the Laver Cup replay](output/validation/game7/CourtEdge.html)** and select **Shot 3**. Kyrgios hits an apparent forehand across court. Use **Wind-up**, **Contact** and **Bounce** to inspect the frames behind that reading. The estimated flight lasts 18 frames, or 0.60 seconds at the encoded 30 fps. The horizontal pace range is 94–139 km/h under the assumptions below.

The dropdown switches between seven annotated rallies. The [Vienna demonstration](output/CourtEdge.html) is separate. Each local HTML file contains the source video and analysis. Keep the validation folders together for the dropdown. Each replay also has an [annotated silent MP4](output/validation/game7/overlay.mp4) and [JSON export](output/validation/game7/analysis.json) in its folder.

### Replay controls

- **Court lines** projects the fitted court onto the video. Check both baselines and the service boxes. The detector found a fit on all eight clips. The clay court and outdoor hard court had weaker line support, so their replays flag approximate distances and withhold directions and pace.
- **Ball trail** shows observations in yellow and short interpolations with dashes. Longer gaps stay empty. **Reference** shows the independent TrackNet ball label as a pink cross. **Next mismatch** jumps to a missing, displaced or hidden-ball prediction. Blue event totals jump to missed events. Extra event links show unmatched predictions.
- **Pose** shows the estimated joints. Orange identifies the far player and turquoise the near player. Faint paths cover the entire clip. Brighter paths follow the playhead. Asterisks flag partial player tracks.
- **Shot sequence** shows contact candidates. The numbered dots are paired bounces. An open ring indicates a bounce without a paired contact. The dashed segment connects estimated endpoints. In the Laver Cup clip, the tracker misses a return at frame 104 but finds the subsequent bounce at frame 130. The two consecutive Kyrgios cards reflect that gap.
- **Controls** include half-speed playback by default, quarter speed, frame stepping with the arrow keys, space to play or pause and JSON export. Screen frames start at 1. Data indices start at 0.

## Analyze a clip

Use a short, constant-frame-rate H.264 MP4 with a single end-court view, visible doubles corners and two singles players. The samples are 16:9 at 30 fps. Remove cuts, replays, major zooms and pans first. The tracker processes a whole clip offline and uses future frames. Any real-time study will need to record when each signal first became available.

The local sample and weights are already in the working folder. Run from this directory. The first command rebuilds Vienna. The second example uses your own file and estimates the court automatically.

```sh
python3 analyze.py
python3 analyze.py --video data/other.mp4 --out output/other
```

With a custom video, the default destination is output/<video-stem>. Use a distinct output directory for each run you want to keep. Without metadata, the viewer uses “Far player” and “Near player”. To enable forehand and backhand estimates, save a JSON file such as data/other.json and add `--config data/other.json`.

```json
{
  "title": "Practice",
  "stage": "Rally 1",
  "far": "Far player",
  "near": "Near player",
  "hands": ["R", "L"]
}
```

Hands follow far then near order. Use "R", "L" or null for unknown. Names and playing hands are supplied assumptions. The supplied pro examples use right-handed players, with both hands unspecified on the clay and outdoor hard court clips.

For a failed or suspect fit, add a `corners` array to your config and use `--manual`. Order the outer doubles corners far left, far right, near right, near left. Divide x by frame width and y by frame height. See [the Vienna configuration](data/vienna.json) for the format. Manual mode trusts your calibration. Automatic mode ignores any configured corners. If copying a config from another video, remove its sha256 field.

### Setup and repeat runs

The initial environment used Python 3.13 on Apple silicon. For a clean installation use Python 3.11–3.13 with the pinned dependencies.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python analyze.py --no-mp4
```

The optional silent export needs an OpenCV build with H.264 encoding. Use `--no-mp4` if unavailable. To refresh just the viewer after changing replay.html or replay.js, repeat the original analysis command with `--render-only --no-mp4`. Re-run inference when changing the tracking code or inputs.

## How to interpret the estimates

**Court geometry.** [court.py](court.py) samples seven frames, fits a court template to bright line segments in the median image and refines the fit against nine painted markings. Support measures overlap with nearby line pixels. A high score can still hide projection errors. Direction and pace require at least 90% median-image support and 75% on the weakest sampled frame, or manually supplied corners.

**Movement and timing.** [players.py](players.py) uses cropped YOLO pose inference on each half. [ball.py](ball.py) uses color, motion and dynamic programming to link candidates. Each ball record is [x_px, y_px, status] or null. [metrics.py](metrics.py) smooths approximate ground positions under the hips at shoe height. Ground records are [x_m, y_m, cumulative_distance_m] from court center, positive right and toward the near end. Tracking gaps interrupt distance accumulation. Changes of ball motion near a player suggest contacts. Vertical changes in velocity produce independent bounce candidates. Only plausible opposite-side bounces before the next detected contact are paired.

**Shot type and placement.** [strokes.py](strokes.py) interprets an early overhead contact as a possible serve. Other shots use lateral ball position relative to the shoulders and hips, court side and handedness. Ambiguous cases remain unresolved. Side-on stances, volleys and unusual strokes can fool the rules. “Middle” means a bounce within 1.37 m of the center line. Outer placements are classified as crosscourt or same side according to the estimated origin. Shots starting within 0.9 m of center use “Wide placement” for an outer bounce. Left and right follow the camera. Counts describe the mapped shots in this clip only. They cannot establish a player's intent or long-term strategy.

**Experimental speed.** The contact point assumes the ball shares the hitter's court depth. The lateral coordinate uses the image width of the court at that depth. The estimate divides straight-line horizontal displacement to the bounce by elapsed time. The range varies displacement by ±1.5 m and each endpoint by ±1 frame, rounding outward. These are sensitivity assumptions. The range has no statistical coverage guarantee. The calculation depends on the encoded frame rate, which may differ from the original capture cadence. Lack of a reliable contact, a short flight, substantial gaps or a weak fit can suppress the estimate. True 3D speed, speed off the racket, spin and radar accuracy remain unmeasured.

## Validation

Predictions were generated from encoded video before scoring against the [TrackNet tennis data](https://arxiv.org/abs/1907.03698) by Huang et al., via [the dataset mirror](https://huggingface.co/datasets/oweng/tracknet_preprocessd_data). Only the selected clips were extracted. The labeled JPEG sequences were locally encoded as 1280 × 720 H.264 at 30 fps.

The [court, pose, ball and event code](benchmarks/v03/tracker.sha256) was frozen before analyzing three additional rallies. Doha was used to improve the detector after the [previous evaluation](benchmarks/v02/results.json), so it now counts as development. The three held-out rallies contain 592 frames with 591 visible ball labels. **483 of 591 (81.7%)** were within eight pixels, including 36 interpolated estimates. A single hidden frame had no prediction.

| Clip | Use | Within 8 px | Direct only | Contacts matched | Bounces matched | Extra contacts / bounces |
| --- | --- | --- | --- | --- | --- | --- |
| [Eastbourne](output/validation/game2/CourtEdge.html) | Holdout | 168 / 199 | 157 / 199 | 5 / 5 | 4 / 5 | 1 / 0 |
| [Outdoor hard court](output/validation/game5/CourtEdge.html) | Holdout | 158 / 191 | 152 / 191 | 4 / 4 | 4 / 4 | 1 / 1 |
| [Laver Cup](output/validation/game7/CourtEdge.html) | Holdout | 157 / 201 | 138 / 201 | 5 / 6 | 6 / 6 | 0 / 0 |
| [Shanghai](output/validation/game1/CourtEdge.html) | Development | 182 / 202 | 172 / 202 | 6 / 6 | 5 / 5 | 0 / 0 |
| [Clay court](output/validation/game4/CourtEdge.html) | Development | 109 / 112 | 104 / 112 | 2 / 3 | 2 / 3 | 0 / 0 |
| [US Open](output/validation/game9/CourtEdge.html) | Development | 221 / 258 | 205 / 258 | 8 / 9 | 5 / 7 | 0 / 0 |
| [Doha](output/validation/game3/CourtEdge.html) | Development | 161 / 177 | 138 / 177 | 5 / 5 | 4 / 4 | 0 / 0 |

**Event comparison.** Both versions of the event rules were run on the same saved player and ball tracks with the new court geometry. This isolates changes in event detection. The earlier rules paired every bounce with a contact. The revised detector can find bounces independently. See the [event comparison](benchmarks/v03/comparison.json) and [per-clip results](benchmarks/v03/results.json).

| Held-out events | Matches / labeled | Extra detections | Precision | Recall |
| --- | --- | --- | --- | --- |
| Contacts, previous rules | 12 / 15 | 2 | 85.7% | 80.0% |
| Contacts, revised | 14 / 15 | 2 | 87.5% | 93.3% |
| Bounces, previous rules | 12 / 15 | 0 | 100% | 80.0% |
| Bounces, revised | 14 / 15 | 1 | 93.3% | 93.3% |

Every clear or difficult-to-see ball (visibility 1 or 2) enters the pixel denominator. A miss counts as incorrect. Median and 95th percentile errors use frames with both a prediction and a visible reference. Each consecutive run of hit or bounce labels counts as one event. An estimate can match only one event, within two frames. Extra means unmatched by this rule. Some may be real actions missing from the annotations.

This is a small test. The annotations assess ball position and event timing. They do not verify shot type, hitter identity, pairings, court coordinates, player movement or pace. The stroke cues were visually checked on selected frames. The next evaluation needs independent stroke labels, known capture timing, reference speeds and additional unseen matches.

### Rebuild the comparison

The local MP4 and CSV files are excluded. To restore them from the mirror’s tennis.zip, run `python3 prepare_samples.py /path/to/tennis.zip`. [The sample list](prepare_samples.py) gives game and clip numbers. Re-run inference after changing inputs.

```sh
for game in game1 game4 game9 game3 game2 game5 game7
do
  python3 analyze.py --video "data/validation/$game.mp4" --config "data/validation/$game.json" --out "output/validation/$game" || exit 1
done
python3 validate.py
python3 profiles.py
python3 -m benchmarks.compare
python3 -m unittest discover -s tests -v
shasum -c benchmarks/v03/tracker.sha256
```

Optional browser checks use Chrome and Playwright. Run `npx playwright test tests/replay.spec.js --output=/tmp/courtedge-tests` to check rapid seeks, decoded frame changes, playback, event shortcuts, player filters, exports, links and the phone layout.

## Sources and restoration

- The separate [Vienna clip](https://www.atptour.com/en/news/djokovic-sonego-vienna-2020-friday) comes from [abdullahtarek/tennis_analysis](https://github.com/abdullahtarek/tennis_analysis/tree/main/input_videos), with the original ATP Tennis TV watermark preserved. This 7.13-second excerpt begins after the serve. It has 203 direct observations, 11 interpolations and five estimated contacts. There are no independent ball labels for this clip.
- [Xenova's ONNX export of YOLOv8n-pose](https://huggingface.co/Xenova/yolov8n-pose) runs through OpenCV DNN. Review the model terms before deployment.
- [ITF court specifications](https://www.itftennis.com/media/7221/2024-rules-of-tennis-english.pdf#page=5) inform the ground-plane projection.

The local videos, weights and generated replays contain third-party material. Check rights before redistribution. The project excludes these files from version control. To restore the Vienna sample and weights, run the following commands. The analysis verifies both SHA-256 digests.

```sh
mkdir -p data models
curl -fLsS https://raw.githubusercontent.com/abdullahtarek/tennis_analysis/main/input_videos/input_video.mp4 -o data/rally.mp4
curl -fLsS https://huggingface.co/Xenova/yolov8n-pose/resolve/main/onnx/model.onnx -o models/pose.onnx
```
