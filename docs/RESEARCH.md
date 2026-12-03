# Public-source research (2026-12-02)

Clean-room rule: public pages and in-game measurement only. Everything here is **ASSUMED** until measured in our
own runs; measured items move to FACTS.md. Sources: fan wikis (not official) and one Steam guide (best source).

## Sources
- trustyourgut.wiki: Hidden Systems (https://trustyourgut.wiki/guides/systems-secrets/, says "community-verified
  against v1.05"), Getting Started, How to Play, Campaign Walkthrough, Endless Mode, Bet Limit Guide, tier lists.
- GameBrief beginner guide (https://www.gamebrief.net/blog/trust-your-gut-beginner-guide-achievements, v1.04).
- Steam guide "What the game doesn't tell you (v1.05)" by Defender833
  (https://steamcommunity.com/sharedfiles/filedetails/?id=3845660218), read 2026-12-02 in the browser. The author
  marks each point [Played] (seen in his run) or [Files] (from v1.05 game data, not tested). The wiki's Hidden
  Systems page copies it. Best single source.
- www.trust-your-gut.wiki: no item names at all (generic, apparently generated text). No public site lists the full
  104 Mementos / 49 Balls; the in-game COLLECTION screen is the complete source (needs the user's OK to open).

## Claims and our status
| Claim (source) | Status |
|---|---|
| Campaign = 10 days, then Elevator (Endless, day 11+) or Stairs (exit) (Steam page, wiki, GameBrief) | ASSUMED; we reached day 10 once (run 25) |
| Day 10 total 50,000,000 (wiki) | Base 50M; our panel's 75M = the day-10 Showdown rule Target +50 % (see the Steam guide section) |
| Pity: when the Highest Bet loses, its pockets get +15 pp per consecutive loss next spin, max 99 % (wiki "code-based, verify") | **CONFIRMED by our logs** (FACTS V72) |
| Ties for the highest stake = no Highest Bet, no pity (wiki) | ASSUMED |
| Ball factor: each extra ball on the same bet +50 % (x1, 1.5, 2, 2.5, 3) (wiki) | Differs from our measurement (x1.25 for 2 hits, x1.5 for 3; FACTS V61) |
| Unused spins when finishing a day early: +3 tokens each (wiki, two pages) | ASSUMED (check token count after an early secure) |
| Mementos resolve left to right, bottom row then top; put + before x (wiki, with worked example) | ASSUMED |
| Rightmost Memento is the one Borrowed Time / Collector / Jawbreaker / some Showdowns break (wiki) | ASSUMED |
| Shop prices (tokens) Memento 2/3/5/7, Ball 2/3/4/5 by rarity; reroll = 3.5 % of the day's target x1.4 per reroll (wiki) | ASSUMED |
| Showdowns on days 4, 7, 10 (wiki) | Days 4, 7 CONFIRMED (V49); day 10 Showdown seen in run 25 (V69) |
| Max Game Speed 3x since v1.04 (GameBrief) | CONFIRMED: the user set 3x on 2026-12-02 (FACTS A12) |
| Score cap ~1.8e308; Endless leaderboards reset in v1.05 (GameBrief, wiki) | ASSUMED |
| Achievements: "We Need a Bigger Wheel" (10+ balls) 39 %, "I Live Here Now" (day 20) 4.8 %, "No Second Chance" (win without Relaunch) 4.5 % (GameBrief) | ASSUMED |
| Relaunch: what it re-rolls, and whether it counts for pity | NOT covered by any source; measure |
| Microphone "I'll Answer Later": can the offer be answered later the same day | NOT covered; measure |
| Endless target growth after day 10; builds that reach 1e20-1e50 | NOT covered (only vague build names: paint majority, Pufferfish/black cashback, band luck, slot storm) |

## Steam guide (Defender833, v1.05): what it adds
| Claim | Mark | Our status |
|---|---|---|
| Day targets 200 ... 2M, 10M, **50M** on day 10 | Played | Day 10 75M on our panel = 50M x1.5 from the day-10 Showdown rule "Target +50 %"; day 4 10K = 8K x1.25 from "Target +25 %" (explains V60's two day-4 totals) |
| A filled target turns every remaining spin into 3 tokens (at least 1) | Files | ASSUMED |
| Pity counter is shared by the whole table, not tied to one spot; it boosts the current Highest Bet's pockets (Red 47, 62, 77, 92 %) | Files | Consistent with V72 |
| Ball factor x1, 1.5, 2, 2.5, 3 for 1-5 balls on the same bet; ball bonuses x factor, Memento bonuses after | Played | We measured x1.25 for 2 hits on straights (V61); check the payout breakdown |
| Showdown pool day 4: Relaunch charge starts at 0; Market +1 token; Target +25 %; lose 2 tokens after payout; placed bets can't be removed; bet limit machine +2 tokens; after the first payout landed pockets become blank | Files | 3 of these seen (V49, V57-V59 era) |
| Day 7: 2 random Death Pockets; -1 spin; rightmost Memento disabled; no buying/selling; 7 black blank; 7 red blank; Mementos can't recharge; only 1 bet spot | Files | 3 seen |
| Day 10: spots played on the previous spin are locked; **most played spot (whole run) pays half**; Target +50 %; rightmost Memento breaks after payout; -2 bet limit levels until you sell 2 Mementos | Files | "locked" seen (V69); "Target +50 %" fits our 75M |
| Consumables (after the first lost run): Pincers (a finger) = cashback now; Saw (hand) = +2 spins today; Scalpel (eye) = a new ball; Scissors (tongue) = cancel the Showdown; Syringe = restore everything. A random tool behind a vent (hold F to kick) | Files/Played | ASSUMED |
| Named black build: Sealed Contract (3+ balls launched: the first lands on Black), Lizard Eye Ball (lands on the colour of the first ball; not in slot 1), Blackberry Ball (+1 mult to Black each time it lands there, permanent), Lightbulb Ball (+5 to outside bets covering its pocket), Empty Frame (x2 outside bets if no inside bets; place last) | Played | ASSUMED |
| Mouse Trap +5 (example); luck: +0.04 weight per point; Sleeping Ball really x1.25; Top Line pays 6 | Files | ASSUMED |

## User notes (2026-12-03): surgical consumables
Given by the user in chat (source not named). Everything here is ASSUMED until seen in our runs.
| Claim | Our status |
|---|---|
| Two air vents to the right of the roulette table; walk there and hold F (kick) to charge a kick and break them open; random chance of a hidden consumable (achievement "Air Supply") | ASSUMED; to measure |
| Losing a run early, without restarting by hand, gives a handout with Pliers | ASSUMED |
| Using 3 consumables (across runs) unlocks the Surgical Tray Memento (spawns a random consumable when it breaks) | ASSUMED |
| Pliers: remove a finger = cashback at once; the finger can be placed on the table like a chip | ASSUMED |
| Scissors: remove the tongue = disable the current Showdown rule; the tongue is a chip | ASSUMED |
| Saw: remove a hand = +2 spins for the current round (Thomas: the hand placed on a number makes the first ball land there) | ASSUMED |
| Scalpel: remove an eye = a character-specific legendary ball (or a 100-credit chip). Eric: copies the effect of the ball to its left; Mara: 1 landed ball per 3 tokens owned; Thomas: +1 recharge on Green; Vincent: Highest Bet +20 % when it lands on the Highest Bet | ASSUMED (the agent plays Eric) |
| Syringe: restores all removed body parts | ASSUMED |
| Not stated: how a consumable is picked up, where it is kept, and how it is used (key, click, screen) | Measured (V83): it is not picked up; hover it in the vent, LMB = use, RMB = discard. Kick vent and Saw text CONFIRMED |
