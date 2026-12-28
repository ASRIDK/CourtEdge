# CourtEdge research review

17 December 2026 · [Open the dashboard](../../output/Research.html) · [Replay simulated orders](../../output/Research.html#paper)

**The saved data does not show a profitable spread strategy.** The closest public projects cover live tennis scores, court tracking or order execution. I found no independently verified example that links calibrated tennis video to profitable, executable Kalshi and Polymarket trades. This was a targeted search of public sources. Results from other instruments and promotional profit claims were excluded from the simulation.

## What other teams built

| Source | Relevant capability | CourtEdge decision |
|---|---|---|
| [Live Tennis API on GitHub](https://github.com/livetennisapi/polymarket-tennis) | A vendor toolkit joins Polymarket prices to the score, server and break points, and reports the age of both sources. | Show the age of each Polymarket book. Keep the actual start of play unknown without a timed feed. |
| [Live tennis analyzer on GitHub](https://github.com/dtafler/live-tennis-analyzer) | Court keypoints and real-time tracking with a decoder that can skip frames. | Follow the court geometry. Check frame timestamps before using video in a historical trading decision. |
| [Kalshi and Polymarket microstructure research](https://github.com/Darson2004/prediction-market-microstructure) and [OutcomeTick's backtester](https://github.com/outcometick/polymarket-backtest) | Queue assumptions, inventory, order timing and price changes after a fill. | Keep spread income separate from liquidation losses. Add a five-second price check with explicit coverage. |
| [Hacker News discussion of HftBacktest](https://news.ycombinator.com/item?id=40751178) and its [fill model](https://hftbacktest.readthedocs.io/en/latest/order_fill.html) | Queue priority and the limits of simulating a hypothetical order against a fixed historical tape. | Preserve queue and latency scenarios. A recorded transaction alone cannot establish our position in the queue. |
| [Hacker News on SwingVision](https://news.ycombinator.com/item?id=46251590) and YouTube descriptions for [tennis tracking with court keypoints](https://www.youtube.com/watch?v=L23oIHZE14w) and [the Dutch Tennis Federation's single-camera work](https://www.youtube.com/watch?v=ekdo1PEievg) | Examples of player movement and event recognition from one camera. | Test motion against timed serve and swing labels. Keep player psychology and market predictions outside this measurement. |
| [Indexed X discussion of price latency](https://x.com/i/trending/2059368849494200490) | The available summary concerned crypto markets. Direct posts were inaccessible during this review. | No verifiable tennis trade log or fill evidence. No X performance claims were used. |

The GitHub review used published project descriptions and documentation. YouTube findings came from indexed descriptions. No third-party trading code was executed.

## Can an apparent gap be traded?

The [saved order books](../../output/market-study.json) include ten captures. Of 270 observations, 129 passed the recorded status, timing, price and depth checks. Those are repeated observations, sometimes of the same fixture. At 10, 50 and 100 pairs, zero showed positive modeled returns after costs. At ten pairs the best gap was −0.71¢ per pair under a hypothetical combined $1 payout.

- **91 observations had different payout terms.** On 89, Kalshi specified 50¢ on a walkover while Polymarket used the last fair price. On two, Kalshi used a fair price while Polymarket specified 50–50 on cancellation. The rule check recognizes these clauses only. The other 38 observations remain unverified. Inspect **Different payouts** in Market watch to read both captured contracts.
- **79 of 129 observations preceded the scheduled start.** The other 50 have no confirmed match state. The median age of the older Polymarket quote at capture was 2,577 ms. The captured Kalshi book had no source timestamp. Snapshot timing cannot establish a latency advantage.
- The model uses the [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf), [direct-member rounding rules](https://docs.kalshi.com/getting_started/fee_rounding) and [Polymarket fee parameters](https://docs.polymarket.com/trading/fees). Depth estimates treat each price level as one fill. The Polymarket side rounds upward to five decimal places as a conservative modeling choice. Live execution could differ.

## What changed in the Kalshi replay?

The independent baseline posts ten contracts per side with 50 ahead, one second of delay, a minimum 2¢ spread and 1¢ of slippage on the residual. It uses [minute quotes](https://docs.kalshi.com/api-reference/market/get-market-candlesticks) and [reported trades](https://docs.kalshi.com/api-reference/market/get-trades) for ten saved ATP fixtures. It assumes adequate depth at exit.

| Check | Earlier behavior | Revised result |
|---|---|---|
| Selecting one match | Discarded the past matches needed for a decision | All 1,978 row comparisons across five settings preserved the full replay decisions |
| Future data gaps | Nine qualifying entries vanished when an exit quote was missing | 124 candidates, 115 priced, nine unpriced. An unpriced entry stops that policy |
| Partial fills | Rounded fees independently on every fill | Per-order credit reduced estimated maker fees by $0.0010 |
| Five seconds after a fill | No measurement | 19 of 83 fills had a recent trade, covering 105.69 of 671.66 contracts |

The [priced subset](../../output/paper-study.json) earned $1.40 of matched spread. Liquidation cost $9.4166 before $2.4016 in maker fees and $7.9150 in exit fees. **The priced net was −$18.3332. The full baseline result is unknown.** Replaying the 35,453 unique trade records with independent decimal arithmetic reproduced the priced ledger. Neither policy entered a position. No verified time-aligned recording existed, and the market-only policy found insufficient evidence or no positive edge.

The five-second check takes the last same-contract trade three to five seconds after each simulated fill. It requires reconciled trade coverage through the target time, converts YES prices for NO purchases, and weights price changes by filled quantity. The observed mean was −0.46¢ per contract. Only 15.7% of quantity had usable measurements. A trade price gives no assurance of available exit depth. This diagnostic never feeds the entry policy.

Of the 54 losing residuals, 52 could be priced a minute later. **Only one reached break-even or better.** Holding the same size for another minute changed the total on those 52 from −$18.7620 to −$19.2222. The isolated scenarios overlap. They cannot be treated as a single portfolio.

## Did tracking improve?

The earlier rectangle included areas outside the far sidelines. The revised detector uses the fitted court edges with a lateral buffer of 15% of court width on each side. The movement threshold was fitted on the training split and stayed at 13.35 px/s. For a market-aligned recording, the decoder now checks every frame timestamp and clears stale motion when alignment changes.

| Same two held-out matches, 1,805 possible samples | [Before](vision-before.json) | [After](../../output/vision-study.json) |
|---|---:|---:|
| Usable samples | 1,025 | 1,037 |
| Correct warnings of a serve or swing within one second | 294 | 297 |
| False alarms | 214 | 214 |
| Missed events | 197 | 197 |
| Correct quiet predictions | 320 | 329 |

The [earlier samples](samples-before.json) and [new samples](../../output/vision-samples.json) shared 1,024 usable test timestamps. On those, five false alarms disappeared and two new ones appeared. The three extra detected events came from newly usable timestamps. This is a repeat evaluation on the same fixtures, so fresh matches are still needed. The score measures movement in the image. Its ability to predict market losses remains unknown.

## Next experiment

Record a continuous, permitted match feed and both order books on a shared clock, with source and receipt times, live score and the actual start of play. Freeze parameters before collecting new matches. Compare a market-only policy with the same policy using video, counting missed data and all fees. Measure executable bids and size after each simulated fill. No live orders are needed for that experiment.

To reproduce the local reports with the cached inputs, run these commands from the project directory.

```sh
python3 vision_guard.py
python3 research.py
node simulator.js
python3 -m unittest discover -s tests -q
node --test tests/paper.test.cjs
npx playwright test tests/replay.spec.js --output=/tmp/courtedge-tests
```
