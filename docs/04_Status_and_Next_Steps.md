# ScoreBug: status and next steps

*Updated 23 December 2026.*

## Where things stand

- Version 2.0.0 is on `main`. Jake saw it running, liked the look and approved the merge on 23 December 2026. Version 1 is in `legacy\`.
- Checked with live ESPN data on 23 December 2026, when no game was in progress.
- Maximized windows now stop at the bar, and the right-click menu can move it to any screen (decisions D-011 and D-012). Jake approved the merge into `main` on 23 December 2026. Checked on two of Jake's screens, at 100% and 125% scaling: moving screens, top and bottom, hide, quit and a forced close.
- Close-game alerts, pinned games, following one game and opening the score bug at the start are built on the branch `claude/focus-games`, not merged. They are tested with made-up games only.
- World Juniors scores from API-Sports are built on the branch `claude/world-juniors`, which includes `claude/focus-games`. The key works, and the free plan answers for yesterday, today and tomorrow only. No World Juniors game has been seen in it yet: check the listing on 25 December and the first live game on 26 December, including the `timer` values written to the log.
- The My teams card, the scoring animation with a horn, and players and scorers in the drawer are built on the branch `claude/my-teams`, which includes the two branches above. Checked with ESPN's real answers, including a live college football game. The animation has not yet been set off by a real score, and the horn has not been listened to.
- An independent review found 19 faults. See `05_Independent_Review_2026-12-23.md`.

## To do next, in order

1. **During a real live game:** the NHL is off until Saturday 26 December, so start with college football and the NBA on 23 December, then hockey on the 26th. Check the clock, power play, down and distance, and score alerts against the broadcast. These have only been tested with made-up data, and ESPN's power-play field is a guess.
2. Fix what that check finds, with a test for each fault.
3. Confirm the project code SB (decision D-010).
4. Issue the documents and drawings again with the live results. They still say Jake has not tried version 2, and their approval is pending. They also need the reserved strip, the Screen menu and the new test count.

## Ideas, not started

| Idea | Why | Size |
|---|---|---|
| Start with Windows | One less thing to do | Small |
| One installer file, with no Python needed | Easier to share | Medium |
| International events from ESPN: Olympic hockey, World Cup of Hockey, World Baseball Classic, FIBA, soccer | ESPN has these feeds, but none is in season for hockey. Soccer needs its own clock. | Small for each |
| More leagues (WNBA, MLS, CFL) | One entry each, plus soccer's clock | Small |

## Not tested

150% to 200% scaling on real screens, a restart of Explorer (tested only with a stand-in), removing a monitor, sleep and resume, and full-screen apps.
