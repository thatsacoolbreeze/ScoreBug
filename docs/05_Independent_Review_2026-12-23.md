# Independent review, 23 December 2026

A separate AI reviewer that had not written the code was asked only to break it. It found 19 faults, none severe, by experiment or from the code. All were accepted.

| No. | Severity | Fault | Fix |
|---|---|---|---|
| 1 | Medium | With one page, a game that went live stayed behind finished games | Sort again on the page timer |
| 2 | Medium | One failed fetch marked a league as delayed at once | Only after 3 minutes, with a live game |
| 3 | Medium | The score bug could stay open on frozen data | Closes with its league, or 3 minutes after its game leaves the feed |
| 4 | Medium | A half-downloaded logo was kept for ever | Length and ending checked; a bad file is dropped and fetched again |
| 5 | Medium | A first setup that was cut short failed on every later start | The launcher repairs it |
| 6 | Medium | The scrolling strip changed order in view | New order enters off screen |
| 7 | Low to medium | Games moved while being read, so a click could hit the wrong one | Order changes only at a page turn |
| 8 | Low to medium | An alert stayed up after the score was taken back | Alert dropped |
| 9 | Low to medium | Ranked college teams with 3-digit scores were cut off | Layout changed |
| 10 | Low | Records and losing scores fell below the 4.5:1 contrast goal | Dimmed only as far as the goal allows |
| 11 | Low | An odd monitor number stopped the app starting | Checked safely |
| 12 | Low | League names lost their capitals in the warning | Written properly |
| 13 | Low | A failing league could go unseen on a full page | Mark on the league tab |
| 14 | Low | Quit could leave the program running for up to 25 s | Ends within about 2 s |
| 15 | Low | Quick settings changes caused repeated downloads | One at a time for each league and day |
| 16 | Low | Impossible dates or addresses in the feed could stop drawing | Refused when read |
| 17 | Low | A damaged score file with wrong types was accepted | Types checked |
| 18 | Low | Two starts at the same instant could give two copies | Lock file |
| 19 | Low | The launcher blamed the internet when Python was missing | Tries Python first, and says which part failed |

**Held up:** damaged and hostile feed data, the logo address rules, hostile settings files, bar widths from 800 to 7680, 5,000 updates in a row with steady memory, and 246 simulated hours of running.

**Not tested:** removing a monitor, sleep and resume, a full disk, and a real live game.
