# ScoreBug decision log

One entry for each decision that shapes the product: what was decided, what else was considered, why, and who decided. Newest first. "Claude" means Claude decided under Jake's instruction of 23 December 2026 to coordinate and make the decisions; Jake can reverse any of them.

| No. | Date | Decision | Options considered | Why | Decided by | Status |
|---|---|---|---|---|---|---|
| D-014 | 23 Dec 2026 | Keep favourite teams' games and followed games pinned at the front, up to three, and open their score bug at the start | A "my games" page that comes round with the others; no limit | Jake wants to focus on particular games. A pinned game is always in view; the limit leaves room for the rest. | Jake asked; Claude chose the method | Built, not merged |
| D-013 | 23 Dec 2026 | Announce a close finish once per game by turning the bar to it. Basketball uses 5 points and 3 minutes, not one basket. | A Windows notification; a sound; strictly one score | It is hard to miss without interrupting other work. A strict 3 points comes and goes between updates in basketball. | Jake asked; Claude chose the limits | Built, not merged |
| D-012 | 23 Dec 2026 | Add a Screen choice to the right-click menu | Leave it in the settings window only | Jake asked to move the bar to any screen. The setting existed but was hard to find. | Jake asked; Claude chose the menu | Built |
| D-011 | 23 Dec 2026 | Reserve the bar's strip with Windows, on by default, with a setting to turn it off | Keep covering the edge of maximized windows; hide the bar when a window is maximized; off by default | It is how the taskbar works, so windows adjust by themselves and Windows takes the space back even after a crash. The cost is that the space is not available to maximized windows while the bar shows. | Jake approved; Claude chose the method | Built |
| D-010 | 23 Dec 2026 | Project code **SB** for documents and drawings | Ask first | The standard asks for a two-letter code, and SB is the obvious one. Nothing outside the project uses it yet. | Claude | Jake to confirm |
| D-009 | 23 Dec 2026 | Work on a branch, `claude/scorebug-2`; `main` keeps version 1 until Jake approves | Push straight to `main` | Jake can compare the two and nothing old is lost | Claude; merge approved by Jake | Done: merged 23 Dec 2026 |
| D-008 | 23 Dec 2026 | Portfolio screenshots use demo games and letter badges, not team logos | Real games with real logos | The repository is public and the logos belong to the teams. The app itself downloads them from ESPN on the user's own PC. | Claude | Active |
| D-007 | 23 Dec 2026 | Style it like a broadcast, with its own name, colours and tab. No ESPN logo or wordmark. | Copy ESPN's graphics exactly | It gives the look Jake asked for without passing off ESPN's trade marks as ours | Claude | Active |
| D-006 | 23 Dec 2026 | Keep the last good scores and mark them as delayed when a feed fails | Blank the bar; show old scores with no mark | Blank is useless, and old scores with no mark are misleading | Claude | Active |
| D-005 | 23 Dec 2026 | Each league refreshes on its own timer: 15 s with a live game, slower when nothing is on | One fixed timer; refresh after each page cycle, as in version 1 | Version 1 stopped refreshing when all games fit on one page. Separate timers are quick when it matters and light on ESPN's servers when it does not. | Claude | Active |
| D-004 | 23 Dec 2026 | Two displays: a bottom line for all games, and a score bug for one game | Bottom line only; score bug only | Version 1 was a bottom line, but "score bug" on television means the panel for one game. Clicking a game joins the two. | Claude | Active |
| D-003 | 23 Dec 2026 | Build the display with Qt (PySide6) in Python | Stay with Tkinter; Electron or a web page; C# with WPF | Tkinter has no smooth image scaling or per-pixel transparency, which is why version 1 looked rough. Electron ships a whole browser for a thin strip. C# would drop the Python that Jake already has. The cost is one library to install. | Claude | Active |
| D-002 | 23 Dec 2026 | Start the code again instead of patching version 1 | Fix version 1 in place | The feed, timing and drawing were in one class, so the faults could not be fixed or tested apart | Claude | Active |
| D-001 | 23 Dec 2026 | Keep the old files in `legacy\` | Delete them; leave them in the main folder | The standard is that old work is moved, never deleted | Claude, following Jake's standard | Done |

## Known limits

- The scores come from an ESPN web address that has no published terms or guarantee for this use. ESPN can change or close it at any time. This is fine for personal use; it would need a licensed feed before any public release.
- ESPN's feed runs behind the live event, and the app adds up to 15 seconds.
