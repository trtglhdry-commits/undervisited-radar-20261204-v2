#!/usr/bin/env python3
"""Undervisited Radar: rank Roblox games most likely to break out.

Reads one snapshot from /input/<id>.in and writes {"ranked": [...]} to
/output/<id>.out. Stdlib only, deterministic, no network.

Method
------
1. Per game, fit a log-linear growth rate over its nonzero daily visits,
   shrunk toward zero for short histories (new launches).
2. Project 30 days ahead exponentially from the last-3-day level, with the
   daily growth rate capped at 10% and a one-day spike in the tail replaced
   by its neighbours' level.
3. Faded spikes (a past peak far above the recent level) get a penalty.
4. Staying power weights the projection: favorites share and session
   length; older games get a mild discount.
5. A pick needs a projected total (visits + next 30 days) of >= 100,000.
6. The week's kind is inferred from the median log-slope of established
   games (viral / normal / quiet / dead) and sets how many picks to make:
   10 / 6 / 3 / 0 (dead weeks answer with an empty list).
"""

import json
import math
import os

INPUT_DIR = os.environ.get("INPUT_DIR", "/input")
OUTPUT_DIR = os.environ.get("OUTPUT_DIR", "/output")

CAP = 0.10          # max daily growth rate used in the projection
                    # (tuned on the 12 practice snapshots: 0.10 beats
                    # 0.12 and 0.08 once spike days are cleaned first)
FLOOR = 100000.0    # projected total visits a pick must reach
PICKS = {"viral": 10, "normal": 6, "quiet": 3, "dead": 0}
SPIKE_PENALTY = 0.65
SHRINK_K = 1.0      # slope shrink for short histories: n_nz / (n_nz + K)
                    # (tuned: K=1 beats K=0 and K=2 on the practice set)
SPIKE_JUMP = 3.0    # a day > SPIKE_JUMP x its predecessor and > SPIKE_JUMP x
                    # the prior median is an abrupt jump (a spike candidate)


def clean_series(daily):
    """Replace one-day spikes and their decaying tail with the pre-spike
    baseline. A spike is an abrupt jump (> SPIKE_JUMP x the previous day
    and > SPIKE_JUMP x the median of all earlier days) whose following days
    decay instead of sustaining the new level. Smooth exponential growth
    never jumps 3x day-over-day, so genuine growers survive untouched."""
    d = [float(v) for v in daily]
    n = len(d)
    for i in range(3, n):
        base_vals = [v for v in d[:i] if v > 0]
        if not base_vals:
            continue
        base = median(base_vals)
        prev = d[i - 1]
        if base > 0 and prev > 0 and d[i] > SPIKE_JUMP * prev \
                and d[i] > SPIKE_JUMP * base:
            after = d[i + 1:i + 3]
            # A real step-change sustains or rises; a spike fades.
            if not after or sum(after) / len(after) < d[i]:
                j = i
                while j < n and d[j] > SPIKE_JUMP * base:
                    d[j] = base
                    j += 1
    return d


def log_slope(daily):
    """OLS slope of log(daily) against day index, over nonzero days."""
    pts = [(i, math.log(v)) for i, v in enumerate(daily) if v > 0]
    n = len(pts)
    if n < 2:
        return 0.0, n
    mt = sum(p[0] for p in pts) / n
    mv = sum(p[1] for p in pts) / n
    num = sum((p[0] - mt) * (p[1] - mv) for p in pts)
    den = sum((p[0] - mt) ** 2 for p in pts)
    if den == 0:
        return 0.0, n
    return num / den, n


def median(xs):
    s = sorted(xs)
    n = len(s)
    if n == 0:
        return 0.0
    m = n // 2
    return s[m] if n % 2 else 0.5 * (s[m - 1] + s[m])


def week_type(games):
    """Infer the week's kind from the median log-slope of established games.

    Established = released >= 30 days ago with >= 10 nonzero daily counts.
    Platform drift is about +0.026 viral / 0 normal / -0.01 quiet / -0.023
    dead, so the cut points sit halfway between those values.
    """
    slopes = []
    for g in games:
        daily = g.get("daily_visits") or []
        if g.get("days_since_release", 0) >= 30 and \
                sum(1 for v in daily if v > 0) >= 10:
            s, _ = log_slope(daily)
            slopes.append(s)
    med = median(slopes)
    if med >= 0.013:
        return "viral"
    if med >= -0.005:
        return "normal"
    if med >= -0.0165:
        return "quiet"
    return "dead"


def project(g):
    """Projected total visits (current + next 30 days) and spike factor."""
    raw = g.get("daily_visits") or []
    visits = g.get("visits", 0)
    if not raw:
        return 0.0, 1.0
    daily = clean_series(raw)
    slope, n_nz = log_slope(daily)
    # Short histories are noisy: shrink their slope toward zero.
    shrink = n_nz / (n_nz + SHRINK_K) if n_nz else 0.0
    growth = max(-0.5, min(CAP, slope * shrink))
    # Level: mean of the last 3 (cleaned) days.
    tail = daily[-3:]
    level = sum(tail) / len(tail)
    if growth == 0.0:
        nxt = level * 30.0
    else:
        r = 1.0 + growth
        nxt = level * r * (r ** 30 - 1.0) / growth
    total = visits + nxt
    # Faded spike: the peak sits before the tail and far above the recent
    # level, so the game already burned its one big day.
    spike = 1.0
    n = len(daily)
    if n > 3:
        peak = max(daily[:-3])
        if peak > 3.0 * level and level > 0:
            spike = SPIKE_PENALTY
    return total, spike


def rank_score(g, total, spike):
    """Projection weighted by staying power and a mild age discount."""
    visits = max(g.get("visits", 0), 1)
    fav_ratio = g.get("favorites", 0) / visits
    fav_ratio = max(0.0, min(1.0, fav_ratio))
    sess = min(max(g.get("avg_session_min", 0.0), 0.0), 15.0) / 15.0
    quality = (0.75 + 0.5 * fav_ratio) * (0.85 + 0.3 * sess)
    age = g.get("days_since_release", 1)
    age_factor = 1.0 - 0.05 * min(age, 365) / 365.0
    return total * quality * age_factor * spike


def rank_snapshot(data):
    games = data.get("games") or []
    n_picks = PICKS[week_type(games)]
    if n_picks == 0:
        return []
    cands = []
    for g in games:
        if g.get("visits", 0) >= 25000:
            continue
        total, spike = project(g)
        if total < FLOOR:
            continue
        cands.append((rank_score(g, total, spike), g["id"]))
    cands.sort(key=lambda c: (-c[0], c[1]))
    return [cid for _, cid in cands[:n_picks]]


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    try:
        names = sorted(os.listdir(INPUT_DIR))
    except FileNotFoundError:
        return 0
    for name in names:
        if not name.endswith(".in"):
            continue
        case_id = name[:-3]
        with open(os.path.join(INPUT_DIR, name), encoding="utf-8") as fh:
            data = json.load(fh)
        ranked = rank_snapshot(data)
        out_path = os.path.join(OUTPUT_DIR, case_id + ".out")
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump({"ranked": ranked}, fh)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
