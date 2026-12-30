# ScoreBug project instructions

## What this project is
ScoreBug is Jake's Windows desktop overlay that shows live scores the way a sports broadcast does: a bottom line for all games and a floating score bug for one. Personal project, public repository `thatsacoolbreeze/ScoreBug`, project code SB.

## Read first
1. `docs/02_ScoreBug_Design_Spec.md`: what it does, how it looks, how it is built.
2. `docs/03_Decision_Log.md`: decisions, options and reasons.
3. `docs/04_Status_and_Next_Steps.md`: where things stand.

## Files
- Jake's folder is `D:\ScoreBug`. It is the working copy and is kept the same as GitHub.
- D: does not record file ownership, so git refuses the folder. Use `git -c safe.directory=D:/ScoreBug ...`.
- Commit author: `Jake <263798335+thatsacoolbreeze@users.noreply.github.com>`, set in this folder's git config. Never use a personal email address in a commit.
- Never delete old work: code goes to `legacy\`, issued documents to `Deliverables\_superseded_YYYY-MM-DD\`.
- The Camping App folder on Jake's desktop is a reference for the standards. Read it, never change it.

## How to work on the app
1. The data side (`model`, `leagues`, `espn`, `service`, `logos`, `settings`, `demo`) never imports Qt.
2. Test: `.venv\Scripts\python -m pytest`. No test uses the network. Tests run on this PC only: no GitHub Actions (D-021).
3. Look at it: `.venv\Scripts\python tools\render_shots.py <folder>` draws every state to images. `ScoreBug.cmd --demo` runs it with made-up live games.
4. A fault that is found becomes a test.
   Setup file: `python tools/installer/build.py <folder>`, with PyInstaller and Inno Setup 6. Demo video: `tools/make_video.py`.
5. Record decisions in the decision log: options, reasons, who decided.
6. Follow `docs/Portfolio_Design_Standard.md` for documents and drawings. That copy is on this PC only and is not in GitHub. Its layout applies, but not its green: use ScoreBug's own colours, set in `tools/portfolio/config.json` (D-026).

## Rules
- The repository is public: no real names of other people, keys, private paths beyond those above, or team logos.
- No ESPN logo or name in the interface.
- No sound unless the user switches the horn on (D-022).
- The API-Sports key stays encrypted on the PC. Never print it, ask for it or put it in the repository.
- Jake is not a licensed engineer and is never given that title. Claude is credited as AI coworker.
