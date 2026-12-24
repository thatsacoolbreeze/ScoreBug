# ScoreBug: status and next steps

*Updated 24 December 2026.*

## Where things stand

- **Version 2.1.0 is on `main`** and running on Jake's PC. Jake tried version 2 on 23 December 2026, liked the look, watched it during live games and approved the merge. Version 1 is in `legacy\`.
- The documents and drawings are at revision C, with nine drawings. It has new colours only, and Jake approved it on 24 December 2026. Older revisions are in `Deliverables\_superseded_2026-12-23\` (A) and `_superseded_2026-12-24\` (B).
- All 396 tests pass. They run on the PC only; GitHub Actions is off (D-021).
- ScoreBug is silent (D-022).
- An independent review of version 2.0.0 found 19 faults, all dealt with. See `05_Independent_Review_2026-12-23.md`. What was added later has tests but no second review.

## Checked live on 23 December 2026

| What | Result |
|---|---|
| NBA, Detroit at Atlanta, 7 minutes | 13 of 13 updates matched ESPN; the slowest came 15 s after it |
| College football, UTSA at Air Force, 4 minutes | Score, clock, down, ball, possession and timeouts matched ESPN. About a minute behind the broadcast, which Jake accepts |
| Score flash on the bar and the score bug | Jake saw it |
| Time for ESPN to say who scored | 0, 6, 17, 17 and 22 s over five college football scores |
| Four score bugs | Fit a 1920 px screen edge to edge and moved together |
| Two of Jake's screens, 100% and 125% scaling | Moving screens, top and bottom, hide, quit and a forced close all worked |
| Processor use, page mode, live games | 0.5% of one core over 90 s |
| World Juniors source | The key works. No game was listed yet |

## Not yet seen live

- The full-screen scoring animation set off by a real score.
- Close-game alerts, pinned games and followed games in a real game.
- Any NHL or World Juniors game. ESPN's power-play field is a guess until then.

## To do next, in order

1. **25 December:** check that API-Sports lists the first World Juniors games. The free plan answers for yesterday, today and tomorrow only.
2. **26 December:** watch the first live World Juniors and NHL games: clock, power play, score alerts and the animation. Look at the `timer` values in the log.
3. Fix what those find, with a test for each fault.
4. At the next revision of the case study, drop its last next step: Jake confirmed the project code SB on 24 December 2026 (D-010).

## Ideas, not started

| Idea | Why | Size |
|---|---|---|
| Start with Windows | One less thing to do | Small |
| One installer file, with no Python needed | Easier to share | Medium |
| International events from ESPN: Olympic hockey, World Cup of Hockey, World Baseball Classic, FIBA, soccer | ESPN has these feeds, but none is in season for hockey. Soccer needs its own clock. | Small for each |
| More leagues (WNBA, MLS, CFL) | One entry each, plus soccer's clock | Small |

## Not tested

150% to 200% scaling on real screens, a restart of Explorer (tested only with a stand-in), removing a monitor, sleep and resume, and full-screen apps.
