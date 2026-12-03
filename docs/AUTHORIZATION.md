# Developer authorization and testing scope

## Developer's authorization text
_Not provided yet._ Paste the developer's wording here, with the date and the channel it came from (e.g. Discord DM, email).

## Active scope (conservative defaults; apply until the text above exists and says otherwise)
| Area | Rule |
|---|---|
| Game modes | Single-player only (Campaign, Endless) |
| Leaderboards | The bot never opens LEADERBOARD or accepts a score-submission prompt. Steam online is allowed for supervised play **and unattended batches** (user decisions 2026-11-27); finished runs may post scores automatically. Switch to offline if the developer's authorization doesn't cover leaderboard entries. |
| Telemetry | In-game telemetry consent **off** during bot sessions |
| Game files / memory / saves | Never read, modified or injected (PLAN.md §1.4) |
| Game art | Cropped icons/anchors/glyphs stay local (git-ignored), never published |
| Results | Not shared publicly |
| Account / Steam settings | Changed only by the user, or by Claude with explicit per-change approval |

## User decisions (from chat)
| Date | Decision |
|---|---|
| 2026-11-27 | Start a new run instead of continuing the existing save (may overwrite it) |
| 2026-11-27 | Bet while Steam is online |
| 2026-11-27 | Unattended batch runs also stay online (finished runs may post to the public leaderboard) |

## Scope check (run at every phase gate)
- [ ] No component reads or writes the game folder or `%USERPROFILE%\AppData\LocalLow\Mishleto\`
- [ ] Runtime agent only connects to localhost (network guard test passes)
- [ ] Input is confined to the game window (confinement test passes)
- [ ] Bot never opened LEADERBOARD or accepted a submission prompt; batch report lists the number of finished runs
- [ ] No game art in git
