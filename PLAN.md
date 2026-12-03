# Trust Your Gut AI: Master Plan (v4, first-person revision)

> **Goal:** an autonomous AI that plays **Trust Your Gut** (Steam app 4066520) with the **same information and
> interaction limits as a human**. It sees the screen, uses mouse and keyboard, and decides from visible
> information and publicly documented mechanics. It aims to beat the Campaign reliably, then push Endless.
>
> **Who builds it:** Claude (Claude Code) does all design, coding, testing, data labeling, training,
> benchmarking and evaluation on this PC. You make small corrections when you don't like something.
>
> **Status (2026-11-30):** Phase 0 done (G0 passed). Phase 1 recon done in practice (run 01 cleared days 1–7 by hand,
> facts V1–V51). Phase 2 started: camera model and HUD reader (100 % on PBS v0, 9.6 ms) built. Progress log: `docs/STATUS.md`. Facts: `docs/FACTS.md`.
> **History:** v1 (in-game mod) dropped. v2 (external agent, 55 days) → v3 (Claude-driven, ~3 weeks).
> **v4 (this version):** recon showed that a run is played **in a first-person 3D room with mouse-look and a centre
> crosshair**, not on fixed 2D screens (FACTS V8, V15). v4 adds a navigation layer (camera model, re-localization, saved
> camera poses, hover-verify before every click), makes **hover tooltips** the main perception source, rebuilds the decision
> section on the confirmed day/target economy, and shifts the timeline by ~3 days.

---

## 0. Summary

| Question | Answer |
|---|---|
| Architecture | Hybrid pipeline. **Navigate** (exact camera model + visual re-localization + saved poses) → **perceive** (tooltip/HUD/LCD text first, classic CV, small ONNX models; local VLM only as a last resort) → **decide** (probability math + search; RL only offline in a simulator) → **act** (aim, **hover-verify**, click). |
| Where it runs | 100% on this PC: RTX 3070 8 GB, Ryzen 7 5700X, 32 GB RAM. No paid APIs, no cloud inference, no subscriptions. |
| How fast | ~3.5 calendar weeks from 2026-11-27: first autonomous run ≈ day 8, first smart agent ≈ day 11, learned/search agent ≈ day 21–24 (§12). |
| Your effort | Answer a few scope questions (§2.4), then review and correct when you want. |
| Priorities, in order | **P1 reliable screen understanding and aiming → P2 offline decision-quality evaluation → P3 play strength → P4 speed** |

```
 screen ──▶ LOCATE ──▶ PERCEIVE ──▶ UNDERSTAND ──▶ DECIDE ──▶ AIM ──▶ VERIFY HOVER ──▶ CLICK ──▶ VERIFY EFFECT ──▶ (loop)
           phase +     tooltips,    typed state,    DP solver,  camera   tooltip text must    SendInput   cash / stake /
           camera pose HUD, LCDs,   validators,     shop policy model +  match the intended   (relative   counter changed
                       icons        memory, belief  search      servo    target, else no click in look    as expected
                                                                                              mode)
```

---

## 1. Requirements

### 1.1 Checklist (every phase must keep all of these true)
| # | Requirement | How it's met | Verified by |
|---|---|---|---|
| R1 | Screen capture + CV for game state | Game-window frames are the only state input | Code rule + review (§1.4) |
| R2 | Recognize items, shop contents, offer cards, stats, available actions | Tooltip/HUD/LCD readers + icon library + phase classifier | Perception Benchmark Suite (PBS, §9.1) |
| R3 | Decide from visible info + public mechanics | Clean-room facts ledger with provenance (§3) | Loader rejects facts without a source |
| R4 | Standard mouse + keyboard | Win32 `SendInput`. Pointer mode: absolute moves confined to the client area. Look mode: relative moves, allowed only while the game holds the cursor locked inside its window (§5.5) | Input tests (confinement, corner guard, lock interlock) |
| R5 | Memory of decisions and states | Working / run / long-term memory in SQLite (§7) | Schema tests |
| R6 | Math optimization + planning | Day-target DP, belief model, value model, rollout search (§8) | Decision Benchmark Suite (DBS, §9.2) |
| R7 | Realistic latency | Human-parity profile incl. camera-turn speed and hover dwell (§6) | Latency logged per step; non-parity runs excluded |
| R8 | No game-file edits, memory reads, injection, hidden state | No process handles; no reads/writes in the game or save folders | Startup self-check + review |
| R9 | Local logging + evaluation | SQLite/JSONL + reports (§9) | Every run produces a report |
| R10 | All inference and training run locally on the RTX 3070 8 GB | ONNX Runtime (DirectML) + llama.cpp locally; training in the dev venv | Network guard + benchmarks |
| R11 | No paid APIs, cloud inference, subscriptions, mandatory cloud services | Free, open-source tools; models downloaded once | Runtime network guard (localhost only) + connection audit |
| R12 | Dev and runtime dependencies separated | Two venvs + two hashed lock files (§10) | Static test: runtime venv has no dev packages |
| R13 | Measured resource use, not just estimates | `bench/` harness (§9.4) | `docs/BENCHMARKS.md`; §11 numbers tagged MEASURED or ESTIMATE |
| R14 | Screen understanding + offline decision evaluation first | PBS, NBS and DBS gates come before real-game evaluation time | Phase gates (§12) |
| R15 | Local VLM only when conventional CV is insufficient | Escalation policy (§5.4); every call logged with its trigger | VLM calls per run (< 1 after Phase 7) |
| R16 | Confirmed mechanics separated from assumptions | Facts ledger CONFIRMED / ASSUMED / REFUTED (§3) | Each eval report lists the assumptions it depends on |
| R17 | Within the developer-authorized testing scope | `docs/AUTHORIZATION.md` + §1.5 | Scope checklist at every phase gate |

Claude Code (the developer) is a cloud service but is **not part of the AI's runtime or training**. The finished agent runs
and trains with no internet connection.

### 1.2 Clean-room knowledge rule
Allowed knowledge sources: (1) what is **visible in the game** (HUD, tooltips, boards, LCD panels, menus, collection);
(2) **public documentation** (store page, patch notes, developer posts, community wikis/guides), each with URL + date;
(3) **measurements** from logged runs. Nothing else. The v1 decompiled-code artifacts were deleted in Phase 0 and are never used.

### 1.3 Never list (enforced in code review, static tests and at startup)
- No `OpenProcess`/`ReadProcessMemory`, DLL injection or hooks into the game; no reads or writes in the game folder or
  `%USERPROFILE%\AppData\LocalLow\Mishleto\` (saves and logs, including `Player.log`).
- No network sniffing; no Steam API queries about the game; no developer console or cheat commands.
- Input only through `SendInput`; no virtual input drivers or config-file edits.
- **OS cursor state** (`GetClipCursor`, `GetCursorPos`) is used **only as a safety interlock** for input (a human feels the
  same thing by moving the mouse). Game-phase detection for decisions uses the screen only.

### 1.4 Developer-authorized scope and fairness
- `docs/AUTHORIZATION.md` holds the developer's authorization text (not provided yet) and the active scope.
- **Your decisions so far:** a new run may overwrite the previous save (2026-11-27); **betting with Steam online is OK**
  (2026-11-27). Known risk: a finished run may post its score to the public leaderboard.
- Standing rules: the bot never opens the LEADERBOARD menu or accepts any score-submission prompt; telemetry off if offered;
  game art crops stay local; results are not published.
- **Unattended batches stay online (your decision, 2026-11-27).** Consequence: finished bot runs may post scores to the
  public leaderboard among human players. The bot still never opens the leaderboard or accepts a submission prompt, and each
  batch report lists how many runs finished (i.e. could have posted). If the developer's authorization turns out not to cover
  leaderboard entries, batches switch to Steam offline.
- Every phase gate re-checks the scope list; anything outside it is stopped and raised with you.

---

## 2. Operating model: Claude does the work

### 2.1 How I drive this PC
- **Shell:** code, venvs, tests, benchmarks, training, background batches; launch the game via `steam://rungameid/4066520`.
- **Dev tools ("eyes and hands", built and live-tested):**
  - `tyg_shot.py` (WGC screenshot), `tyg_rec.py` (frame recorder), `tyg_game.py` (launch/status)
  - `tyg_input.py`: pointer mode `click/move/scroll/key`; look mode `look DX DY`, `aim X Y`, `here` (click at the crosshair)
  - `tyg_calib.py` (camera gain via phase correlation), `tyg_aimseq.py` (aim-and-click a list of points)
- Computer use isn't needed. Web research is used for public mechanics, with provenance in the facts ledger.

### 2.2 Guardrails while I operate the PC
- Kill switch: physical `Ctrl+Alt+F12` or the top-left screen corner (tested: 0.84 ms hotkey detection, 2.6 ms loop stop).
- Focus guard; pointer moves confined to the client area; **16 px no-go zone around screen (0,0)** so the bot can't trip its own
  corner kill switch (the fullscreen game starts at (0,0)); look mode refused unless the game holds the cursor locked.
- I don't type passwords, change Steam/account settings, buy anything or approve permission prompts.
- File writes stay inside this project (plus venvs/model cache). Downloads beyond the approved list need your OK.

### 2.3 Continuity
`docs/STATUS.md` is the single source of truth (phase, gate results, running batches, next steps, open questions); updated at
the end of every work block. Git commit at every phase gate once you give the standing OK.

### 2.4 Open questions for you
1. Standing OK for local git commits at phase gates (nothing pushed).
2. Bot windows: when the bot may own the mouse (the schedule assumes ≥ 10 h/day).
3. May the bot change **Game Speed** (currently 1.0) to the maximum? It speeds up every spin animation.
4. May the bot open COLLECTION (clears its NEW badge)? It is a clean source of item descriptions.
5. Optional: the developer's authorization text; your own best results as a human reference.

---

## 3. Facts ledger: confirmed vs. assumed

The live ledger is `docs/FACTS.md` (P = public, L = local, V = visible in game, A = assumption). Decision code may only use
**ASSUMED** facts through an `assumption()` wrapper with a fallback; every evaluation report lists the assumptions it depends on.

### 3.1 Confirmed game model (from run 01, FACTS V1–V26)
| Area | What is confirmed |
|---|---|
| Room | First-person 3D room. Stations: roulette machine + betting table (centre), host monitor (above), target panel + cashback tray + PAY button (left wall), Market (left), inside-bets payout board (right wall), ceiling microphone (offers). HUD top-right: cash and tokens (always visible) |
| Controls | Cursor locked + centre crosshair in the room; objects under the crosshair get a yellow outline and a tooltip; left-click acts. Free cursor in wheel close-up, day-end and offer phases. Keys: Space = Pass / Confirm / Continue / All-Out (tap) / All-In (hold), R (hold) = Repeat Previous Bet, Q/E = prev/next |
| Camera | ≈ 0.050° (yaw) / 0.052° (pitch) per mouse count at Mouse Sens 50, FOV 60; no acceleration (turn-and-return is exact); horizontal turn is limited. The game moves the camera itself after the lever (wheel), for settlement (monitor), at day end (target panel) and for offers |
| Betting | American double-zero table (0, 00, 1–36; columns, dozens, low/even/red/black/odd/high). Select a chip (1/10/25/100/1k), aim at a cell, click to add (right-click removes). Each add moves the chip value from cash to the table; "Bet Limit used/250" at Lv.1 (Level Up costs 1 token) |
| Payouts | Board shows **live** multipliers and chances (Straight 35, Split 17, Street 11, Corner 8, Top Line 6, Six Line 5; 1–6 of 38 pockets); Red 1.0, Dozen 2.0. Win = stake × multiplier added to cash; **winning stakes stay on the table**, losing stakes are removed |
| Spins | Pull the lever: all balls in the Ball Slots (3 slots) launch; each landing counts as a hit. Relaunch button re-throws (counter; did not refill after use). Then Pass → settlement on the monitor (BET × MULT = win, TOTAL, per-line modifier tooltips) → Confirm |
| Day | n spins per day (3 on days 1–2); the target is **paid with cash** via PAY (steps of 16, smaller near the end); paid amount carries over (day 1: 100→200 of 200; day 2 target 500). REWARD tokens shrink as spins are used (9, 6, 3, 1). Cashback tray accumulates 10 cash + 1 token per spin until taken |
| Market | 4 Memento cages (2 tokens) + ball variants (2–3 tokens) + reroll bell (cash). One click buys. Mementos → 5-slot rack; balls → Ball Slots (sell for 1 token). Market shutter closes at day change |
| Offers | Day start: microphone → choose 1 of 3 rule-changing cards; Reroll (2 tokens) or "I'll Answer Later" |
| Items | Text tooltips with rarity, effect and keyword side-notes (Stack, Recharge, Multiplier). Seen: Candle, 2nd Place Prize, Sealed Contract, Slingshot, Wire Ball, Double Yolk Ball, Health Insurance, Jewelry Box |
| Characters | 4 slots, 2 unlocked: Eric (4 tokens, 25 cash, Health Insurance: +2 spins on the first missed target), Mara (10 tokens, 25 cash, Jewelry Box) |
| Settings | Fullscreen 1920×1080, V-Sync on, FOV 60, Mouse Sens 50, Game Speed 1.0 (exists), no CRT/filter option |

### 3.2 Open assumptions (tested in the rest of Phase 1; full list in `docs/FACTS.md`)
| id | Assumption | Test |
|---|---|---|
| A14 | Run length 20–60 min at human pace; how many days a Campaign has | Play run 01 to its end |
| A15 | Hold R re-places the whole previous bet layout (would save most aiming) | Try after a spin |
| A16 | Paying the target before spins run out ends the day early and pays the larger REWARD | Pay early on a day with spins left |
| A17 | Cashback = 10% of the amount already paid toward the target | Compare day 2 cashback (200 paid) |
| A18 | Space-tap "All Out" on a cell returns that stake to cash | Try on a winning stake |
| A19 | Relaunch charges refill (per day? via items?) | Watch the counter across days |
| A20 | Missing a target ends the run unless an item saves it | Observe (Health Insurance) |
| A21 | An outside-bets board exists (yellow tab on the payout board) | Click the tab |
| A1, A3, A7, A10, A11 | Remaining parts of time pressure, stations, ball independence, economy, collection | See FACTS |

---

## 4. Architecture comparison

### 4.1 Perception
| Option | Fit for this game | Latency* | Data needed | Role |
|---|---|---|---|---|
| **Tooltip / HUD / LCD text reading** (fixed pixel fonts on high-contrast boxes) | ★★★★★: names, stakes, chances, prices, effects, target, cash, tokens all appear as text | 2–10 ms (glyph) · 20–80 ms (RapidOCR) | glyph crops | **Primary** |
| Glyph OCR (per-character templates) | ★★★★★ for numbers in the HUD/LCD/tooltip fonts | < 2 ms | one crop per glyph per font | **Primary** for numbers |
| General OCR (RapidOCR, ONNX) | ★★★★ for item descriptions, subtitles, offer cards | 20–80 ms per block | none | **Primary** for long text; cached by image hash |
| Template matching (NCC, colour masks) | ★★★★ on 2D overlays (HUD, prompts, offer screen), ★★ in the 3D room | < 5 ms | crops | Phase cues, prompts, chips |
| Small CNN phase classifier (MobileNetV3, ONNX) | ★★★★★ for "which phase/station am I looking at" under lighting changes | 2–5 ms | 1–2k auto-labeled frames | **Secondary** |
| Icon embeddings (DINOv2-S / CLIP features, kNN) | ★★★★ for item identity before hovering | 5–20 ms | library crops | **Secondary** |
| Object detector (YOLO-nano) | ★★★ (chips on the table, items in cages) | 5–15 ms | 500–2k boxes | Only if needed |
| Local VLM (llama.cpp + 4-bit Qwen-VL) | ★★★ (slow, unreliable small numbers) | 1–5 s | none | **Last resort only** |

### 4.2 Navigation and aiming (new in v4)
| Option | Accuracy | Notes | Role |
|---|---|---|---|
| Linear pixel→count dead reckoning | ★★ | Measured in recon: drifts on large turns (2 of 24 chips landed on the wrong bet) because it ignores perspective | Rejected |
| **Exact camera model + angle dead reckoning** | ★★★★★ while the player controls the camera | Mouse counts map to angles with no acceleration (measured: return residual 0 px). Pinhole projection with FOV 60 converts a screen point to the exact yaw/pitch turn | **Primary** |
| **Visual re-localization** (ORB/AKAZE keyframe matching, or phase correlation against saved station views) | ★★★★ | Needed after the game moves the camera itself, and to catch clamp losses at turn limits | **Primary** (after every game-driven move) |
| **Visual servo** (aim → capture → locate target → correct) | ★★★★★ | 1–2 extra captures per aim | Fallback when re-localization confidence is low |
| **Hover-verify** (tooltip text must equal the intended target before clicking) | ★★★★★ safety | Turns any aiming error into a retry instead of a wrong bet | **Mandatory before every look-mode click** |

### 4.3 Decisions
| Option | Quality | Data | Explainable | Role |
|---|---|---|---|---|
| Rules/heuristics | ★★★ | none | ★★★★★ | Baseline + safety guards |
| **Day-target DP + exact multi-ball payout distributions** | ★★★★★ for bets | rules + probabilities + live multipliers | ★★★★★ | **Primary** for bets, relaunch, pay timing |
| **Rollout search in a simulator** | ★★★★ for shop/offers | simulator | ★★★★ | **Primary** for Market/offers (after Phase 8) |
| Supervised value model P(win \| state) | ★★★★ | logged runs | ★★★ | Continuation value for the DP; guides search |
| RL on structured state in the simulator (MaskablePPO) | ★★★★(★) | millions of sim steps | ★★ | Optional; must beat search on DBS + real A/B |
| RL on pixels in the live game | ★ | years of real time | ★ | Rejected |
| VLM as the agent | ★★ | none | ★★★ | Rejected |

### 4.4 Verdict
**Exact camera model + re-localization + hover-verify for navigation; text-first perception (tooltips, HUD, LCDs) with
classic CV and small ONNX models, VLM only as a fallback; math/search decisions; learning only in a simulator.**

---

## 5. Recommended architecture

```
┌──────────────────────────── runtime agent (.venv-runtime, Python 3.13, network-guarded) ────────────────────────────┐
│ capture/     WGC window capture → FrameBuffer (ring of 120 frames)                                                  │
│ nav/         PhaseDetector · CameraModel (counts ↔ yaw/pitch, pinhole projection) · Localizer (keyframes)          │
│              StationMap (saved poses: chips, table plane, lever, PAY, cashback, Market slots, board, mic)           │
│              Aimer (turn → settle → hover-verify → click; servo fallback)                                           │
│ perception/  TooltipReader · HudReader · LcdReader (target panel, machine panels, monitor) · BoardReader            │
│              WheelReader (landings, centre display) · OfferReader · IconMatcher · TextOCR (RapidOCR, cached)        │
│ state/       Observation{value, confidence, source, frame_id} → Validators → StateTracker → Events                  │
│ memory/      working · run · long-term (SQLite) · knowledge base + facts ledger                                     │
│ decision/    Belief · DaySolver (DP: bets, relaunch, pay timing) · MarketPolicy · OfferPolicy · Planner             │
│ actuation/   LatencyGovernor (human parity) → InputDriver (pointer + look modes) → Verifier (expect/observe/retry)  │
│ ops/         KillSwitch · FocusGuard · NetworkGuard · Watchdog · ResourceSampler · Logger · Dashboard (DISPLAY2)    │
└─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
 optional local service: llama-server (localhost only, loaded on demand)
 offline (.venv-dev): sim/ · train/ · eval/ (PBS, NBS, DBS, reports) · bench/
```

### 5.1 Phases of play (state machine, detected from the screen)
`menu → character select → ROOM (look mode: bet / Market / pay / take cashback) → LEVER → WHEEL (pointer mode: relaunch or
pass) → SETTLEMENT (confirm) → ROOM … → DAY END (pointer: pay, continue) → OFFER (pointer: pick / reroll / later) → ROOM …
→ run end`. Cues: crosshair dot present, bottom-right prompt text (PASS / CONFIRM / CONTINUE / SKIP), monitor layout, offer
cards, wheel close-up, Market shutter. A CNN classifier backs up the template cues. Unknown phase → pause, capture, alert.

### 5.2 Navigation (new in v4)
- **CameraModel.** Vertical FOV 60° → focal length f = 540 / tan 30° ≈ 935 px. Measured gain near the centre gives
  ≈ 8.8·10⁻⁴ rad/count (yaw) and 9.0·10⁻⁴ rad/count (pitch); Phase 2 refines both over wide sweeps and measures the yaw/pitch
  limits. To aim at screen point (u, v): build the camera ray, rotate by the current pitch, take the world yaw/pitch
  difference, divide by the gains. This removes the perspective error that made recon sweeps drift.
- **Pose tracking.** Yaw/pitch are integrated from sent counts (exact while the player controls the camera and no limit is
  hit). After every game-driven camera move, and whenever a limit may have been hit, the Localizer re-estimates the pose by
  matching the frame to saved keyframes (ORB/AKAZE + homography; phase correlation for small offsets).
- **StationMap** (`knowledge/stations.yaml`, local): absolute poses of fixed targets (lever, chips, PAY, cashback tray, Market
  slots, board, microphone, Level Up). Table bet spots come from the **table plane**: four calibrated corners in angle space plus
  the standard layout geometry give every straight, split, street, corner, six line and outside cell.
- **Aimer.** Turn (human-parity angular speed) → settle (≥ 120 ms) → read the hover tooltip → **click only if the tooltip
  names the intended target** (e.g. "22 Straight", "LEVER", "PAY") → verify the effect (cash, stake, counter). On mismatch:
  correct from the tooltip/target position (servo) and retry ≤ 3, then re-localize, then pause and alert.
- **Shortcuts first:** R (Repeat Previous Bet), Space (All In/Out, Pass, Confirm, Continue) and Q/E are preferred over aiming
  whenever they do the same job (A15, A18 to confirm).

### 5.3 Perception
- Locked settings (`config/game_settings.md`): fullscreen 1920×1080 on DISPLAY1, English, FOV 60, Mouse Sens 50, V-Sync on,
  Game Speed per your answer. FOV and sensitivity are part of the camera model; the agent checks them at startup.
- **TooltipReader:** two tooltip styles (small box next to the crosshair; large panel bottom-centre with rarity and keyword
  side-notes). Fixed fonts on black boxes → glyph OCR for numbers, RapidOCR for prose, coloured spans kept (green =
  multiplier, yellow = condition, red = penalty).
- **HudReader:** cash and tokens, fixed top-right overlay, glyph OCR every frame (the cheapest state signal).
- **LcdReader:** target panel (spins left, day, reward, cashback, target paid/total), machine panels (Balls n/3, Mementos n/5,
  Bet Limit used/cap, Level Up cost), host monitor (BET × MULTIPLIER = win, TOTAL).
- **BoardReader:** live multipliers and chances from the payout board (the board already includes item effects).
- **WheelReader:** landing pockets (highlighted pocket outline) and the centre display (bet, stake, hits, mult), cross-checked
  against settlement.
- **OfferReader / IconMatcher:** offer cards and Market items; item identity is confirmed by hovering (tooltip name).
- **Stabilizer:** read only when the region has been stable ≥ 150 ms (idle 3D motion, host animation and lights flicker).

### 5.4 State validation and VLM escalation
- Every field carries a confidence and a source. Validators check money arithmetic (each chip add lowers cash by the chip
  value; Bet Limit used equals the table stake sum; settlement TOTAL equals the sum of lines; cash after settlement equals
  before + TOTAL; PAY moves cash into the target exactly), continuity (day only rises, spins only fall within a day), ranges.
- On failure: re-capture ×3 → alternate reader → VLM (only for unknown phases, unknown-item intake, or offline audit) →
  **pause and alert**. The solver refuses to act on low-confidence key fields. VLM output is never the sole source of a number
  used in a bet; the model loads on demand and unloads after 60 s idle.

### 5.5 Actuation
- `InputDriver` has two modes. **Pointer mode** (free cursor): absolute moves confined to the client area, minus the 16 px
  corner guard. **Look mode** (cursor locked): relative moves and click-at-crosshair, refused unless the cursor is clipped to a
  tiny rectangle inside the client area. Both check the kill switch and focus before every event (tested).
- `Verifier`: every action has an expected visible change (cash, stake, counter, phase); retry ≤ 2 with back-off, then
  Escape → re-detect phase → recovery playbook → pause and alert.
- Undo path: a wrong stake is removed with right-click on the same spot (verified by tooltip stake = 0).

---

## 6. Latency model (human parity)
| Parameter | Human-parity (all reported results) | Dev profile (testing only) |
|---|---|---|
| Decision-relevant perception rate | ≤ 10 Hz | unlimited |
| Reaction delay after the screen settles | ≥ 250 ms (+ processing) | 0 |
| Minimum think time | bet plan 0.5 s · relaunch 0.4 s · Market/offer 1.5 s | 0 |
| Max input rate | 4 clicks/s, 6 keys/s | 20/s |
| Pointer travel | `100 ms + 100 ms·log2(1 + D/W)` (Fitts-style) | instant |
| **Camera turn** | angular speed ≤ 360°/s with ease-in/out; `100 ms + 80 ms·log2(1 + θ/θ_target)` | instant |
| **Hover dwell before a click** | ≥ 150 ms (the time to read the tooltip) | 0 |

Per-step latency (capture, locate, perceive, decide, governor wait, aim, verify) is logged; reports show p50/p95.

---

## 7. Memory
| Tier | Contents | Storage |
|---|---|---|
| Working | phase, camera pose + confidence, last stable observations, pending action + expectation, frame ring | RAM |
| Run | every spin (bet layout, landings, payouts, relaunches), purchases, sells, offers seen/picked, inventory, target/pay history, belief snapshots, **decision rationales with top-k alternatives** | SQLite `runs.db` + JSONL |
| Long-term | item stats across runs, measured mechanics, landing calibration, perception exemplars, unknown-item queue, **camera calibration + station keyframes** | SQLite + `knowledge/` + `assets/` |
| Knowledge | item catalog (name, rarity, tooltip text, structured effect spec, icon hash), facts ledger, StationMap | YAML/JSON in git (art crops git-ignored) |

---

## 8. Decision-making

### 8.1 The day problem (confirmed structure)
State: cash C, tokens T, stakes left on the table S (winning stakes stay), spins left n, target remaining R, relaunch charges,
balls in slots, item states (e.g. Candle multiplier and its decay), live multipliers M, cashback tray, offer/Market contents.
Each spin: choose a bet layout B (and chip denominations) → balls land → win Σ stake_b × M_b × hits_b → losing stakes removed.
At day end the target must be paid from cash (A20: otherwise the run ends unless an item saves it).

### 8.2 Betting: day-target DP
```
V_0(state) = −∞ (or the item-save branch) if C < R at day end ; Value_next_day(C − R, T + reward, …) otherwise
V_n(state) = max over candidate layouts B and pay/relaunch choices of  E_outcome[ V_{n−1}(state') ]
```
- Exact payout distribution per layout: balls are independent draws over 38 pockets (A7) with item-modified multipliers read
  from the board; convolution over k balls; relaunch as a decision node.
- **Pay timing** (A16): paying early may end the day with a larger REWARD; the DP decides between paying now and spinning on.
- **Leftover value** `Value_next_day` starts as a heuristic (cash and tokens carried forward, rising targets) and is replaced
  by the learned value model (§8.4).
- Candidate generator: straights, splits, streets, corners, six lines, outside bets, at chip sizes 1/10/25/100/1k, spread
  layouts, "repeat previous" (A15), and All-In (hold Space). **Action cost** is part of the objective: each aimed bet adds
  ~1–2 s of human-parity time and a small mis-aim risk, so layouts with fewer distinct spots are preferred at equal value.
- Recon example: with the Candle at ×2.6–3.0, a straight paid 77–105 per chip, which makes broad inside spreads strongly
  positive EV. The solver must see the live board, not base payouts. Solver time target < 50 ms (benchmarked).

### 8.3 Belief over pocket probabilities
The board shows chances (uniform 1/38 on a plain wheel). Items can change pockets and colours (P2), so the belief is a
Dirichlet prior taken from the visible chances and item text, updated with observed landings. Calibration (Brier/ECE) is in
every report; systematic gaps get logged as measured facts.

### 8.4 Market, offers, builds
Heuristic tiers from item text + synergy tags → item statistics from logs → value model `P(win | state)` → rollout search in
the simulator → optional PPO. Each step is promoted only via DBS + real-game A/B tests. Token uses compete: Mementos, balls,
Level Up (Bet Limit), offer rerolls.

### 8.5 Simulator
Built from CONFIRMED facts (§3.1) plus flagged ASSUMED ones; items implemented from their tooltip text, by frequency; items
not implemented are excluded from simulated Markets. **Fidelity** = event-level match rate when replaying logged real runs,
reported next to every simulator-based number.

---

## 9. Evaluation and benchmarks

### 9.1 Perception Benchmark Suite (PBS), priority P1
- Labeled frames from recordings (auto-labeled by the current readers, reviewed by me). Grows with every failure.
- Metrics: phase accuracy, tooltip text exact-match, number exact-match (HUD, LCD, tooltip, monitor), item-ID accuracy,
  landing-pocket accuracy, unknown-item recall, **false-confidence rate**.
- Gates: phase ≥ 99.5%, numbers ≥ 99.9% after validation, tooltip names ≥ 99.5%, items ≥ 99%, false-confidence ≤ 0.1%.

### 9.2 Navigation Benchmark Suite (NBS), priority P1 (new in v4)
- **Offline part:** recordings store every sent look command with its frames, so relative poses are labeled for free.
  Metrics: re-localization error (degrees), phase-change detection, keyframe match confidence calibration.
- **Live part (short sessions, game in a run):** 500 hover-verified aims at random table spots and stations.
  Metrics: first-try hover success, mean aims per target, time per aim, **wrong clicks (must be 0)**.
- Gates: re-localization error ≤ 0.3°, first-try hover success ≥ 95%, wrong clicks = 0 / 500.

### 9.3 Decision Benchmark Suite (DBS), priority P2 (offline decision quality)
- Built from logged real decision states; no live game needed.
- Betting: exact regret under the same belief, robustness to ±10% belief perturbation and to ±1 misread chip.
- Market/offer: reference labels from heavy search (5,000 sim rollouts per option); agreement@1 and regret in estimated
  P(win), reported **with** simulator fidelity and the ASSUMED facts involved.
- Gate: a new agent version must not regress on DBS before it gets real-game time.

### 9.4 Real-game evaluation (scarce, milestones only)
Human-parity latency, fixed settings, unlock state noted, Steam mode per §1.4. ≥ 20 runs for milestone checks, ≥ 60 for claims,
Wilson 95% CIs, paired by character. Metrics: win rate, days reached, failure causes, interventions per 10 runs, wrong clicks,
VLM calls per run, latency p50/p95, assumptions in use.

### 9.5 Resource benchmarks (R13)
`bench/` samples every 250 ms: NVML (VRAM, utilization, power), PDH per-process GPU memory/engine, psutil CPU/RAM, WGC frame
rate as an FPS proxy. Scenarios: S0 idle · S1 game menu ✅ · **S2 game in run (pending)** · S3 +capture ✅ · S4 +perception ·
S5 +ONNX models · S6 +VLM idle · S7 +VLM burst · S8 simulator · S9 GPU training (game closed).
Budgets: agent + models VRAM ≤ 8 GB − game peak − 0.5 GB; game FPS drop ≤ 10%; agent RAM ≤ 6 GB; perception p95 ≤ 150 ms.
GPU training only with the game closed.

---

## 10. Dependencies

### 10.1 Runtime (`.venv-runtime`, `requirements/runtime.txt`, hashed)
Python 3.13 · `windows-capture` (+ `mss` fallback) · `pywin32` · `pynput` · `numpy` · `opencv-python` (full: needed by
windows-capture; also provides ORB/AKAZE for the Localizer) · `onnxruntime-directml` · `psutil` · `nvidia-ml-py` · `pydantic` ·
`orjson` · `PyYAML`. **To add in Phase 3:** `rapidocr-onnxruntime`. Optional external binary: `llama.cpp` + one 4-bit VLM GGUF.
No PyTorch, training or labeling packages in runtime (static test).

### 10.2 Development (`.venv-dev` = runtime + these)
Installed: `pytest`, `ruff`, `pip-tools`, `torch` 2.11 + `torchvision` (cu128). To add when needed: `timm`, `onnx`, `scipy`,
`numba`, `gymnasium`, `sb3-contrib`, `pandas`, `pyarrow`, `jinja2`, `hypothesis`.

### 10.3 Disk
92 GB free (measured 2026-11-26). Budget: venvs ~6 GB, llama.cpp + VLM 3–7 GB, **data capped at 5 GB** with pruning
(recordings from recon already use 2.1 GB; future recordings are JPEG at lower fps and pruned after labeling).

---

## 11. Expected performance (MEASURED where marked)
| Metric | Value | Status |
|---|---|---|
| Game VRAM at menu / CPU | 735 MB max / 9.4% of machine | **MEASURED** (S1) |
| Capture cost | +26 MB VRAM, +4.5% CPU, +122 MB RAM; 54 FPS delivered | **MEASURED** (S3) |
| Kill switch | hotkey 0.84 ms median; loop stop 2.6 ms; corner 10.5 ms | **MEASURED** |
| Camera gain | 0.823 / 0.845 px per count near centre; return residual 0 px | **MEASURED** |
| Lever → balls landed | ~12–15 s at Game Speed 1.0 | **MEASURED** (run 01) |
| Game VRAM in run | 1–2 GB | ESTIMATE → S2 in Phase 1 |
| Agent VRAM (classic + ONNX) | 0.3–1 GB | ESTIMATE → Phase 3/7 |
| VLM 3–4B Q4 loaded | 3–4 GB | ESTIMATE → Phase 7 |
| Perception p95 (classic path) | 30–150 ms | ESTIMATE → Phase 3 |
| Aim (turn + settle + hover-verify) | 0.5–1.2 s per target at human parity | ESTIMATE → Phase 2 (NBS) |
| Time per spin cycle (plan + bets + spin + settle) | 25–60 s | ESTIMATE → Phase 4 |
| Run length | unknown (days per Campaign unknown) | → Phase 1 (A14) |
| Real-game throughput | 1–3 runs/h | ESTIMATE → Phase 4 |
| Simulator speed | ≥ 500 runs/min on 16 threads | ESTIMATE → Phase 8 |

---

## 12. Phases and timeline (day 1 = 2026-11-27; assumes ≥ 10 h/day of bot time)

### 12.1 Why ~3.5 weeks
The first-person room adds a navigation layer and its own benchmark (+~3 days vs. v3). Real-time play remains the floor:
runs take hours of game time, and meaningful real-game results need dozens of runs.

### 12.2 Schedule
| Days | Phase | Claude's work | Gate (pass/fail script) |
|---|---|---|---|
| 1 ✅ | **0 Setup** | venvs, lock files, kill switch, guards, dev tools, sampler; S0/S1/S3 benchmarks | G0 ✅ passed 2026-11-27 |
| 1–3 | **1 Recon** (in progress) | finish run 01 to its end (A14–A21); S2 benchmark; record calibration sweeps and station keyframes; crop fonts (HUD, LCD, tooltip, monitor); item library from tooltips; `SCREENS.md` (phases + cues) | G1: every recorded phase typed; every A-assumption has a status; fonts cropped; ≥ 90% of seen items in the library |
| 3–5 | **2 Navigation** | CameraModel (wide-sweep calibration, turn limits), Localizer, StationMap, table-plane bet geometry, Aimer with hover-verify, PhaseDetector v1; NBS | G2: NBS gates (§9.2), incl. 0 wrong clicks in 500 aims |
| 4–6 | **3 Perception v1** | TooltipReader, HudReader, LcdReader, BoardReader, WheelReader, OfferReader, IconMatcher, RapidOCR; PBS v1 (~1,000 frames) | G3: PBS phase ≥ 99%, numbers ≥ 99.5%, tooltip names ≥ 99% |
| 6–8 | **4 Closed loop** | governor, verifier, planner, recovery, watchdog; scripted legal agent plays full runs | G4: 10 consecutive runs, ≤ 1 intervention, 0 wrong clicks → **M3 first autonomous run** |
| 8–9 | **5 State + memory** | validators, tracker, events, SQLite, knowledge loader with provenance | G5: 100% of injected misreads caught; replayed state matches the screen on 10 runs |
| 9–11 | **6 Decision v1** | payout engine (Monte Carlo-tested), day DP incl. relaunch and pay timing, belief, heuristic Market/offer policy; DBS v1 | G6: DBS betting regret ≈ 0; ≥ 20 real runs beat the scripted baseline → **M4 smart agent** |
| 11–13 | **7 Perception v2 + VLM** | CNN phase classifier, icon embeddings (trained in dev venv → ONNX); llama.cpp + VLM candidates benchmarked next to the game | G7: final PBS targets; ≤ 0.2 interventions/10 runs; VLM < 1 call/run; VRAM/FPS budgets met |
| 13–18 | **8 Knowledge + simulator** | structured item specs from tooltip text, simulator core, fidelity replay | G8: ≥ 95% event fidelity on implemented items; ≥ 500 sim runs/min |
| 16–24 | **9 Learned strategy** | item stats → value model → rollout search → optional PPO; DBS Market/offer suite | G9: each promoted version improves DBS and wins a real A/B (p < 0.05) → **M6** |
| 24+ | **10 Final eval + maintenance** | Endless objective, final report, patch-update procedure | Final report (local) |

**Milestones:** M3 ≈ day 8 (2026-12-04) · M4 ≈ day 11 · M5 robust overnight play ≈ day 13 · M6 ≈ day 21–24.
**Slip risks:** aiming reliability in the 3D room (+2–4 days), long runs, item variety (simulator effort).

---

## 13. Project layout
```
TrustYourGutAI/
├─ PLAN.md
├─ requirements/        runtime.in/.txt  dev.in/.txt  dev-torch.txt
├─ config/              game_settings.md  latency_profiles.yaml  budgets.yaml  agent.yaml
├─ docs/                STATUS.md  FACTS.md  SCREENS.md  AUTHORIZATION.md  BENCHMARKS.md  EXPERIMENTS.md
├─ knowledge/           items/*.yaml  rules/*.yaml  stations.yaml        (provenance required)
├─ assets/              fonts/ anchors/ icons/ keyframes/              (game art crops: git-ignored, local only)
├─ agent/tyg/           capture/ nav/ perception/ state/ memory/ decision/ actuation/ ops/ vlm/ main.py
├─ devtools/            tyg_shot  tyg_input  tyg_rec  tyg_game  tyg_calib  tyg_aimseq
├─ sim/  train/  eval/{pbs,nbs,dbs,realgame,reports}/  bench/  tests/
├─ models/              *.onnx, vlm/ (git-ignored)
└─ data/                (git-ignored) recordings/ runs/ shots/ perception_failures/
```

## 14. Risks
| Risk | Likelihood | Mitigation |
|---|---|---|
| Aiming error places a wrong bet | High without mitigation | Hover-verify before every click; effect check; right-click undo; NBS gate with 0 wrong clicks |
| Pose lost after game-driven camera moves or turn limits | Medium | Re-localization after every phase change; servo fallback; pause if confidence stays low |
| A settings change (FOV, sensitivity, resolution) breaks the camera model | Medium | Settings locked and checked at startup; re-calibration tool |
| 3D lighting, host animation, flicker disturb reading | Medium | Read text overlays (tooltips/HUD/LCD) rather than 3D surfaces; stabilizer; PBS gate |
| AI scores posted to the public leaderboard | **High** (batches online by your decision) | Never open LEADERBOARD or accept submission prompts; finished-run count in every report; switch to offline if the authorization doesn't cover it |
| VRAM contention | Low (game ~0.7–2 GB) | Measured budgets; VLM on demand; training only with the game closed |
| Misread → bad bet | Medium | Validators, confidence gates, solver refuses low-confidence states |
| Real-game throughput too low | High | Offline PBS/NBS/DBS; simulator; overnight batches; Game Speed (needs your OK) |
| Simulator fidelity limited (clean-room) | High | Fidelity reported with every sim result; claims only from real runs |
| Game patches change room, UI or items | High | PBS/NBS regression on recordings; keyframe refresh; unknown-item intake |
| Data cap (5 GB) | Medium | Lower-fps JPEG recordings, pruning after labeling |
| Bot input disrupts your PC use | Certain during bot windows | Agreed windows, kill switch, focus guard |

## 15. Next steps
1. Your answers to §2.4 (git OK, bot windows, Game Speed, Collection).
2. Finish run 01 (recorded): test A15–A21, play to the run's end for A14, record calibration sweeps and station keyframes,
   run S2. Update FACTS and STATUS.
3. Phase 2: CameraModel + Localizer + Aimer with hover-verify, NBS.

---

### Appendix: sources
- Steam store page: https://store.steampowered.com/app/4066520/ (retrieved 2026-11-25)
- Dubins & Savage, *How to Gamble If You Must* (1965): bold play in unfavourable games
- Local measurements and run 01 recon (2026-11-26/27): `docs/FACTS.md`, `docs/BENCHMARKS.md`, `data/` (local only)
