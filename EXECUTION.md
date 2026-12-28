# CourtEdge execution risk

[Open the replay](output/Execution.html) · [Forecast data](output/risk/history.json) · [Exit comparisons](output/risk/depth.json) · [Registered trial](LOOP.md)

The question is whether both quotes will fill and how much it could cost to unwind any remaining contracts. The research uses the public ATP and WTA Challenger series on Kalshi. It never submits orders. No player outcome, social media signal or synthetic video price is used.

## Running locally

In `.`, use the Python environment with `requirements.txt` installed and Node on the executable path.

| Command | Effect |
|---|---|
| `python3 execution.py` | Fit and replay the local archive, with no network calls |
| `python3 execution.py --capture` | Fit, record a three-minute public sample if an active market is available, then rebuild the report |
| `python3 depth_feed.py --seconds 180 --minimum 2` | Record a market advertised at 2¢ or wider when discovered. The spread can change immediately |
| `python3 depth_feed.py --ticker TICKER --seconds 180` | Record the specified open Challenger ticker |
| `python3 depth_feed.py --check-stream` | Verify a single signed WebSocket subscription without changing the schedule |
| `python3 depth_feed.py --enable-stream` | Verify one time-checked snapshot and pin the local key identity for future captures |
| `python3 depth_feed.py --disable-stream` | Switch future scheduled captures to public snapshots and leave the keys intact |
| `python3 research_loop.py --pause` | Pause both scheduled jobs before their next runs |
| `python3 research_loop.py --resume` | Enable scheduled work at the next tick |
| `launchctl print gui/$(id -u)/local.courtedge.execution` | Inspect the recorder schedule on macOS |

The execution LaunchAgent schedules `python3 execution.py --scheduled` at 15 minutes past each hour on the logged-in Mac. Sleep, network outages and an absence of active markets limit coverage. It prioritizes spreads of at least 2¢, falls back to narrower markets for diagnostics and samples a single ticker for up to three minutes. It respects the main pause marker, completed validation and frozen experiment version checks. A running capture can finish. Manual execution commands remain available independently. Only the scheduled command observes those pause controls.

The lab’s 30-match experiment keeps its existing code and choices. Both training and automated recording exclude its active registered fixtures. Forecasts are saved as the books arrive and use the model already fitted at session start. Rebuilding the report preserves those estimates. A capture without a fitted model has no forecasts.

The scheduled job checks for [overdue research cycles](LOOP.md) before training and records catch-up attempts under `recovery` in the cycle log. A short wait allows networking to recover after wake. Local builds and manual captures never start a lab review. Sleep can still cause missed sessions. Both recorders now check wall time as well as elapsed process time. A late observation cannot extend the trade download across hours of sleep. The dashboard identifies interrupted recordings, including older sessions with a gap of at least one minute, and breaks the plotted line at gaps longer than 2.5 seconds.

## Interpreting the model

The study takes up to 240 recent historical matches, splits by the scheduled start at 70% and removes earlier windows crossing the boundary. All spread opportunities at least 2¢ wide are labeled independently by the original paper simulator, using five contracts per side. Outcomes are no fill, completely paired, or unmatched at the minute close. Missing exits remain unknown. Both the historical labels and the trade simulations rely on execution assumptions.

Each cost setting gets a regularized multinomial logistic regression. Five inputs describe the current and prior spread, absolute midpoint move, distance from 50¢, and change in that distance. The model uses only information available at entry. It requires a prior quote exactly a minute earlier in historical data, or 60–62 seconds earlier without an intervening flagged gap in recordings. The recorded book sizes inform the separate exit replay. The probability model has no historical full-depth training set yet.

Expected dollars combine the probability of pairing times the spread and historical net per cent of paired spread, plus the probability of unmatched contracts times the average historical net of those cases. A no-fill outcome earns zero. The test skips missing features, values outside the training ranges and estimates that fail to exceed zero under both cost settings. The historical policy uses a $10 simulated loss limit for each fixture. One unpriced entry stops that fixture. It does not feed decisions into the registered experiment.

Log loss scores the probability assigned to each observed outcome. Lower is better. The benchmark always predicts the training frequencies. The predicted counts sum the probabilities. The comparison excludes unknown outcomes and missing prior quotes. An improvement on this metric can coexist with no profitable entries. The historical sample has been explored previously and can be revisited on later cycles. It provides no independent evidence of a profitable strategy.

## Do earlier trades help predict fills?

The separate order flow study fits two models to the same historical minutes. Both use the five quote inputs. The second adds the smaller and larger volumes that reached the proposed limits, and total volume. Each added input uses the natural logarithm of one plus the number of contracts. An incoming NO trade can reach the YES bid, and an incoming YES trade can reach the opposite limit. The calculation uses the first 55 seconds of the preceding minute. A missing or unreconciled prior tape excludes the observation from both groups. A verified quiet minute contributes zero volume.

The dashboard compares log loss on the same priced opportunities. It also counts matches where the average score improved or worsened, so that one busy match cannot account for many wins. The paper policy still checks both cost scenarios and the original size and loss limits. An unknown outcome blocks a complete net when that minute was selected. No entries means the model abstained. Better probability estimates alone do not establish profitability. The archive has trade timestamps but lacks the original report arrival times.

On streaming captures of at least 125 seconds with both model pairs available, a background worker requests public on-book trades at most once every five seconds. The worker starts after 55 seconds and accepts a result only for a later book. The query must cover the entire 55-second input interval, start after its end under the clock bounds and finish before the observation. The two predictions must finish within 100 milliseconds of the book. Pairs are spaced at least ten seconds apart with 63 seconds left for follow-up. A failed request cannot substitute zero volume. No extra signing permissions are used.

The recorder saves the live inputs, request and receipt times, decision time and both forecasts. After capture, the replay checks those inputs against the final trade download. A discrepancy stays visible and never rewrites an earlier prediction. A fill must wait out the simulated delay after the decision. Missing outcomes stay unknown. Tests can overlap and share a single market. Their scores measure prediction quality and are never added to earnings. Neither study changes the registered experiment or triggers an alert.

## Can leaving a hedge in the book reduce losses?

Each model run also tests a separate historical variation. It uses the two-cent minimum spread and 55 contracts traded at each proposed limit in the prior minute. When one side fills completely and the other is still short, the unfilled balance may rest at its original price for one additional minute within the scheduled window. It retains its queue position and rounding credit. The model adds no new orders, caps both sides at five contracts, skips intervening entries and sells any eventual residual once. If neither side has filled completely it uses the usual minute exit. The same per-match budget and stress costs apply to both variants.

The table gives each rule’s total only when every required outcome is priced. The accompanying comparison uses only matches fully priced for both rules and reports how many are missing. Results are recomputed from earlier fixtures and the separate historical check at every cycle. This study cannot replace a registered candidate or trigger the pass notification. Detailed results appear in `output/risk/history.json` under `inventory`.

## How the exit comparison works

The recorder saves full [public order book snapshots](https://docs.kalshi.com/api-reference/market/get-market-orderbook) in integer ten-thousandths of a dollar and hundredths of a contract. REST timestamps are local request and receipt times. They cannot establish exchange-side quote age. The [trade tape](https://docs.kalshi.com/api-reference/market/get-trades) is fetched after the recording to simulate fills. It is never available to an earlier forecast. A failed trade request invalidates the replay. Late or missing prints, intervening book changes and unknown queue priority can still affect estimates even when no requests fail.

At most one independent test starts every ten seconds per spread group. Quotes under 2¢ remain in a separate diagnostic group. Keep at least 63 seconds of follow-up. At entry the queue ahead is the larger of displayed size or 50 contracts. Assume one second of delay, then simulate fills from opposing trades at or through each limit. An earlier trade through the price cancels the scenario before entry. The ordinary exit closes any residual position at the one-minute boundary. The alternative starts cancellation after a 2¢ adverse move on the held side. Orders can still fill during the cancellation delay.

At exit, walk the available bid levels on the held side using the first eligible observation after cancellation. Deduct a cent per contract for slippage and model exit fees. Insufficient depth, a flagged request gap, or over 2.5 seconds between book observations makes the comparison unknown. Stress uses two seconds of latency, at least 100 contracts ahead, 2¢ slippage and an additional maker fee assumption. The independently sampled windows overlap. Their per-opportunity means cannot be combined into a portfolio return.

## Signed market data

The client signs only the Kalshi WebSocket handshake and subscribes only to [order book updates](https://docs.kalshi.com/websockets/orderbook-updates). It starts from a snapshot and applies price level changes in sequence. A broken sequence forces a fresh connection and snapshot. The recorder caps a session at 25,000 observations. After a successful `--enable-stream` check, the scheduled job and `execution.py --capture` prefer that key. The initial connection retries transient faults up to twice. If a signed session cannot start, the job attempts public snapshots. Direct `depth_feed.py --stream --seconds 180` requires a working authenticated feed.

Use a dedicated read-only key for research. Kalshi’s [key permissions](https://docs.kalshi.com/getting_started/api_keys) can include account write access. Restricting this client's requests does not change the account permissions of a key. Never send or commit a private key. Set both `KALSHI_API_KEY_ID` and `KALSHI_PRIVATE_KEY_PATH` for the process or use the Mac configuration. It reads the ID from `~/.config/courtedge/EdgeCourt.id` and the private key from `~/Downloads/EdgeCourt.txt`. The name is a local label. A different key needs its own successful verification. The file `~/.config/courtedge/verified-stream` contains a fingerprint of the public identity. No credentials are put in the launch agent, reports or tape.

The original recorder and the streaming job share the same pause control. Disabling streaming removes only the local verification marker. It does not revoke a Kalshi key. The last cycle and source are visible in the report footer and in `output/risk/cycles.jsonl`.

### Reading the timestamps

The first snapshot's exchange send time falls within the local subscription round trip. That interval, with a five-millisecond drift allowance, gives an estimate of the offset between clocks. The recorder retains `localReceivedMs`, `sendingMs`, `sourceMs` and both offset bounds. For replay it uses the latest plausible receipt time on the exchange clock. It rejects a calibration over one second round trip or offsets outside two seconds. Missing timestamps, apparent future data, data more than two seconds old, and detectable wall clock jumps block the affected observation. After a clock jump, the recorder retains the gap and requests a fresh subscription and calibration within the original time limit. Forecasts must build a new minute of history. Clock checks can fail even on a stream with consecutive sequence numbers. No price is interpolated across a failed observation.

Raw recordings in `data/depth` and the run log in `output/risk/cycles.jsonl` accumulate locally. The report displays the latest twelve recordings. Interrupted captures can leave a `.partial` file, which is excluded from analysis. The UI shows the sampled bid and ask, with any contemporaneous forecast and later hypothetical result. It can be opened locally without a web server.
