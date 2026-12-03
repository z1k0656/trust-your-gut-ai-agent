# Status

_Single source of truth for progress. Updated at the end of every work block._

**Current phase:** 2 (Navigation + first perception) **started 2026-11-30**. Phase 1 recon is functionally complete (G1 formal check pending: fonts beyond the HUD, keyframes). Phase 0 done (G0 passed 2026-11-27). Run 01 state: run 01 (Eric) cleared days 1–7 (Showdowns on days 4 and 7); paused at the start of day 8 (cash 293,111, tokens 4, Bet Limit Lv.6 = 8,000, target 500K/2M, 3 spins).
**Last update:** 2026-11-30

## Phase 0 checklist
| Item | State | Evidence |
|---|---|---|
| Disk ≥ 30 GB free | ✅ 92 GB free | `Get-PSDrive C` |
| v1 code-derived artifacts deleted (`research/`, `tools/dump_types.cs`, scratch copies) | ✅ | files removed |
| git repo initialised (`main`) | ✅ (no commits yet: waiting for your standing OK) | `.git/` |
| Folder layout, `.gitignore` (data, models, game-art crops excluded) | ✅ | PLAN.md §13 |
| `docs/AUTHORIZATION.md` with conservative default scope | ✅ (developer text not provided yet) | |
| `docs/FACTS.md` seeded (8 public, 6 local, 14 assumptions) | ✅ | |
| `config/` budgets, latency profiles, game-settings template | ✅ | |
| `.venv-runtime` (388 MB; ONNX Runtime **DirectML** provider available) | ✅ | `ort.get_available_providers()` → Dml, CPU |
| `.venv-dev` (runtime + pytest/ruff/pip-tools + **torch 2.11.0+cu128**, CUDA OK on RTX 3070) | ✅ | `torch.cuda.is_available() == True` |
| Lock files with hashes (`requirements/runtime.txt`, `dev.txt`; torch via `dev-torch.txt`) | ✅ | |
| Kill switch (physical Ctrl+Alt+F12 / top-left corner), sticky | ✅ | tests |
| Focus guard, window-confined SendInput driver | ✅ | tests |
| Runtime network guard (localhost only) | ✅ | tests |
| Dev tools: `tyg_shot`, `tyg_input`, `tyg_rec`, `tyg_game` | ✅ live-checked 2026-11-27 (launch, WGC shot, click, key, scroll) | `data/shots/p0_*`, `p1_*` |
| Resource sampler + `bench/run.py` (NVML + PDH per-process + psutil) | ✅ | S0 recorded |
| Benchmarks S1 (game menu) and S3 (game + capture, FPS proxy) | ✅ | `docs/BENCHMARKS.md`, `bench/results/20261127_*` |
| Live check: launch game, screenshot, confined click | ✅ | click on PRESS ANY BUTTON advanced to main menu |
| Live hotkey re-verification (`TYG_LIVE=1`) | ✅ 3/3 passes; latency 0.84 ms median / 1.03 ms max (n=10) | 2026-11-27 |

## G0 gate results (2026-11-26)
- `pytest`: **24/24 non-live tests pass**. The live hotkey test (real OS keyboard hook) passed once, then **failed once** on a later run while Palworld was the foreground app. Cause not yet known → **re-verify in a bot window**.
- Kill switch: input loop stops **2.6 ms median / 3.3 ms max** after a trip (n=20); corner detection **10.5 ms median / 10.6 ms max** (n=10). Budget 100 ms → **pass**. Hotkey path → **pending re-verification**.
- Input confinement: out-of-window points, unfocused game, closed window → refused, nothing sent → **pass**.
- Network guard: TCP/UDP to external IPs and hostnames refused before sending; localhost allowed → **pass**.
- Static rules: no forbidden APIs/paths in code; runtime venv contains no dev packages → **pass**.
- Disk → **pass**. Baseline benchmarks: S0 recorded but **not a clean idle baseline** (Palworld was running). S1/S3 pending.

## G0 bot-window results (2026-11-27)
- Hotkey kill switch: **pass** (3/3 live test runs; detection 0.84 ms median, 1.03 ms max, n=10; nothing else was foreground except Claude). The 2026-11-26 failure did not reproduce; likely related to Palworld having focus.
- Game v1.05 launched via `steam://rungameid/4066520`; window "Trust Your Gut", **fullscreen 1920x1080 at screen (0,0)** on the primary monitor.
- WGC capture works on the fullscreen game: **54 FPS** delivered (warning screen).
- Resources (30 s each, warning screen; nothing else heavy running):
  - S1 (game only): game **735 MB VRAM max**, 9.4% machine CPU, 1.32 GB RAM; GPU 41% util, ~145 W (3D scene, V-Sync on).
  - S3 (game + capture): agent adds **26 MB VRAM, 4.5% CPU, 122 MB RAM**; game unchanged. System VRAM in use 2.27 GB of 8 GB, which leaves about 5.2 GB for models (before the 512 MB margin).
- **Bug found and fixed:** the fullscreen client starts at screen (0,0), which overlaps the kill-switch corner. The bot could have tripped its own kill switch by clicking near the game's top-left. `InputDriver` now refuses any point within 16 px of screen (0,0) (`CORNER_GUARD_PX`), with a new test. ruff + pytest: 25 passed, 1 live skipped.

## Phase 1 recon log
- 2026-11-27: read every Options tab without changing anything; findings in `docs/FACTS.md` V1–V6 and `config/game_settings.md`. Key results: Game Speed exists (A12 confirmed), no CRT/filter option (A13 refuted), runs likely include **first-person 3D movement and mouse-look** (WASD, Kick, FOV, camera sensitivity): this affects perception (PLAN §5) and needs checking in the first run.
- Not touched on purpose: LEADERBOARD, COLLECTION (opening it clears its NEW badge), any setting value.
- 2026-11-27: you chose a new run over your save. Run 01 started with **Eric** (Health Insurance gives a safety net on the first missed target). Recorded at 4 FPS to `data/recordings/run01/` (stopped after the recon; deleted 2026-12-01 to free space). Findings V7–V14: the run is a **first-person 3D room with mouse-look** (A2 refuted), day 1 = 3 spins to reach a target of 200, an in-room Market sells items for tokens, a payout board lists standard inside bets, 60 s idle changed nothing.
- 2026-11-27: you decided unattended batches also stay **online** (recorded in AUTHORIZATION.md and PLAN.md §1.4).
- 2026-11-27: you approved **betting while Steam is online**. Risk: if a run ends, the game may post the score to the public leaderboard. The bot never touches LEADERBOARD or any submit prompt.
- Run 01 day 1 played through the dev tools (recorded in `data/recordings/run01b/`, deleted 2026-12-01 to free space): spin 1 (1 on Red, ball on 0, relaunch gave 34, +1); bought Candle + Double Yolk Ball; spin 2 (5 chips, Red hit); spin 3 (25 chips on inside bets with Candle x2.6: cash 8 to 170). Took cashback twice, paid the target 100 to 200: **day 1 cleared**. Day 2: target 200/500, chose the offer **Free Friday**. Paused at the start of day 2 (cash 90, tokens 3, Balls 2/3, Mementos 1/5). Findings V15-V26 in `docs/FACTS.md`.
- New dev tools: `InputDriver.look()` / `click_here()` (relative mouse, refused unless the game holds the cursor locked; tested), `tyg_input.py look|aim|here`, `tyg_calib.py` (camera gain via phase correlation), `tyg_aimseq.py` (aim and click a list of points).
- **What this means for the agent:**
  1. Aiming must be **closed-loop**: aim, capture, check the hover tooltip, correct. An open-loop sweep drifted (2 of 24 chips landed on 1st Dozen).
  2. **Hover tooltips are the best perception source**: clean text naming the bet or item, stake, chance and effect. First perception component: a tooltip OCR reader.
  3. The game moves the camera itself for wheel, settlement, day-end and offer phases. The bot needs a phase detector (cursor lock state + screen classifier) and saved poses for Market, target panel, table, lever and board.
  4. Items change the maths a lot (Candle made inside bets strongly +EV), so decisions must use item text and the live multipliers from the board.
- **Plan impact:** PLAN.md §5 assumed fixed 2D screens. Runs need camera control (look at a station, then read it) and per-station perception. A PLAN revision is due before Phase 2.

### 2026-11-27, second bot window (run 01 days 2–4)
- S2 benchmark (game in a run): game 1.17 GB VRAM, 16.5% CPU, 1.8 GB RAM (`docs/BENCHMARKS.md`).
- Strategy that worked: **cover all 36 numbers with six lines** (6 aimed spots) and scale the stake with the Bet Limit; with 3–4 balls per spin almost every spin pays. Cash went 90 → 419 → 990 (day 2), 730 → 4,113 (day 3), 2,663 → 4,423 → 8,406 (day 4). Targets paid: 500, 2,000, 8,000.
- Confirmed A15 (hold R on a spot repeats the layout), A17, A19, A21; A16 partly (full pay ends the day early). New facts V27–V41: hit-stacking ×1.5, PAY = target/12 and hold-to-pay, one Level Up per day, Reserve balls, Showdown day and its modifier, the permanent Death Pocket chosen by the player, heat pockets, Recharge toggle, 17 more items, 6 more offers.
- **Navigation progress:** `agent/tyg/nav/camera.py` (pinhole camera model, 15 tests) replaces the linear pixel gain. With a pitch guess of −30° from the table pose, **13 of 19 hover-checked aims hit the exact spot on the first try** (the others landed one spot over and were corrected by ½ cell). The day-start table pose is a reliable anchor; reversing look sums is exact. `tyg_aimseq.py` gained `--hover-shots` (hover-verify pass) and `--start`.
- One missed click: the camera shifted ~35 px between hover and click once (cause unknown; possibly a game camera nudge). The agent must re-check the tooltip **immediately** before clicking, and verify the effect after.
- Recordings: `data/recordings/run01c/` (2 FPS).

### 2026-11-30 bot window (run 01 days 5–7)
- Game relaunched (it had been closed); CONTINUE restored the run exactly (V42).
- **Strategy change that won the run so far:** from day 5 the targets outgrew even coverage (~1,800/spin vs 22,000 needed). Switched to **bold play: All In (hold Space) on straight 31**, a heat pocket and the Highest Bet, which gets the heat bonus (×37–60). Results: day 5 missed twice, Health Insurance gave +2 spins, then hit (cash 4,361 → 111,387). Day 6 hit on spin 1 (→ 160,363). Day 7: first spin hit the **Death Pocket** (lost 7,996), second spin double hit at ×60 (→ 518,113). Paid 30K, 150K, 500K.
- Also partial-paid targets early to raise the per-spin cashback (10% of paid; reached 27,500/spin on day 7).
- New facts V42–V51 (resume, All In/All Out, Health Insurance, targets to 2M, Bet Limit to Lv6, heat multipliers, Death Pocket settlement, Showdown every 3 days, 37-pocket chances, collection unlocks).
- Aiming: chained relative turns drift on big moves; every bet was still hover-verified before placing (0 wrong bets). Recording: `data/recordings/run01e/` (1 FPS).

## Phase 2 log
- 2026-11-30: you chose to start coding (run 01 stays saved at day 8 as a test bed).
- `agent/tyg/perception/glyphs.py`: glyph OCR engine for the fixed-scale pixel fonts (colour mask → split at empty columns → template match with confidence + margin to the runner-up; learn from labeled crops; .npz library, git-ignored).
- `agent/tyg/perception/hud.py`: HUD reader (cash white, tokens yellow; keeps only glyphs inside the translucent black HUD boxes; validates comma grouping).
- **PBS v0** (`python -m eval.pbs.hud --build`): 40 hand-labeled full-res frames (`eval/pbs/hud_labels.csv`, labels in git, frames local). **Cross-validated exact match 40/40 = 100 %**, all high-confidence; 18 more unlabeled frames all read correctly (checked against the play log). **Latency 9.6 ms p50 / 10.5 ms p95** (budget 150 ms). Library `assets/glyphs/hud.npz`: 33 templates for `,0123456789`.
- Found: HUD boxes are translucent (≈35 over bright scenery), so the "inside a box" test uses ≤ 70.
- Tests: 49 pass (8 new: synthetic glyph-engine tests, HUD negative, PBS check that runs when local frames exist).
- Next: tooltip title reader (needed for hover-verify) → Aimer. The tooltip font needs more full-res samples: a hover-only sweep over all table spots and stations (no clicks) in the next bot window gives labeled data for both the tooltip reader and the NBS.

- 2026-11-30 hover-only sweeps of the table (`devtools/tyg_sweep.py`, no clicks/keys; run 01 untouched at day 8): `table01` 750 points at fixed 330 ms settle; `table02` with a stability wait. Findings:
  - The tooltip **grows in** when the hovered spot changes; until it settles the title is drawn smaller. Settle time from the move: **121 ms median, 538 ms p90, ~700 ms max**. Runtime rule: accept a tooltip only after two identical reads (Aimer) and the tallest glyph ≥ 21 px.
  - The title part of the box is slightly translucent and the font edges are filtered, so edge pixels vary with the scenery behind; the lower half (stake line) is clearly translucent. Matching is IoU-based (tolerant), and grouping for labeling clusters titles at IoU ≥ 0.7.
  - After 750 relative turns, turning back by the summed counts missed the reference view by (−9, −30) px (likely a pitch clamp at the low edge). **`agent/tyg/nav/localizer.py`** (phase correlation vs. a saved view → one corrective turn) brought it back to **0.3 px**.
  - New: `agent/tyg/nav/aimer.py` (turn → stable tooltip read → click only if it matches, re-checked just before the click; spiral retries; never clicks a non-matching spot; tested with a fake world), `agent/tyg/perception/tooltip.py` (box detection anchored to the box's top row, fixed title band, icon cut-off), `eval/pbs/tooltip.py` (cluster → contact sheets → labels → cross-validated PBS).

- 2026-11-30/12-01 tooltip + navigation results:
  - Tooltip PBS (`python -m eval.pbs.tooltip eval`): 117 titles / 536 crops labeled (suggest-then-verify on contact sheets). In-sample 536/536. **Cross-validated: 0 wrong-and-confident reads** (unseen characters are rejected, never guessed) after raising the glyph confidence floor to 0.95 (wrong reads peaked at 0.897, correct reads are 1.0). Spot map `knowledge/table_spots.json` (115 spots).
  - Live NBS (hover only, `python -m eval.nbs.live`): 100 aims 97 % success / 89 % first try after waiting for a settled tooltip; 200 aims 199/200 with finer retry steps, first try 91 % until one drift event at aim 160. Re-localize-on-miss added. **The 500-aim gate is not run yet**: the attempt stopped when the game released the mouse lock (safety interlock refused input, cause unknown). `live.py` now logs every aim, waits up to 10 s for look mode, and stops cleanly with a screenshot.
  - Localizer response threshold lowered to 0.08 (same view under changed lighting 0.21, unrelated view 0.004).
- 2026-12-01 **phase detector** (`agent/tyg/perception/phase.py`, anchors in `knowledge/anchors.json`, art in `assets/anchors/`): 13 phases (loading, boot warning, menu, options, character select, offer, convert, showdown, wheel, settlement, dialogue, room, unknown) from template anchors (white-text masks for the bottom-right prompts PASS / NEXT BET / CONFIRM / CONTINUE / SKIP), letterbox bars, HUD token box; plus `PhaseTracker` (2-frame debounce).
  - Labeled set: 440 screenshots (`eval/pbs/phase_labels.csv`; non-room checked by name + view, room spot-checked 48/317 by eye).
  - **Out-of-sample** (`python -m eval.pbs.phase_recording run01e`): 1,544 recorded frames; reviewed sample 39/41 correct (misses: a settlement frame under an UNLOCKED banner and a showdown frame with SKIP, both read as dialogue: same key, harmless); 6 single-frame flickers (handled by the tracker); **10.5 ms per frame**.
  - Lessons: the settlement camera is not fixed (monitor shifts 25–85 px), so its anchor is the whole monitor searched ±60 px; the wheel close-up angle varies, so the wheel anchor is the centre display text.
- Panel readers (target LCD, Bet Limit, settlement totals) **deferred to after the next game session**: they need saved station views (keyframes) so the panels appear at fixed screen positions. Cash/tokens already come from the HUD reader.

- 2026-12-01 game session (hover only, run 01 untouched at day 8):
  - **NBS gate run: 500/500 aims successful, 0 wrong targets**, first try 78 % (350 + 150 aims). Gate requirement of ≥ 95 % first try not met yet.
  - Localizer fixes found live: (1) room lighting flicker drops the correct view's response to ~0.07 → `measure_consistent` takes 5 samples and majority-votes (agree within 3 px); (2) the crosshair tooltip is screen-fixed and created a competing zero-shift peak → blanked before correlating. After the fixes the measured offset is stable to ±0.1 px.
  - Self-calibration (`python -m eval.nbs.refine`): successful aim offsets are folded back into `knowledge/table_spots.json`. First try 66 % → 82 % → **90.5 %** over three 200-aim rounds (all 600 aims successful, 0 wrong); a later 100-aim check with a new seed gave 78 %, so the rate varies with which spots are drawn. The agent should keep refining from its own aims during play.
  - **Stations** (`devtools/tyg_station.py`, `agent/tyg/nav/stations.py`, `knowledge/stations.json`): `target` (−936, −470), `market` (−1510, −360), `board` (1300, −600) counts from the table view; keyframes in `assets/keyframes/`. Round trips return within 0.5 px. The table view already covers the machine (lever, Level Up, Bet Limit, chips).
  - Hover sweeps with full frames: `machine01` (403 points, table view) and `market01` (551 points, market view). New tooltip titles labeled: PAY, LEVER, Cashback, Upgrade Bet Limit, Ring for Reroll?, Recharge Toggle, and item titles (some in rarity colour, e.g. blue for Rare). Fixed targets → `knowledge/station_targets.json`; **live check 18/18** (17 first try).
  - Tooltip reader fixes: rarity-coloured titles (bright-mask fallback); "?" is a real character, so the unknown-glyph marker is now U+FFFD; box edge picked as the true edge nearest row 585 (a dark pipe above PAY fooled it); hard-example variant learning. Tooltip PBS now 590/590 in-sample, **0 wrong-and-confident in cross-validation**; confidence floor 0.97 with exact-match override (an unseen 'O' read as 'D' at 0.962 in CV).
  - LCD panel readers: panels are now at fixed positions in the station views, but all current images show the same day-8 values; varied values will come from autonomous play.
  - Data: 4.5 GB of the 5 GB cap (recordings 3.3 GB).

## Phase 4 log (closed loop)
- 2026-12-01: deleted the day 1-2 recordings (run01, run01b; 2.1 GB) with your OK; data now 2.38 GB of 5 GB.
- 2026-12-01: first version of the play agent, written and tested offline (no game input):
  - `agent/tyg/play/agent.py`: phase-driven loop. Room: take cashback -> pay if cash (+ stakes) covers today's rest -> Level Up when it helps -> All In on one spot -> pull the lever. Wheel: PASS; settlement: SKIP/CONFIRM; dialogue: CONTINUE (all Space). Any other phase, a failed check, or 120 s without progress -> **pause with screenshot and reason**.
  - Safety: Space outside the room only when the prompt was seen in two observations and is still there right before the key, and never again until that prompt is gone (in the room Space is All In/All Out). Every room action is hover-verified (`Aimer.aim(act=...)`) and its effect checked on the HUD.
  - `agent/tyg/play/policy.py`: **scripted baseline** (not the Phase 6 decision engine): bold play on a nested ladder around 31 (Black, 3rd Dozen, 31-36 Six Line, Corner, Split, Straight), choosing the safest rung whose win covers what is owed.
  - `agent/tyg/play/state.py`: tracked run state (day, target paid, Bet Limit level, stakes, spins used), saved to `data/runs/<run>/state.json` after every change.
  - `agent/tyg/actuation/governor.py`: human-parity pacing from `config/latency_profiles.yaml`.
  - `agent/tyg/play/live.py` + `devtools/tyg_play.py`: live runner (events.jsonl, half-res frame per phase change, stop screenshot).
  - Tests: `tests/fake_game.py` (scripted game following FACTS rules) + `tests/test_play_agent.py`; 79 pass, 1 live test skipped.
- 2026-12-01 **first live test** (your OK: play run 01 day 8; data/runs/run01/):
  - Before the start, cash was 621,111 (not 293,111): a winning spin (8,000 x 42) had been played on day 8 outside the agent, so fewer spins were left than tracked.
  - The agent turned the camera from the post-settlement angle back to the table view (new coarse step: up to 3 turns along the measured shift, then the strict match), took the cashback (aim 1st try), clicked Level Up (Lv.6 -> 7, 6 tokens), pulled the lever (1st try), pressed PASS and CONFIRM with prompt checks. Spin lost (4 balls: 30, 9, 6, 19).
  - Bugs found and fixed: (1) the HUD counters animate, so the Level Up looked like it failed -> HUD values now count only when two reads >= 0.3 s apart agree, and after an action the agent waits for the change; (2) settlement opens with a static monitor that looks like the room -> after the lever, "room" is only trusted once a settlement was confirmed (60 s fallback). Tests for both (14 play tests).
  - Day 8 then ended with 0 spins left and 500K/2M paid: **run 01 is over** (V52, A20 confirmed). The agent paused on the dark run-end room (pose lost), as designed. New phase `run_end` ("CUT!" screen, anchor added; phase PBS still 429/429) ends a session cleanly.
  - The CUT! screen shows a leaderboard automatically, including the run's own entry (the finished run was posted, as accepted under "Keep online"). Nothing was clicked on it.

- 2026-12-01 **new runs** (your OK): RESTART starts a run at once (V57). run02 lost day 1 (5 spins incl. Health Insurance). **run03 cleared days 1, 2 and 3 autonomously** and the day-4 Showdown lever (new handler), then the target bookkeeping broke: run 03's day-4 target was 10K, not 8,000 (V56).
  - Fixed live, each with tests: camera recovery after game-driven moves (patch matching where two patches must agree + search turns; a single correlation score once misidentified the table as the target view), per-station fixed-content regions (the Market stock changes per run), empty cashback tray (no tooltip), unreadable HUD for a moment -> retry, cash and tokens read independently, HUD glyphs for token counts 6-23 (52 labeled frames; cross-validation now requires 0 confident errors), a mis-refined "31 34 Split" spot, Market items named in the bottom panel (new `perception/item_panel.py`, reads "GOLDEN PIGGY BALL").
  - Safety record so far: every room click hover-verified, Space only on confirmed prompts, **0 wrong clicks**.
  - Next: **target panel reader** (spins left, day, paid/total; crops now saved to `data/lcd/` at every Market visit), then ball buying live, Level Up with readable tokens, offers (microphone), CONVERT screens.

- 2026-12-01 **unattended batch (runs 05-08): 4 consecutive runs with no pause and no intervention.** Reached day 6, 6, 3 and 7 (days cleared in a run: up to 6; Showdowns on days 4 and 7 handled; Death Pocket placed on a green pocket each time; balls bought on day 1-2; Bet Limit up to Lv.5). Run results come from the placeholder strategy (bold bets around 31), not the Phase 6 decision engine.
  - Live fixes during the batch: Showdown modifier "You cannot remove placed bets" (All Out does nothing -> stake kept, plan around it); camera recovery now uses **ORB features + homography** (`FeatureMatcher`; recognised every hard frame, rejects the floor), with translation patches as fallback; released mouse lock in the room = wait; HUD glyph library up to 10 variants per character (53 labeled frames).
  - Aims in runs 05-08: 232, of which 228 verified (the 4 misses were optional Market baskets with no ball), first try 69 %; 176 Space presses, all on confirmed prompts; **0 wrong clicks**.
  - Known gaps: day targets differ between runs (V56), so the agent's paid/total bookkeeping can be off (it overpaid into the next day twice, harmless); **target panel reader** is next (95 panel crops collected in `data/lcd/`). Offers (microphone) are ignored, Market balls only, no relaunch decisions.

- 2026-12-01 **target panel reader** (`agent/tyg/perception/target_panel.py`, PBS `python -m eval.pbs.lcd`): reads spins left, day, cashback and target paid/total at the Market view. 95 crops from runs 03-08 labeled (`eval/pbs/lcd_labels.csv`; crops local in `data/lcd/`).
  - The panel is a texture in the 3D room, so glyph pixels vary between frames: fields are cut after template-locating the panel; the TARGET box's progress bar is handled per column (filled part = dark text on light, decided from the margin rows); touching glyphs are split, commas split off, digits cut by the bar's edge merged; glyphs are classified by nearest neighbour on 10x16 thumbnails (+ width/position), accepted only with a clear margin over the runner-up.
  - **Leave-one-run-out: 48/95 complete readings, 0 wrong-and-confident**; per field day 88/95, spins 73/95, target 63/95 (the rest rejected, never guessed). In-sample 84/95. 26 ms per read. Accuracy grows with the crops the agent keeps saving.
  - Play agent: every room turn starts at the Market view, reads the panel and overrides its tracked day / paid / total / spins left with every confidently read field (test: a run-specific 10K day-4 target stops the agent from paying as if it were 8,000).
  - Live check not run yet: the game window was not in the foreground (focus guard), so nothing was sent.

- 2026-12-01 **live check of the panel reader (runs 09-12)**: 83 panel reads; day read 77x, spins 73x, paid/total 41x; all totals match the known targets (day-4 totals of 8,000 and 10K both seen live); Health Insurance's +2 spins were picked up from the panel. Runs reached day 7, 6, 6, 4.
  - Live fixes: Split removed from the bet ladder (thin target, a chip on it hides it); an old stake that cannot be hovered for All Out is left on the table instead of pausing; a failed aim now re-finds the camera pose and retries once with a wider search (SPIRAL_WIDE, +-80 counts): one 55-70 px pose error after a turn put the lever outside the normal pattern.
  - **Batch record: runs 10 (from day 3), 11 and 12 back to back with no pause**; earlier runs 05-08 likewise. 0 wrong clicks.
  - 80 new panel crops in `data/lcd/` are not labeled yet (more data -> higher read rates).

- 2026-12-01 **decision engine v1 + offers + more panel data** (offline; live check pending, the game was not in the foreground):
  - Panel reader: 79 more crops labeled (174 total). Target line now checked for structure (well-formed numbers, paid <= total, total one of the known targets). Leave-one-run-out: **102/174 complete reads (was 63), 0 wrong-and-confident**; per field day 165, spins 152, target 125 of 174.
  - **Day planner** (`agent/tyg/decision/day_planner.py`): dynamic program over the day's spins and wealth, valuing the end of the day by the chance of clearing *tomorrow's* target too. Options: Black, 3rd Dozen, Six Line, Corner, Straight 31 (All In only for now), one chip, pay the rest ("secure"), or pay all but one PAY step and keep spinning for cashback ("squeeze", run 01's trick, valued by re-solving the rest of the day). Uses balls, Bet Limit, cashback, Death Pockets.
  - Measured from 40 logged wins: a bet wins if any ball lands on it, paying stake x mult x 1 / 1.25 / 1.5 for 1 / 2 / 3 hits (FACTS V61). So with 3 balls Black wins 85 % of spins: multi-ball outside bets are the growth engine.
  - Measured live: one PAY click = one step; the lever does nothing with an empty table (V62).
  - Upgrades: balls first, then Level Up every day when affordable (the planner shows the Bet Limit is the main constraint from day 4).
  - Simulator (`sim/strategy_sim.py`, rules from FACTS, no items/offers): 300 runs each, fixed tactic vs planner: day-1 losses 162 -> 42, mean days cleared 0.95 -> 2.24, reach day 5+: 3.7 % -> 28.3 %.
  - **Offers** (`agent/tyg/perception/offers.py`): microphone found by colour in the table view, checked under the crosshair before the click; cards recognised by their icons (text too small and slanted; icon matching recognised every offer seen twice at another card position, unknown ones are never taken). Preference: Collector, Small Collection (ball slots), Golden Egg, ...; Dynamite never; Chili Peppers not yet (its pocket screen is not handled). Offer screens are saved to `data/offers/` for labeling.
  - Tests: 104 (planner, squeeze, one-chip, offers, panel structure).

- 2026-12-01 **live planner runs 13-19, measured odds, runs 20-22**:
  - Runs 13-19 with the planner on the uniform-pocket model: mean 3.7 days cleared (runs 03-12 with the fixed tactic: 4.8). The simulator was far off reality (0.95 days for the fixed tactic), so the logs were checked per bet spot.
  - **Measured bias (FACTS V65):** straight 31 wins about 38 % of spins (54/141) and split 31|34 42 % (17/40), against 2.6 % per ball on the board; Black 81 % (51/63) fits the uniform odds with 2-3 balls. Cause unknown (assumption: balls favour a small or the highest bet). `eval/calibrate_bets.py` writes `knowledge/bet_calibration.json`; the planner uses these rates for spots with >= 10 spins. Simulator with the measured rates (300 runs): fixed tactic 4.33 mean days cleared, planner 5.76; 137/300 planner runs clear all 8 days of the 2M target.
  - The tactic now changes with the situation (one planner, no fixed ladder): a straight when far from the target, Black to grow with 2-3 balls, pay all but one step ("squeeze") when the target is in reach, secure when it is safe, one chip just to keep spinning for cashback.
  - Live fixes: the 1-chip is selected before a one-chip bet (a spot click adds nothing without a selected chip); a soft lock (no cash, nothing staked, spins left) ends the run via the pause menu (FACTS V64) and the batch restarts; any token drop counts as a Level Up (a Showdown modifier raised its cost by 2); tooltip numbers drawn yellow on red are read.
  - **Runs 20-22 (calibrated planner, back to back, no pause): 7, 9, 2 days cleared** (mean 6.0). Run 21 paid the 2M day-8 target and the 10M day-9 target and ended on day 10 (75M); run 20 ended on day 9 (10M). Offers were read and taken (Late Game Player, Free Friday, Small Collection x2, Fast Charger, Salesman); unknown cards are skipped. 0 wrong clicks.
  - Panel reader: from day 8 the LCD shows amounts with K/M suffixes ("500K / 2M", "2M / 10M", "10M / 75M", cashback "1.00M"); the reader did not know 'M', so days 8-10 ran on tracked values. 97 more crops labeled (271 total, including 34 with 'M'). Leave-one-run-out: 174/271 complete reads, 0 wrong-and-confident; days 9-10 targets added to the tracked table.
  - Bottleneck now: days 9-10 (10M, 75M) with a Bet Limit of 16-32K. Stakes far above the Bet Limit (64K at an 8K limit) turned out to be Late Game Player (next entry), not a growing stake.

- 2026-12-01 **Late Game Player, offer catalogue, spins per day** (offline; live check pending):
  - Late Game Player measured (FACTS V67): Bet Limit x0.5 on the day's early spins, x8 on the last spin. The planner now uses the limit per spin (`Day.late_game`, `RunState.cap_now`); before, it planned with the base limit and the agent skipped the All In when the old stake already reached the base limit. Simulator (300 runs, measured odds): without it 2 runs clear day 9+ and none day 10; with it from day 2, 87 clear day 9+ and 20 clear day 10 (75M), same mean days. It is now the second-best offer (88), behind Collector.
  - Offers: all 39 saved screens labeled (113 cards, 30 offers, 17 of them new). Icon templates are now learned per card position from the labels (`eval/pbs/offers.py`, 130 templates): leave-one-screen-out **95/113 right, 0 wrong-and-confident** (the batch logs before: most cards unknown; one Collector missed). Values for the new offers: Longer Life 86, Pile Up 80, Investment 55, Quick Tip 50, ...; offers that need an unhandled pocket-choice screen (Switch Sides, Trident, Gold Mining, Chili Peppers) and Paint Job (turns Black red) are never taken.
  - Fixed: the panel's spins-left above 3 was clipped to 3 (Health Insurance's +2 on a full day, Longer Life). Spins per day now follow the offers (Longer Life +1, Fast Forward -1) and the panel.
  - Tests 117 (+Late Game limit, spins per day, offer icon gate, offer safety); suite 134 s. The LCD gate test was made ~6x faster (the learner rebuilt its classifier for every glyph; same results).
  - Fixed: three source files had been written by PowerShell with a BOM and double-encoded characters ("Â§"); repaired.

- 2026-12-01 **live run 23 (batch stopped by the user's kill switch in run 24, day 1)**: run 23 cleared 8 days. Offers read confidently and taken (Borrowed Time, Salesman, Small Collection, Golden Egg, Quick Tip); Trident, Chili Peppers, Keychain, Paint Job skipped. Borrowed Time's 4 spins were used. M amounts read on days 8-9. Late Game Player not offered (x8 not yet seen live with the new planner).
  - Found: on day 9 (2.7M cash, 8M owed, 3 spins) every bet was valued 0 because day 10 (75M) looked hopeless, so the agent only placed one chip and lost. Fixed: the planner now maximises expected days cleared (today + tomorrow); replayed, day 9 now bets 64,000 on straight 31 (value 0.05).
  - (Done 2026-12-02: full suite and simulator, see next entry.)

- 2026-12-02 **planner objective tuned, runs 25-27**:
  - Objective: tomorrow's chances plus a small credit (0.1) for clearing today. Simulator, 300 runs, measured odds: old objective 5.76 mean days / 2 runs clear day 9; "expected days cleared" 5.46 / 59 (worse early play); **credit 0.1: 5.92 / 68** (79 % reach day 5+). Test: run23's day-9 situation now bets straight 31.
  - **Run 25: 9 days cleared** (best so far; day 9 = 10M paid after a 256K straight hit), lost day 10 (75M). Run 26: 6 (day 7 lost after 5 straight misses in a row with 316K of 350K). Run 27: 7 (Late Game Player from day 3; the x8 last-spin All In worked live: 64K, 128K, 256K; day 8 lost when the 256K straight missed). Live mean over runs 23-27 (run 24 stopped by the user): 8, 9, 6, 7 = 7.5 days (runs 20-22: 6.0; fixed tactic runs 03-12: 4.8). No wrong clicks.
  - Fixes: offers that add Bet Limit levels are now counted (Investment +2, Pile Up +1, Fast Forward +1 per day end; run 25 played days 7-9 with Lv.9 in mind while the screen showed Lv.11); when the lever does not start a spin (Showdown "bet spots played on the previous spin become locked", FACTS V69) the agent puts one chip on a spot not played yet and pulls again; days advanced by the panel now count in the run summary.
  - Not handled yet: the main menu / character select (started by hand with NEW RUN, Eric, ROLL CAMERA); pocket-choice offers; day 10 (75M) needs about x8 the Bet Limit (only Late Game Player gets there).

- 2026-12-02 **user review + research + item knowledge**:
  - User's points: Relaunch never used (missing feature); offer days lost (bug: one microphone try per day, FACTS V73); too slow (36 s per spin: ~half camera trips to the Market every spin, ~third wheel animation); estimate requested. The user set **Game Speed to 3x**.
  - Research (docs/RESEARCH.md): Campaign = 10 days; base targets to 50M on day 10 (our 75M = Showdown "Target +50 %"); Showdown rule pools for days 4/7/10; consumables; a named black build. **Pity confirmed in our logs (FACTS V72)**: straight 31 wins 14 / 41 / 57 / 73 % after 0 / 1 / 2 / 3 losses; the streak carries across days.
  - No public site lists all 104 Mementos / 49 Balls (www.trust-your-gut.wiki has no item names; trustyourgut.wiki names ~5; the Steam guide names ~10). `knowledge/items.json`: 19 Mementos, 13 Balls, 5 consumables (CONFIRMED from our tooltips V40, or ASSUMED from the guides).
  - **Icon catalogue** (`agent/tyg/perception/item_icons.py`, user's design): the first confident title read of a Market item stores its picture (crop at the crosshair, `assets/items/icons.npz`, review copies in `data/items/`); afterwards `recognize_item()` names it from the picture alone (score >= 0.80, lead >= 0.10, else unknown -> hover). Learning is live from the next run (ball baskets); recognition is used once the agent shops for Mementos. Tests: synthetic learn / recognise / unknown / save-load.
  - .gitignore: game-art crops in assets/offers, assets/lcd, assets/items stay local.
  - **Plan**: step 1 = pity-aware planner (cheap losing chips on 31 build the streak, All In when the win chance is high), Relaunch after a losing spin, microphone retries, fewer Market trips, start from the main menu. Step 2 = Mementos and special balls (buy, place in order: + before x). Step 3 = Endless.
  - **COLLECTION captured** (user's OK): 78/104 Mementos and 38 of the 40 unlocked Balls (two missed by the scan) read from the in-game COLLECTION screen (pause menu -> COLLECTION; clicking a cell selects it, hovering does not; the grid scrolls one notch per wheel event; clicking a half-visible cell scrolls the grid). Transcriptions: `knowledge/collection_mementos.tsv`, `knowledge/collection_balls.tsv`, merged into `knowledge/items.json` as CONFIRMED (83 Mementos, 39 Balls incl. 5 + 1 from guides). Item pictures: `assets/items/collection/` (reference only: the Market shows items in cages at another angle, so in-run recognition still learns from the first hover). Tool: `devtools/tyg_collection.py`. The 26 locked Mementos and 9 locked Balls show unlock conditions instead (e.g. "Complete a run with Vincent Hale", "Win a run without playing an Outside Bet", "Remove Eric's eye").

- 2026-12-02 **step 1: pity planner, Relaunch, microphone retries, menus, fewer Market trips** (offline; live check next):
  - **Pity planner**: the day planner's state now includes the loss streak k (0..3+); straight 31 / split use the measured win rate for k (eval/calibrate_bets.py -> `_pity` in knowledge/bet_calibration.json: 15 / 41 / 57 / 69 %); a new action "chip" = one chip on straight 31 (usually loses, so it builds the streak for a later All In); "skip" = one chip on Black. The agent tracks `loss_streak` (carries over days) and takes back old stakes before a one-chip spin. Simulator (300 runs, measured pity odds): fixed tactic 4.82 mean days / 74 % reach day 5+; current planner 6.13 / 86 %, 63 runs pay day 9; **pity planner 6.61 / 90 %, 82 runs pay day 9**. No run clears day 10 in the simulator (no Relaunch, offers or Mementos modelled).
  - **Relaunch** (`agent/tyg/perception/wheel.py`): in the wheel view the bar under Hits/Mult is red when the shown bet lost, green when it won; the Relaunch dome is red while a charge is left. After a lost real bet on a single spot the agent clicks the dome (free cursor) instead of PASS; never for one-chip spins. Thresholds from run 01 shots (tests).
  - **Microphone**: up to 3 tries a day on later room turns (was 1, lost 5 offers); no search on day 1.
  - **Menus**: pause menu -> RESUME; main menu -> NEW RUN and character select -> ROLL CAMERA, only at the start of a fresh run (otherwise Pause).
  - **Market trips**: only at day start, when no spins are left, or when the waiting cashback (10 % of paid per spin since the last collection) is >= 5 % of the money in play.
  - Tests 135 (+relaunch, chip, mic retry, menus, market skip, wheel reader).

- 2026-12-02 **step 1 live: runs 28-31** (game speed 3x):
  - Results: **run 28: 9 days** (paid 10M on day 9, lost day 10 = 75M), run 29: 0 (lost day 1), **run 30: 9, run 31: 9**. 3 of 4 runs reached day 10; mean 6.75 (runs 25-27: 9, 6, 7; runs 20-22: 7, 9, 2). No wrong clicks. The pause menu was resumed by the agent; offers 8-9 per run; 7-11 Market trips skipped per run.
  - Live fixes: (1) **paid never goes down**: run 28 read "2M" as 254 on day 9 and stalled with 9.19M against a real 8M (reads below the tracked paid are now rejected and logged). (2) **target panel scale**: the Market camera showed the panel ~3 % larger in run 29 (match 0.37 < 0.40, panel "not found", Health Insurance's +2 spins unseen): other scales are tried when the reference scale fails (LCD gate unchanged 174/271, 0 wrong; always picking the best scale cost 74 reads and gave 1 wrong). (3) a lost day with the game still waiting in the room for 3 turns -> assume an unseen spin and play it. (4) **wheel reader**: the wheel camera is not where it was in run 01 (~50 px), so the result bar and the Relaunch dome are found by colour and shape; at full resolution the bar's texture split it (no result from day 4 on), so frames are read at half resolution like the samples (41/45 snapshots readable).
  - Relaunch worked live on days 1-2 (dome found and clicked after a lost corner bet). From day 3 on the dome was mostly not seen: open whether the charge is gone (used, Showdown "Relaunch charge starts at 0") or not found; the next batch will tell, now that bars are read again.
  - Bottleneck unchanged: day 10 (75M = 50M base x1.5 Showdown) needs ~65M new money with a Bet Limit of 128-256K: only Late Game Player x8 or Mementos (step 2) get there.

- 2026-12-02 **step 2 (Mementos), first part** (offline; live check next):
  - **Item names from a closed list**: the Market item panel's title is matched against the known names (knowledge/items.json): same word lengths, same rarity (title colour), no confidently read letter that disagrees, clear winner (`agent/tyg/perception/item_panel.py`). The glyph library knew 16 letters; a match with >= 3 agreeing letters teaches the missing ones (self-labelling). Icon pictures stored under old misreads ("SILVEB SKULL BALL") are dropped. Tests: partial titles, a confident wrong letter, ambiguous and unknown titles.
  - **Memento model** (`agent/tyg/decision/mementos.py`): for the one spot the agent plays (its Highest Bet), owned Mementos give (add, factor) to the spot's multiplier, e.g. Mouse Trap +5, Matchbox +2 per empty slot, Red Peppers +18 and Oyster +10 on inside bets, Empty Frame x2 on outside bets, Sealed Contract = Black always hit with 3+ balls; one-off effects on purchase (Red Phone +1 Bet Limit level +1 slot, Double Watch +1 spin a day, Trash Can +2 slots...); a value table for buying (never: Mementos that break others or need pocket-choice screens). The planner uses the effective multipliers and the sure Black.
  - **Shopping**: once a day, after balls and Level Up, the agent reads the four Memento cages (by picture if seen before, else by hovering the item and matching its name) and buys the most valuable affordable ones (price from rarity: 2/3/5/7 tokens; a purchase counts only if the tokens dropped). Cage positions measured from a Market-view frame, not hover-swept yet.
  - Not yet: rack order (x after +), selling, rerolls, Market balls by value, charges/recharge, measuring how a Memento's bonus shows in the payout.
  - Tests 145.
- 2026-12-02 **live batch run32 (resumed) + run33** (game speed 3x):
  - run32: 7 days cleared, lost on day 8 (2M). Bet Limit only Lv 6 there (cap 8,000 vs 1.5M owed): tokens went to balls, Level Up and one Memento; offers on days 2/3/8 were all never-take cards.
  - run33: 9 days cleared (ties the best). Day 10 needed 65M with 14M in hand and cap 512K, so it was out of reach; the agent then stopped on an aiming failure (table camera far off its pose), which ended the batch before a third run.
  - **Relaunch now used**: 13 Relaunches on lost single-spot spins, days 1-8 (wheel bar + red dome found by shape).
  - **Mementos**: cages surveyed daily from day 3; MATCHBOX bought on day 6 (3 tokens). Its bonus shows on the wheel: straight 31 paid 43x (35 + 8 = 2 per empty slot x 4) and Black showed "Mult 13.0" on day 7. Most other cage items had no modelled value (Biker Helmet, Pencil Can, Ice Cube, Clone Disk...).
  - **Cage reads fail often**: 21 of 32 hovers saw no item panel (cages 1, 3 and 4 most), so the stored cage positions need a hover sweep.
  - Open: token budget (Level Up vs Memento vs ball); cage positions; aiming recovery when the table camera is far off.
- 2026-12-02 **cage positions fixed**: a hover sweep (`devtools/tyg_cages.py`, 20 px grid, no clicks) found cages 1-3 had been aimed 10-40 px off narrow items. New targets come from the points that read the item name (V77). `read_item` now probes 7 nearby points, checking one frame per point for an item panel before waiting for a stable title. Live check (`tyg_cages.py --check`): cages 1-3 read in 1.5 s each. Cage 4 held a Road Cone, which cannot be hovered (no panel at all); its target is still the frame-measured one.
- 2026-12-03 **token budget** (`sim/token_sim.py`, offline): whole-run simulator with the token economy (Level Up costs `level`, one a day; +1 token per spin; day reward 3 per unused spin, V79), phone offers drawn by the frequencies seen in runs 13-33 (109 screens; Investment 4 and Pile Up 3 of ~330 cards), rerolls, balls and Relaunch; betting by the agent's own pity planner. Assumed: each extra ball adds to straight 31's chance in proportion (pity measured mostly with 3 balls). Mementos not modelled.
  - 300 runs, same seeds: balls first + old offer values (current) 8.12 mean days, day 9 44 %, day 10 4.7 %; Level Up first 8.25; + offers ranked levels first 8.40 / 55 % / 7.3 %. Keeping a Level Up reserve (fewer balls) and rerolling weak offers were worse (7.6-7.9).
  - 900 runs, same seeds, pay the target as soon as it is covered: never 8.22 / day 10 9.4 %; days 1-3 8.36 / 13.9 % (day 9 68 %); **days 1-5 8.16 / 17.4 %**; days 1-7 16.0 %; every day 14.6 %; from day 6 on only 9.9 %. Early days matter: the reward buys levels while they cost 1-4 tokens.
  - Agent changed: Level Up before balls; offer values LATE GAME PLAYER 95, PILE UP 92, INVESTMENT 90, LONGER LIFE 86, QUICK TIP 70, COLLECTOR 60, SMALL COLLECTION 55, GOLDEN EGG 50; pay at once on days 1-5 (`Agent.secure_early_days`, event `secure_early`). Price: more runs end before day 7 (84 % reach it vs 95 % in the simulator). Not live-tested yet.
- 2026-12-03 **batch run34-36 with the token rules — CAMPAIGN WON (run 36)**:
  - run34 (resumed day 4): reached day 10, lost it (8.9M of 75M). Bet Limit Lv.8 on day 7.
  - run35: reached day 10, lost it (17.7M of 75M). Lv.9 on day 7, 25 tokens on day 6; bought Calculator, Empty Frame, Red Phone, Toy Gramophone.
  - **run36: cleared day 10.** Panel "10M / 50M"; with 73.8M after a 1,024,000 win on straight 31 on the last spin, PAY took 40M and the elevator opened. Lv.9 on day 7; offers Small Collection, Late Game Player, Golden Egg, Salesman, Pile Up; Mementos Red Phone, Fuzzy Dice.
  - Paying early, days 1-5: +3 to +9 tokens a day in all three runs. Days 1-9 never failed in this batch.
  - The stop: the panel reader only accepted totals seen before, so "50M" was rejected and the agent kept 75M; after the win the HUD stayed up, PAY vanished, and the agent paused "held PAY but cash did not drop". Fixed: 50M is a known total; PAY vanishing after a payment counts as the game taking the camera; clearing day 10 stops the agent (`campaign_won`, it does not touch the elevator/stairs). 156 tests pass.
  - Consumables (V82-V84): the dark Endless room showed no hovers (likely a game bug), so run 36 was ended (NEW RUN, user's OK). In run37 day 1 the vent under the bet chart opened with one F-kick and held a Saw (LMB use = +2 spins today, RMB discard); it is used in place, not picked up, and it was still there on day 2. The agent played day 1 after I walked the character back to the table spot. Next: a vent routine in the agent (walk, kick, read the tool, walk back with visual correction) and rules for when to use each tool.
  - **Vent routine built** (2026-12-03):
    - `tyg/nav/walk.py`: position on the table spot from parallax in the table view (machine near, TV unit far; machine scale = distance), key-hold model fitted to calibration (V85). `LiveWorld.return_to_spot` converges in 2-4 corrections from a vent trip.
    - `LiveWorld.vent_visit`: counted route to the vent (knowledge/vents.json), ORB match on a vent keyframe, dense hover probe with a narrow-tooltip reader (`small_tooltip_present`, `TooltipReader(box_width=90)`), kick only when told (once per run), LMB use, walk back. Live: read "SAW" first try, back on the spot in 3 steps.
    - Agent rules: day 1 first room turn = kick + look; SAW on the day's last spin when the target is not covered and Health Insurance is gone (or day >= 8); SCISSORS and PLIERS at the start of day 10; SCALPEL and SYRINGE left. Health Insurance use is now tracked from the panel.
    - Live (runs 37-39): run37 used the Saw on day 3 (the "SACRIFICE A HAND?" confirmation was added after it blocked hovers, V86) and cleared day 3; run38 kicked the vent and found Scissors (misread as EMPTY before the second-trip fix); run39 kicked, found a Saw, used it on day 10 end to end, reached day 10 and lost it.
    - Fixes from those runs: a fresh trip after the kick; covered bet spots are skipped for the day; PAY by single clicks (holding overpaid, V87) with a check that the day really ended; the walk back aims at the untouched day-1 spot reading (`spot_ref`), after the user saw the character stand too far from the Market (cage 4 hovers failed).
    - **run41 won the campaign** (day 10 cleared; vent empty that run); run40 reached day 10 and lost. Position after the daily check / walk backs: lateral <= 9 px, scale 0.98-1.02 every time (run40's first half sat at 1.10-1.12, V88). Market cage 4 read 4/9 in run41 (0-3 per run before); cage 2 2/9: item-dependent aim, not position.
    - Last fixes: the day never goes backwards on a panel read; with the tracked target met but the day still on, the panel decides (later day = ended; same day with paid < total = the panel's total is the real target; unread = PAY check). run41 day 4 had ended unnoticed and the agent paid day 5's target ahead, 4 "target raised" in a row. 173 tests pass.
    - **Endless**: the user found the entry (elevator, then click the chain on the dark floor, V89). run41 cleared day 11 (450M) and died on day 12 with 679M: the Bet Limit (2-4M a spin) cannot follow targets growing ~6x a day; only Memento/ball multipliers can (V90). Endless needs a multiplier build, the next strategy project.
    - Not handled: the second vent (corner), recovering when lost far from the table (the parallax estimator needs the table roughly in front), Scalpel's eye ball.
- 2026-12-03 **Endless build work** (docs/ENDLESS_PLAN.md):
  - Perception: the panel reads "B"/"T" totals (day 12 was 450M / 10.8B); the run summary "THAT'S A WRAP!" counts as run end; every spin logs its payout multiplier with the items owned (the settlement TV is too animated to read).
  - Payout model fitted (V91, `eval/payout.py`): 319/404 logged wins explained.
  - Simulator (`sim/endless_sim.py`): only a Death Pocket build (Raven Skull above all) follows the Endless targets.
  - Raven Skull confirmed live (V92). The agent buys Raven Skull / Venom Drink (Venom's pocket choice answered with a green pocket) and plans with the measured cap per day.
  - **run47 won the campaign** (third win) and entered Endless through the automated-in-code entry (elevator + COLLAR, V93; the walk was measured by hand this time). It died on day 11: its Mementos had **broken** on day 10 (V94), so Raven Skull's levels were gone.
  - Open: reading the "Mementos N/5" counter to notice breaks; protecting key Mementos (rack order: the rightmost breaks); a measured route from the collar back to the table spot (the localizer cannot lock on from there; the user placed the character); Venom Drink's screen not yet seen live; the corner vent.
  - Elevator explored by hand (W to walk, mouse to turn, V81): it leads to **Endless day 11** in the same, now dark room (target 50M / 300M, cash and tokens kept). Run 36 is waiting there next to the table. The agent cannot play Endless yet: it stops after day 10, knows no targets past 10, and the dark room is untested for its readers.

- Not handled yet: Chili Peppers' heat CONVERT screen, exact chip amounts (only All In and one chip), relaunch decisions, buying Market items other than balls, days after 10.

## Deviations from PLAN.md
- Python 3.13 used for both venvs (PLAN said 3.12); all wheels available, so no extra install.
- `opencv-python` instead of `-headless` (dependency of `windows-capture`).
- pynput's `GlobalHotKeys` ignores injected keys, so the kill switch uses its own listener: physical keys only in production, injected keys accepted only in tests.

## Incidents
- 2026-11-26: Ctrl+Alt+F12 was injected system-wide **three times** (live kill-switch test ×2, a production-mode check ×1) while the user was in Palworld. Fix: live tests are now skipped unless `TYG_LIVE=1` is set, and they run only during agreed bot windows.

## Next steps
1. ✅ 2026-11-27: PLAN.md revised to **v4** for the first-person room: navigation layer (exact camera model, re-localization, StationMap, hover-verify before every click), text-first perception (tooltips, HUD, LCDs), Navigation Benchmark Suite (NBS), day-target DP with pay timing, timeline shifted ~3 days (M3 ≈ day 8).
2. Continue run 01 from **day 8** (target 500K/2M paid so far, cash 293,111, tokens 4, Bet Limit Lv.6 = 8,000; an 8,000 stake already sits on 31). Bold play on 31 needs about one hit per day; raise Bet Limit to Lv.7 (6 tokens) when possible. Play to the run's end for A14.
3. Record station keyframes (table pose at day start, Market, target panel, lever, board).
4. Phase 2: CameraModel ✅, HUD reader ✅, tooltip reader ✅, Localizer ✅, Aimer ✅, phase detector ✅. Next game session: 500-aim NBS gate; hover sweeps + keyframes for lever, chips, PAY, cashback, Level Up, mic, Market, target panel; data for the LCD panel readers.
5. Re-run S0 when the PC is genuinely idle (optional).
6. Phase 4: first live test of the play agent (`devtools/tyg_play.py`), then handlers for each screen it pauses on, then full runs (G4: 10 runs, <= 1 intervention, 0 wrong clicks).

## Open questions for you
- Standing OK for local git commits at phase gates?
- May the bot change Game Speed (currently 1.0) to the maximum? It is your profile setting.
- Bot windows after this one: when may the bot use the mouse/keyboard and launch the game?
- May the bot open COLLECTION (clears its NEW badge)? It is a clean source of item descriptions.
- Developer authorization text for `docs/AUTHORIZATION.md`.
