# ScoreBug: status and next steps

*Updated 23 December 2026.*

## Where things stand

- Version 2.0.0 is built on branch `claude/scorebug-2`. `main` still holds version 1.
- Checked with live ESPN data on 23 December 2026, when no game was in progress.
- An independent review found 19 faults. See `05_Independent_Review_2026-12-23.md`.

## To do next, in order

1. **Jake:** try it with `ScoreBug.cmd`, and with `ScoreBug.cmd --demo` for live states.
2. **During a real live game:** check the clock, power play, down and distance, and score alerts against the broadcast. These have only been tested with made-up data, and ESPN's power-play field is a guess.
3. **Jake approves:** merge the branch into `main`.
4. Confirm the project code SB (decision D-010).

## Ideas, not started

| Idea | Why | Size |
|---|---|---|
| Reserve the strip's space, so maximized windows stop above it | The bar covers the bottom edge of maximized windows | Medium |
| Start with Windows | One less thing to do | Small |
| One installer file, with no Python needed | Easier to share | Medium |
| More leagues (WNBA, MLS, CFL) | One entry each, plus soccer's clock | Small |

## Not tested

125% to 200% scaling on real screens, removing a monitor, sleep and resume, and full-screen apps.
