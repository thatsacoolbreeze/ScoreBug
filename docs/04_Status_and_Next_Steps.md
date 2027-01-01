# ScoreBug: status and next steps

*Updated 31 December 2026.*

## Where things stand

- **Version 2.2.0** adds replay mode, World Juniors scorers, faster updates for your own teams, a setup file and a demo video. Jake approved its scope on 29 December 2026 and said of that evening's games, "it seemed to work nicely".
- Jake published [release 2.2.0](https://github.com/thatsacoolbreeze/ScoreBug/releases/tag/v2.2.0) on 29 December 2026. Its setup file is the one that was built and tested (SHA-256 `57bb0c96…dcbe46`).
- The documents and drawings are at revision D. Jake approved it on 30 December 2026. Older revisions are in `Deliverables\_superseded_…`.
- All 420 tests pass. They run on the PC only; GitHub Actions is off (D-021).
- The horn setting and the power play mark were removed after release 2.2.0, on Jake's go-ahead (D-032, D-033). They come out of the setup file at the next release.
- An independent review of version 2.0.0 found 19 faults, all dealt with. See `05_Independent_Review_2026-12-23.md`. What was added later has tests but no second review.

## Checked live on 29 December 2026

The copy Jake was using was compared with other sources every 30 seconds, by reading its saved scores.

| What | Result |
|---|---|
| NHL, 10 games, against NHL.com | 2,516 of 2,543 checks matched. The other 27 were goals just reported; each agreed again at the next check |
| College football, against NCAA data | Every difference cleared. ScoreBug usually had the score first |
| NBA, 3 finals, and NFL, 9 of 10 finals, against CBS | All matched. One NFL final could not be checked |
| World Juniors: Canada 7-1 Norway, USA 2-1 Finland, Czechia 4-1 Switzerland | Scores match news reports, and so do all eight scorers of Canada's game |
| World Juniors updates | About every 75 s for Canada's game, then 40 s from the second period |
| Scoring animation, Nashville at Tampa Bay (run hidden) | All 8 goals played with the right team, 6 to 35 s after the flash, with scorer and assists. The shootout goal was left out, as intended |
| Close-game and overtime alerts, same game | Both fired once |
| Jake's copy, 3:15 to 10:15 PM | No errors or warnings, about 81 MB of memory |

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

- Pinned games and four score bugs over a whole evening.

## To do next

Nothing is open. The next release takes the horn setting and the power play mark out of the setup file.

## Ideas, not started

| Idea | Why | Size |
|---|---|---|
| International events from ESPN: Olympic hockey, World Cup of Hockey, World Baseball Classic, FIBA, soccer | ESPN has these feeds, but none is in season for hockey. Soccer needs its own clock. | Small for each |
| More leagues (WNBA, MLS, CFL) | One entry each, plus soccer's clock | Small |

## Not tested

150% to 200% scaling on real screens, a restart of Explorer (tested only with a stand-in), removing a monitor, full-screen apps, and the setup file on another PC.
