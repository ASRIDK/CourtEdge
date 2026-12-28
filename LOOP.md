# CourtEdge research loop

[Open the report](output/Lab.html) · [See the latest numbers](output/lab/latest.json) · [Inspect registrations](output/lab/state.json)

The goal is to find out whether quoting a tennis spread could cover the cost of closing unmatched contracts. This experiment uses public Kalshi Challenger markets. Its results are simulated in dollars. No order placement, account credentials or model API are involved. A positive replay cannot guarantee returns.

## Controls

Run these commands from `.`.

| Action | Command |
|---|---|
| Check the last result and any error | `python3 research_loop.py --status` |
| Pause future work, including manual reruns | `python3 research_loop.py --pause` |
| Allow runs again on the next tick | `python3 research_loop.py --resume` |
| Collect and review now | `python3 research_loop.py --once` |
| Recalculate locally without registration or batch approval | `python3 research_loop.py --offline` |
| Inspect the macOS job | `launchctl print gui/$(id -u)/local.courtedge.research` |

The user LaunchAgent at `~/Library/LaunchAgents/local.courtedge.research.plist` runs on login and at 3,600-second intervals while the Mac is awake and the user is logged in. Sleep, network trouble and logout can delay collection. The job starts the absolute Python 3.13 path, uses Node from `/usr/local/bin` and assumes the project stays in this folder. The pause marker survives login. An in-progress cycle can finish. A second process exits if another review owns the lock. A pass ends collection and leaves the job idle for independent review. There is no transition to live trading.

The hourly execution job also checks for missed reviews. When the last online cycle is at least 75 minutes old, or at least 45 minutes old with request errors, the job first checks the public exchange connection. If it succeeds and the review is still overdue, the job invokes the original runner once before fitting the execution model. An offline replay does not reset this timer. No review runs during the connection check. A missed window cannot be registered retrospectively. The same lock, pause marker, code check, processing limits and evidence requirements apply to catch-up runs.

Refresh the local HTML after a run. The job keeps a compressed local archive in `data/lab`, a cycle log in `output/lab/history.jsonl`, the locked rules and lists of matches in `output/lab/state.json` and unexpected failures of the primary job in `output/lab/error.json`. Catch-up outcomes are logged in the execution job's `output/risk/cycles.jsonl` when the report builds. The archive and log grow over time. Do not delete the state to restart a losing trial. If the experiment code changes while a batch is open, the runner refuses to mix versions. Restore the locked version to complete it.

### Quiet monitoring

The execution job checks for a completed pass at 15 minutes past the hour. After a pass it replays the exact 30 registered tapes using the frozen policy and requires the same result under both cost settings before requesting a one-time macOS notification. A positive subset, a historical simulation, a missing tape, a different revision or a paused job cannot trigger the notification. The local marker in `output/lab/notified.json` records a successful notification request. macOS notification settings and Focus can suppress its display. No external messages are sent. There is no automatic transition to live orders.

## What improves on each cycle

1. Check previously registered fixtures, then collect up to two additional settled matches per tour. Retry up to four due registered matches per tour first. Only the latest 240 historical matches by scheduled window and all current registrations enter a cycle. Archived tapes stay on disk. A rerun with unchanged inputs adds a log entry and contributes no new evidence.
2. Sort historical matches by window start. Split at 70% twice, reserving the newest segment for a historical check and dividing the earlier segment into training and selection. Drop the earlier match if its window crosses either boundary. Exclude every active registration from all three segments.
3. Compare ten fixed rules and a learned policy. The rules vary the spread threshold, previous minute's two-sided volume, midpoint stability, 20-second cancellation and quotes one or two cents behind the best prices. The prior-volume rule requires at least 55 contracts trading at or through each proposed limit in the preceding minute. It was added after observing how often one side failed to fill. Historical comparisons are exploratory.
4. Learn a separate action in each of eight groups. These use spreads below or above 4¢, at least ten contracts traded on both sides in the previous minute, and whether the midpoint ranged by at most 1¢ in two minutes. The minimum spread is 2¢. The policy skips a group unless both scenarios have eight filled minutes across at least three matches, no unknown exits and positive net even after dropping the best match.
5. Apply the same evidence thresholds on the selection segment. Rank eligible rules by the smaller of the two totals after removing the best match in each scenario. Prefer positive, fully priced candidates. If all lose, the highest ranked rule with enough fills can still be tested in simulation. The historical check never decides whether a batch passed. A check may be reused on later cycles. The historical candidate can change as new matches arrive while the current prospective rule remains locked.
6. Lock the rule, learned actions and code digest before registering any upcoming window. Record public fixtures in scheduled order, excluding all archived and previously registered events. Test each completed 30-match batch once. A missing fixture 48 hours after the last scheduled window rejects the batch. Neither a loss nor a missing fixture permits substitution. Refit after a rejection using the completed evidence. This loop updates parameters and rule choices within the tested family. It never rewrites or deploys code.

## What counts as evidence

Both ordinary and higher-cost replays must have at least 60 filled minutes spanning 15 or more registered matches, no unknown exits and positive net after removing the best match. The one-sided sign test compares the count of positive and negative matches, excluding ties. Its threshold in batch *k* is 0.05 divided by *k* × (*k* + 1), starting at 0.025. This limits repeated attempts under the sign test assumptions. It tests win frequency, not expected dollars. Tournament and player dependencies may violate independence. All thresholds are research choices. Batch progress is descriptive until the batch closes.

Each match has an independent simulated $10 loss limit, five contracts per side and no increase after a loss. A fill counts once per minute even if it is partial. Trading both sides earns the spread on paired quantities. Unmatched inventory exits at the next minute's bid for the relevant side, less slippage and costs. Paired spread plus inventory change minus fees gives the priced net. Unpriced entries halt the fixture. The table marks a conservative loss reserve with an asterisk and the complete net stays unknown. The totals combine independent experiments, so they cannot be interpreted as a funded portfolio.

## Inputs and limitations

For each ATP or WTA Challenger event with two eligible contracts, use the lexicographically first ticker and the three hours ending at scheduled expected expiry, starting no earlier than the first full minute after opening. A prospective window is fixed on registration before it starts. A schedule is only a proxy for match time. Settled historical listings can have revised deadlines. The replay reconciles [minute candles](https://docs.kalshi.com/api-reference/market/get-market-candlesticks) with [public on-book trades](https://docs.kalshi.com/api-reference/market/get-trades). Real queue position, cancellations and executable depth are unknown.

The ordinary scenario models one second of delay, 50 contracts ahead, 1¢ of adverse exit slippage and the [series fee type](https://docs.kalshi.com/api-reference/market/get-series) seen on retrieval or registration. The stress scenario uses two seconds, 100 contracts, 2¢ and a maker coefficient of 0.0175. Both use a taker coefficient of 0.07 and model [fee rounding](https://docs.kalshi.com/getting_started/fee_rounding). See the [fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf). Current series terms may differ from past costs. Unexpected terms block the download.

`python3 research.py` refreshes the dashboard and runs an offline lab review if the archive exists. `node simulator.js` adds a cost and missing-data review to the original ATP replay. Captures via `courtside.py` write a separate `review.json` inside the session directory. The local reel uses synthetic prices and cannot establish an edge on a live match. The hourly experiment does not mix in video, public score captures or cross-venue quotes.
