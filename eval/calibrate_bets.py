"""Measured win rate per bet spot from the play logs -> knowledge/bet_calibration.json (PLAN.md v4 §8.3 belief).

usage (dev venv): python -m eval.calibrate_bets

Why: the board says a straight has 2.6-2.7 % per ball, but in runs 02-19 straight 31 won about one spin in three with
1, 3 or 4 balls (and split 31|34 ~42 %), while wide bets (Black, Six Line) match the uniform odds. The cause is not
known (assumption: balls favour the Highest Bet / a small spot); the planner uses these measured rates instead of
the uniform model for spots with enough data. Counts are per spin: a spin counts as won if cash rose after it.
"""

from __future__ import annotations

import glob
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "knowledge" / "bet_calibration.json"
PITY_K = 4                                 # streak buckets 0, 1, 2, 3+
PITY_SPOTS = ("31 Straight", "31 34 Split")  # small spots: the boost dominates their odds (Black is ~80 % anyway)


def main() -> None:
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    # pity (FACTS V72): the same counts split by the number of lost spins just before (0, 1, 2, 3+), streak counted
    # over every spin of the run (one-chip spins included: they build the streak too)
    pity: dict[str, list[list[int]]] = defaultdict(lambda: [[0, 0] for _ in range(PITY_K)])
    for f in sorted(glob.glob(str(ROOT / "data" / "runs" / "run*" / "events.jsonl"))):
        spot, chip, streak = None, None, 0
        for line in open(f, encoding="utf-8"):
            e = json.loads(line)
            k = e.get("kind")
            if k == "all_in":
                spot, chip = e["spot"], None
            elif k == "one_chip":
                spot, chip = None, e.get("spot")  # one-chip spins are not informative bets, but count for the streak
            elif k == "spin_result" and (spot is not None or chip is not None):
                won = bool(e.get("won"))
                if spot is not None:
                    counts[spot][0] += 1
                    counts[spot][1] += won
                    cell = pity[spot][min(streak, PITY_K - 1)]
                    cell[0] += 1
                    cell[1] += won
                streak = 0 if won else streak + 1
                spot = chip = None
    data = {"_doc": "spins, wins per bet spot (all-in bets) from data/runs/*/events.jsonl; see eval/calibrate_bets.py",
            "_pity": {k: v for k, v in sorted(pity.items()) if k in PITY_SPOTS},
            **{k: {"spins": n, "wins": w} for k, (n, w) in sorted(counts.items())}}
    OUT.write_text(json.dumps(data, indent=1))
    for k, (n, w) in sorted(counts.items()):
        print(f"{k:22s} {w:3d}/{n:3d} = {w / max(n, 1):.2f}")
    for k in PITY_SPOTS:
        print(f"pity {k:17s}", "  ".join(f"k={i}: {w}/{n}" for i, (n, w) in enumerate(pity[k])))


if __name__ == "__main__":
    main()
