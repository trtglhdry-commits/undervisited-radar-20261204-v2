# Undervisited Radar — Rank the Next Roblox Breakout

[![make.fun](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/trtglhdry-commits/undervisited-radar-20261204-v2/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/trtglhdry-commits/undervisited-radar-20261204-v2/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

A `main.py` (Python 3.13, stdlib only) that reads a Roblox snapshot from
`/input/<id>.in` and writes a ranked shortlist of at most 10 game ids to
`/output/<id>.out`: the games under 25,000 visits most likely to pass
100,000 visits within the next 30 days.

## Method

1. **Growth fit** — log-linear regression of daily visits over nonzero days,
   shrunk toward zero for short histories (new launches).
2. **30-day projection** — exponential from the last-3-day level, daily
   growth capped at 12%; a lone one-day spike in the tail is replaced by its
   neighbours' level.
3. **Spike penalty** — a past peak far above the recent level (a faded spike)
   multiplies the score by 0.65.
4. **Staying power** — the projection is weighted by favorites share and
   average session length; older games get a mild discount.
5. **Floor** — a pick needs a projected total (visits + next 30 days) of
   at least 100,000.
6. **Week type** — the median log-slope of established games infers the
   week (viral / normal / quiet / dead) and sets the pick count to
   10 / 6 / 3 / 0; dead weeks answer with an empty list.

Deterministic: ties break by game id, so two runs write identical bytes.

## Dev grade (replica, real checker on the 13 public examples)

**100/100, 13/13 passed** — ex1 1.000, p01 0.469, p02 0.454, p03 0.531,
p04 0.454, p05 0.494, p06 0.417, p07 0.638, p08 0.858, p09 0.413,
p10–p12 1.000 (empty lists on the no-breakout weeks). Worst runtime
0.05 s per test (cap 2 s). Fuzz 16/16, byte-identical across two runs.
House baselines on the same set: empty-always 24, last-day top-10 4,
most-total-visits 4.
