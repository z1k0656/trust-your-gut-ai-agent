# Endless build plan (2026-12-03)

Status: PLAN. Facts are marked with their FACTS ids; everything else is a hypothesis to measure.

## 1. The problem in numbers

- Endless targets grow far faster than the campaign: day 10 50M -> day 11 300M (450M with a +50 % Showdown) -> **day 12 10.8B** (panel "450M / 10.8B", run41 crops; x24 in one day). Two data points; the table below used x6 and is optimistic. The panel reader now reads "B" (4.1).
- The stake can grow at most **x2 a day**: Bet Limit = 250 x 2^(level-1), one Level Up a day, costing `level` tokens (V32, V46). At level 14-15 that is 14-15 tokens a day, more than the agent earns. Offers and Mementos add a few levels (Red Phone +1, Canned Fish +2, Double Ice Cream +3 decaying, Fast Forward +1/day).
- So **the multiplier on a winning spin must grow ~x3 a day**, every day. run41 day 12 (V90): 4M stakes, Black paid ~20x (Mouse Trap + Empty Frame), 679M after five wins in a row against a ~2.7B target.

| day | target (x6/day, base) | max stake (+1 level/day) | multiplier needed per win (4 spins, ~50 % hits) |
|---|---|---|---|
| 11 | 300M-450M | 2M | ~110 |
| 12 | ~2.7B | 4M | ~340 |
| 13 | ~16B | 8M | ~1,000 |
| 14 | ~100B | 16M | ~3,000 |
| 15 | ~600B | 32M | ~9,000 |

## 2. What can grow that fast (knowledge/items.json, 83 Mementos, 39 balls)

| kind | examples | growth | role |
|---|---|---|---|
| fixed x | Road Cone x3 (-3 levels), Empty Frame x2 outside, Toy Rocket x2 last spin, Three Slices of Pizza, Lucky Kiss Ball x2 | once | buys a few days |
| decaying x | Candle x3 -0.4/spin, Double Ice Cream | falls | campaign only |
| linear + / x | Blackberry Ball +1 Black per landing, Boxing Gloves, Target Dummy, Fireworks x0.2/win, Silent Mask x0.5/day, Fire Extinguisher, Jack-o'-Lantern | ~+k per day | falls behind in days |
| **ball count** | **Odd Ball** (gains a copy of itself when it lands on Odd), **Slingshot** (also launches Reserve balls), Yin Yang / Mushroom / Barcode / Double Yolk / Bomb copies, Bitten / Heavy / Billiard / Evil Eye / Poison (count as more balls), Wire Ball (+1 all bets per landing on the Highest Bet, stacks) | **compounding** if the copies are kept | the only engine on the list |
| doublers | Eye Bell (ball effects x2), Fluffy Handcuffs (other Memento x2 with exactly 2) | x2 on an engine | amplifiers |
| ball slots | Jar of Marbles +5 (decays), Ball Collection +2, Gumball +1, Egg Carton +1/day | linear | room for the engine |

Payout per spot grows with the balls that land on it (ball factor, V61 / guide: x1, 1.5, 2, 2.5, 3 for 1-5 balls). A ball count that grows ~x1.5 a spin (Odd Ball: P(odd) = 18/38) is x3-5 a day over 3-4 spins: on its own about the ~x3 needed. Combined with Wire Ball (+1 per ball on the Highest Bet) or Eye Bell, it could outgrow the targets. **All of this is ASSUMED**: whether copies are kept, where they go (slots, Reserve), and whether Reserve balls are launched without Slingshot.

## 3. Unknowns to measure first (cheap, from normal play)

1. **Payout formula and Memento order**: the TV shows "Bet x Multiplier = payout" per spot after each spin (`data/explore/e41_00.png`: 2.05M x 40.0 = 81.9M). Reading it every spin, with the owned items logged, gives the real formula (+ before x, left-to-right order: RESEARCH, assumed).
2. **Big numbers**: the panel shows "450M / ...B": the LCD reader knows K and M only (run41 day 12 panel unread). The HUD showed 873,502,084; what it shows from 1e9-1e12 on (commas, "B", e-notation; the leaderboard uses e-notation) is unknown.
3. **Endless target growth**: day 12, 13... totals (needs 2).
4. **Odd Ball and copies**: do copies stay after the spin, go to slots or the Reserve, and does the Reserve launch without Slingshot?
5. **The rack**: can Memento order be changed (drag in the room? a screen?), and how selling works (sell price shows on Golden Piggy Bank).
6. **Market in Endless**: rarities, prices, reroll cost (guide: 3.5 % of the day's target x1.4 per reroll; in Endless that is millions).

## 4. Steps

### 4.1 Perception for Endless (needed whatever the build)
- LCD panel: learn "B" (and later units) from crops; accept Endless totals (done for day 11+).
- HUD: collect cash crops above 1e9 and extend the reader (abbreviations / e-notation) before they appear.
- **TV multiplier reader**: Bet / Multiplier / payout per spin into the events log.
- Item state: owned balls (slot count, Reserve), rack order, "current +N" values from tooltips.

### 4.2 Payout model
- Fit the formula from the TV readings (per item: additive or multiplicative, order) and check it against `tyg.decision.mementos.bet_bonus` (today a hand-written subset).

### 4.3 Build simulator (offline, like sim/token_sim.py)
- Whole run, days 1-20: Market stock by rarity, prices, tokens, Level Ups, offers, the payout model, and the item effects for the engine candidates.
- Compare builds by days survived and by the campaign risk (the build must start during days 1-10 without losing the campaign).
- Candidates: (A) ball storm: Odd Ball + Slingshot + slots + Wire Ball / Eye Bell; (B) Black stack: Blackberry + Sealed Contract + Lizard Eye + Mushroom + Empty Frame (linear; likely a campaign build); (C) multiplier product: Road Cone x Empty Frame x Silent Mask x Fluffy Handcuffs (static); (D) mixes.

### 4.4 Agent: build-aware buying
- Value items by the chosen build's synergy, not one by one (today: `mementos.VALUE` + `worth`).
- Buy balls and slots for the engine; reroll the Market when the engine piece is missing (cost vs value); sell what the build does not need; take offers that add slots, levels or spins.
- Order the rack if the game allows it (+ before x).
- Keep the campaign policy until the engine is complete (day ~5-7), then switch.

### 4.5 Live trials
- 3-5 runs with the build, measuring growth per Endless day against the table in section 1. Adjust.

## 4.1 progress (2026-12-03)
- Panel: "B"/"T" units parsed; 11 Endless crops labelled (`eval/pbs/lcd_labels.csv`), library rebuilt: run41's Endless crops read 4/11 exactly ("450M / 10.8B"), the rest rejected, none wrong. One good read a day sets the target.
- TV: at CONFIRM the TV is unreadable (lost spins show only the landed pockets; wins are covered by flying chips; ball-effect pages; the crosshair tooltip overlaps; 24 crops, run44-46). `record_tv` now saves it at the SKIP prompt instead, as optional evidence.
- **Payout data without the TV**: every `spin_result` now logs `mult` = payout / stake, with the owned Mementos, balls, offers and level. The history already gives ~380 winning spins (scratchpad analysis): straight 31 base 35 (n=124), Corner 8, Black 1, max 105 on 31 (3 balls); Mouse Trap on Black 7.5 = (1+5) x 1.25 for 2 balls; Mouse Trap + Empty Frame 18 = (1+5) x 2 x 1.5: additions before multipliers, ball factor last. Enough to start 4.2.
- HUD above 1e9: unreadable frames are already kept (`data/perception_failures/hud_*`); nothing to train on yet.

## 4.2 progress (2026-12-03)
- `tyg/decision/payout.py` + `eval/payout.py`: the formula in FACTS V91 explains 319/404 logged wins (79 %; no-Memento wins 83 %). Open: Matchbox and Empty Frame (6/16 each), Black's Blackberry total, old runs without ball names. The agent's planner still uses `mementos.bet_bonus` (all bonuses before the ball factor, no ball items); switching it to this model belongs to 4.3/4.4.
- New runs log the ball names bought (`buy` events, `state.ball_names`, every `spin_result`), so later fits need no guessing.

## 4.3 results (2026-12-03): `sim/endless_sim.py`, 1000 runs a build (`data/sim_endless_1000.txt`)
Start of day 11 with the build complete, level 14, 4 spins, cash 1.5x the day-11 target; targets 300M, 10.8B, then
x36 a day (+50 % on Showdown days); stakes spread over the day's spins (last spin all in).

| build | clears 12 | 13 | 15+ |
|---|---|---|---|
| current (Mouse Trap, Empty Frame, 31) / Black stack / Wire + Eye Bell / Odd Ball storm / Road Cone x product | 0 % | 0 % | 0 % |
| **death_engine_max**: Raven Skull, Suspicious Mushrooms, Biker Helmet, Mouse Trap, 3 Poison Balls; 10 Death Pockets at day 11, +3 a day (Venom Drink) | **97 %** | **87 %** | **80 %** |
| death_engine: 6 Death Pockets, +2 a day | 88 % | 73 % | 58 % |
| death_engine_slow: 3, +1 a day | 58 % | 3 % | 0 % |
| death_no_helmet (death_engine without Biker Helmet) | 62 % | 28 % | 10 % |

At x12 or x6 a day the ranking is the same (no non-Death-Pocket build clears day 12 even at x6).

Why: the stake cap only doubles once a day (Level Up), and ball/Memento multipliers reach ~15-60 while day 12 needs
~660 per spin. **Raven Skull** ("+1 Bet Limit level for each Death Pocket on the roulette") doubles the cap per Death
Pocket, **Venom Drink** makes chosen pockets Death Pockets (+5 tokens, no slot), **Suspicious Mushrooms** doubles all
spots per ball landing in a Death Pocket (for the day), **Poison Ball** counts +1 landed ball per Death Pocket, and
**Biker Helmet** keeps an inside bet in the played dozen alive (31 + a 3rd Dozen chip). Without the helmet, Death
Pocket landings wipe the bets (V48).

Sensitivity (1000 runs, x36): the item texts (knowledge/items.json, read from the in-game COLLECTION) settle what each
item says; the one wording question is Suspicious Mushrooms' "x2 ... per landed ball (current x1.0)": doubling, or
+2 to the factor per landing like other "(current x1.0)" items (Fireworks, Silent Mask). With the linear reading
(`--mushrooms linear`) death_engine_max still clears day 12 in 96 % and reaches 15+ in 74 %. **Raven Skull is the
critical piece**: without it 58 % clear day 12 and 0 % day 13; without Poison Balls 66 % still reach 15+.

Everything this rests on is ASSUMED from the item texts and must be measured before building the agent around it:
1. Raven Skull: +1 level per Death Pocket, live (Bet Limit display), and whether Venom Drink's pockets count.
2. Venom Drink: how often the Market offers it (2-3 a day is optimistic), the pocket-choice screen, stacking.
3. Biker Helmet: which bet is the "Highest Played Dozen" and whether 31 + a dozen chip qualifies.
4. Suspicious Mushrooms: x2 per landing, all spots, reset each day.
5. Poison Ball: the count rule on a straight.
6. The campaign: collecting these (Raven Skull C, Suspicious Mushrooms C, Biker Helmet C, Venom Drink R, Poison Ball
   E) by day 10 without losing the campaign; Death Pockets also make campaign spins riskier.

## 5. First step proposed
4.1 + the TV reader: they are needed for every build, they make every later run measure the payout formula and the Endless targets for free, and they are small. Then the Odd Ball measurements (3.4) in a run where the Market offers it.
