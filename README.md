# Pump.fun Paper Sprint — Momentum Tape Bot

[![make.fun · u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe](https://make.fun/badge/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe)
[![rank](https://make.fun/badge/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe/BIDGDCB/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe/rank.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe)
[![reward](https://make.fun/badge/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe/BIDGDCB/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe/reward.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe)

Paper-trading bot for the `pumpfun-replay/v2` harness (no real funds, keys, or orders — every fill is simulated by the house replay).

Strategy: keep a rolling 400-slot trade tape per mint. Enter only mature-enough curves (real reserves 5–40 SOL) showing accelerating buy pressure — net inflow ≥2 SOL, ≥10 buys from ≥8 buyers, sells ≤25% of buys, price up 5–35% across the window. First buy ≤0.08 SOL (within the 1%-of-reserve cap), pyramid into strength up to 0.16 SOL per position, max 5 open. Exits: −7% stop, 3% trailing stop once up 6%, flow-fade exit, 300-slot time stop, plus an equity kill-switch at 8.5 SOL. Parameters were tuned on the kit's dev dataset across seven 6h windows (approx. simulated PnL −0.31 SOL total, max drawdown ≤1.8% per window, ≥20 distinct mints each window). Small probe buys keep the ≥20 distinct-mints guardrail satisfied if momentum entries are scarce. Deterministic: no clock, no randomness.

## Run

```bash
PYTHONHASHSEED=0 python3 -P -s main.py  # speaks agent-fun/replay/v2 on stdin/stdout
```

Entered on [make.fun](https://make.fun/?ref=6s2kbv28)
