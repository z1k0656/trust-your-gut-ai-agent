"""Run the closed-loop play agent on the live game (PLAN.md v4 Phase 4). Only during an agreed bot window.

usage (runtime venv, game in a run, in the room):
  tyg_play.py --run run01 [--init day=8,paid=500000,level=6,stake=31 Straight:8000] [--max-spins N] [--days N]
              [--minutes M] [--profile human_parity|dev]

State, events and frames go to data/runs/<run>/ (state.json, events.jsonl, frames/*.jpg, stop_*.png). --init is
only used when state.json does not exist yet (the values the agent cannot read from the screen yet). The agent
stops cleanly at the limits, and pauses (screenshot + reason, exit code 2) on anything it cannot handle safely.
Kill switch: Ctrl+Alt+F12 or mouse to the top-left corner.
"""

from __future__ import annotations

import argparse
import json
import sys
import time

import _common
from tyg.actuation.governor import Governor, Profile
from tyg.actuation.sendinput import InputDriver, InputRefused
from tyg.capture.wgc import FrameStream
from tyg.ops.killswitch import KillSwitch, KillSwitchTripped
from tyg.play.agent import Agent, Limits, Pause
from tyg.play.live import LiveWorld
from tyg.play.state import RunState

ROOT = _common.ROOT


def parse_init(text: str) -> RunState:
    s = RunState()
    for part in filter(None, (p.strip() for p in text.split(","))):
        k, v = part.split("=", 1)
        if k == "day":
            s.day = int(v)
        elif k == "paid":
            s.target_paid = int(v)
        elif k == "level":
            s.bet_level = int(v)
        elif k == "spins_used":
            s.spins_used = int(v)
        elif k == "leveled":
            s.leveled_today = v.lower() in ("1", "true", "yes")
        elif k == "stake":
            spot, amount = v.rsplit(":", 1)
            s.stakes[spot] = int(amount)
        else:
            raise SystemExit(f"unknown --init key {k!r}")
    return s


def next_name(run: str) -> str:
    """run02 -> run03 (keeps the zero padding)."""
    head = run.rstrip("0123456789")
    digits = run[len(head):] or "1"
    return f"{head}{int(digits) + 1:0{len(digits)}d}"


def play_one(run: str, a, drv, stream, gov, first: bool) -> tuple[str, int]:
    run_dir = ROOT / "data" / "runs" / run
    run_dir.mkdir(parents=True, exist_ok=True)
    state_path = run_dir / "state.json"
    state = RunState.load(state_path) if state_path.exists() else (parse_init(a.init) if first else RunState())
    events = open(run_dir / "events.jsonl", "a", encoding="utf-8")
    t0 = time.time()

    def log(e: dict) -> None:
        e = {"t": round(time.time() - t0, 2), **e}
        events.write(json.dumps(e) + "\n")
        events.flush()
        print(json.dumps(e), flush=True)

    log({"kind": "start", "run": run, "state": state.__dict__, "limits": vars(a)})
    world = LiveWorld(drv, stream, gov, run_dir, log)
    limits = Limits(max_spins=a.max_spins, stop_after_days=a.days, max_s=a.minutes * 60 if a.minutes else None)
    agent = Agent(world, state, limits=limits, log=log, state_path=state_path)
    agent.endless = a.endless
    reason, code = "", 0
    try:
        reason = agent.run()
        log({"kind": "done", "reason": reason})
        if reason.startswith("run ended") and a.runs > 1:
            world.restart()
    except (Pause, KillSwitchTripped, InputRefused) as e:
        shot = world.save_full(f"stop_{time.strftime('%H%M%S')}.png")
        log({"kind": "paused", "error": type(e).__name__, "reason": str(e), "screenshot": str(shot)})
        code = 2
    finally:
        state.save(state_path)
        log({"kind": "summary", "spins": agent.spins, "days_cleared": agent.days_cleared,
             "governor_wait_s": round(gov.waited_s, 1), "state": state.__dict__})
        events.close()
    return reason, code


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--init", default="")
    ap.add_argument("--max-spins", type=int)
    ap.add_argument("--days", type=int)
    ap.add_argument("--minutes", type=float)
    ap.add_argument("--profile", default="human_parity")
    ap.add_argument("--runs", type=int, default=1, help="after a run ends (CUT!), click RESTART and play the next one")
    ap.add_argument("--endless", action="store_true", help="after the day-10 win, ride the elevator and play on")
    a = ap.parse_args()

    w = _common.require_window(focus=True)
    code = 0
    run = a.run
    with KillSwitch() as ks, FrameStream(w) as stream:
        drv = InputDriver(w, ks)
        gov = Governor(Profile.load(a.profile))
        time.sleep(0.5)
        for i in range(a.runs):
            reason, code = play_one(run, a, drv, stream, gov, first=i == 0)
            if code != 0 or not reason.startswith("run ended") or i == a.runs - 1:
                break
            run = next_name(run)
    return code


if __name__ == "__main__":
    sys.exit(main())
