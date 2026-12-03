# Trust Your Gut AI

An agent that plays the roulette roguelike **Trust Your Gut** (Steam) from the screen alone: it captures the game
window, reads what is on it, and plays with the mouse and keyboard like a person sitting at the PC. No mods, no memory
reading, no game files, no network calls: everything runs locally.

**Results so far:** the campaign (10 days) has been won three times (runs 36, 41 and 47). In Endless the agent
cleared day 11 once; it does not survive Endless yet (see [Endless](#endless)).

## How it works

The game is first-person: the player stands at a roulette table in a small room, turns the camera to look at the
table, the Market, the target panel and so on, and hovers things with the crosshair to get a tooltip before clicking.
The agent does the same:

| layer | package | what it does |
|---|---|---|
| capture | `agent/tyg/capture` | Windows Graphics Capture of the game's client area |
| input | `agent/tyg/actuation` | SendInput mouse/keyboard confined to the game window; a governor paces actions like a person; kill switch |
| perception | `agent/tyg/perception` | screen phase (room, wheel, settlement, offer, Showdown, ...), HUD cash/tokens, tooltip titles, the target panel (day, spins, paid/total), Market items, offers, the wheel result |
| navigation | `agent/tyg/nav` | camera model (mouse counts to angles), localizer (ORB + homography against saved views), hover-verified aiming, walking and returning to the table spot by parallax |
| decisions | `agent/tyg/decision` | a day planner (dynamic programming over today's spins and tomorrow's target, with the measured "pity" win rates), Memento and offer values, the fitted payout formula |
| play loop | `agent/tyg/play` | the agent: one handler per screen; state saved after every action so a stopped run can be resumed |

Rules the agent follows: nothing is clicked unless the tooltip read right before the click names the expected
target; every action's effect is checked on the HUD; anything it cannot handle safely makes it pause with a
screenshot and a reason instead of guessing.

What it plays: bets on the 31 family (straight 31, the 31-32-34-35 corner, the 31-36 six line), Black and the 3rd
Dozen, sized by the planner; Bet Limit upgrades first, then balls and Mementos; offers by value; Relaunch after a
losing spin; consumables from the air vent (kick on day 1, use the Saw / Scissors / Pliers when a rule says so);
paying the day's target early on days 1-5 for the token reward.

## Requirements

- Windows 10/11, Python 3.13 (3.12+)
- Trust Your Gut (Steam), windowed or borderless at **1920x1080**, FOV 60, mouse sensitivity 50 (the camera model
  is calibrated for these), Eric as the character
- **The local assets** (`assets/`, see below): the agent cannot read the screen without them

## Setup

```powershell
py -3.13 -m venv .venv-runtime
.venv-runtime\Scripts\python.exe -m pip install --require-hashes -r requirements/runtime.txt
py -3.13 -m venv .venv-dev
.venv-dev\Scripts\python.exe -m pip install --require-hashes -r requirements/dev.txt
```

`requirements/*.in` are the sources, `*.txt` are pinned with pip-compile. `dev-torch.txt` is only for training.

## Local assets and data (not in the repository)

Game art and recordings stay local and are never published (`.gitignore`, PLAN.md §1.5):

| folder | size | needed to | content |
|---|---|---|---|
| `assets/` | ~35 MB | **run the agent** | glyph libraries (HUD, tooltip, target panel, item panel), screen anchors, saved views (table, Market, board, target panel, vent), offer icons, item pictures |
| `data/` | ~4 GB | rebuild assets, run the evals | run logs (`data/runs/<run>/events.jsonl`, state, frames), labelled crops, sweeps, recordings |

Most assets are built from labelled data, for example `python -m eval.pbs.hud --build`,
`python -m eval.pbs.lcd --build`, `python -m eval.pbs.phase anchors`; the saved views come from the live game
(`devtools/tyg_station.py`, `devtools/tyg_vent.py record`). Keep a private backup of `assets/` (and of `data/` if you
want to retrain or re-evaluate).

## Running

Only while nothing else needs the mouse and keyboard: the agent takes them over. Start the game, load or start a
run and stand in the room, then:

```powershell
.venv-runtime\Scripts\python.exe devtools\tyg_play.py --run run50 --runs 3 --minutes 90
```

| option | meaning |
|---|---|
| `--run NAME` | run folder under `data/runs/`; an existing `state.json` is resumed |
| `--runs N` | after a run ends, click RESTART and play the next one (`run51`, ...) |
| `--days N` / `--max-spins N` / `--minutes M` | stop cleanly after so many days / spins / minutes |
| `--endless` | after the day-10 win, ride the elevator, put the collar on and keep playing |
| `--profile` | action pacing (`human_parity` by default) |

**Kill switch:** Ctrl+Alt+F12 or move the mouse to the top-left corner of the screen. The agent also stops by
itself (exit code 2, screenshot `data/runs/<run>/stop_*.png`) whenever it meets something it cannot handle; fix
the cause, then start the same command again to resume.

It never opens the leaderboard, never submits scores and never changes game or account settings.

Other tools in `devtools/`: `tyg_shot.py` (screenshot), `tyg_input.py` (single inputs, e.g. `focus`, `look`,
`key`), `tyg_vent.py` (walking: `measure`, `home`, `trip`), `tyg_station.py` / `tyg_sweep.py` / `tyg_cages.py`
(measuring views and hover targets), `tyg_rec.py` (recording), `tyg_collection.py` (the in-game COLLECTION texts).

## Tests, evaluations, simulators

```powershell
.venv-dev\Scripts\python.exe -m pytest                # unit tests (a fake game drives the agent); live tests need TYG_LIVE=1
.venv-dev\Scripts\python.exe -m ruff check agent tests sim eval devtools
.venv-dev\Scripts\python.exe -m eval.payout           # payout formula against every logged win
.venv-dev\Scripts\python.exe -m eval.pbs.lcd          # target panel reader, leave one run out
.venv-dev\Scripts\python.exe -m eval.pbs.phase eval   # screen phase detector
.venv-dev\Scripts\python.exe -m sim.token_sim         # campaign token economy (whole runs)
.venv-dev\Scripts\python.exe -m sim.endless_sim       # Endless builds
```

Tests that need local assets or data skip themselves when those are missing.

## Endless

Endless targets grow far faster than the stake can (day 11 300M, day 12 10.8B, while the Bet Limit only doubles once
a day). The simulator (`sim/endless_sim.py`) finds one build that keeps up: Death Pockets with **Raven Skull** (+1
Bet Limit level per Death Pocket, confirmed live), Venom Drink, Suspicious Mushrooms, Biker Helmet and Poison Balls.
The agent already buys Raven Skull and Venom Drink. Open work is listed in [docs/ENDLESS_PLAN.md](docs/ENDLESS_PLAN.md)
and [docs/STATUS.md](docs/STATUS.md): Mementos can break (day 10's Showdown broke Raven Skull in run 47), the way back
from the collar to the table is not automated yet, and the rest of the build is unmeasured.

## Documentation

| file | content |
|---|---|
| [PLAN.md](PLAN.md) | goals, rules (screen only, clean room, local only), architecture, phases |
| [docs/FACTS.md](docs/FACTS.md) | everything measured in the game, with evidence (V1...V94) |
| [docs/RESEARCH.md](docs/RESEARCH.md) | public sources and their claims, marked ASSUMED until measured |
| [docs/STATUS.md](docs/STATUS.md) | the work log: what was built, live results, open items |
| [docs/ENDLESS_PLAN.md](docs/ENDLESS_PLAN.md) | the Endless build plan and simulator results |
| [docs/BENCHMARKS.md](docs/BENCHMARKS.md), [docs/AUTHORIZATION.md](docs/AUTHORIZATION.md) | benchmark definitions, scope of use |

## Disclaimer

An independent, unofficial project; not affiliated with the game's developer or publisher. It contains no game
files or game art. Single-player use only.
