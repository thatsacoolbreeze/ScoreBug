SCOREBUG - ENGINEERING PORTFOLIO DELIVERABLES
Issued 24 December 2026. Revision C, build 2.1.0. Jake approved the program;
Revision C has new colours only; Jake's approval of it is pending. Jake approved revision B on
24 December 2026. Revision A is in _superseded_2026-12-23, revision B in _superseded_2026-12-24.
=============================================

Start here: 01_Documents\SB-DOC-001_ScoreBug_Engineering_Case_Study (Word or PDF).

01_Documents
  SB-DOC-001  Engineering case study            .docx + .pdf  (10 pages)
  SB-DOC-003  System architecture and drawings  .docx + .pdf  (11 pages, all 9 drawings)
  SB-DOC-004  Screenshots                       .docx + .pdf  (12 pages)
  Numbers 002 and 005 to 007 (timeline, feasibility study and model, slide deck)
  are not issued for this project.

02_System_Drawings
  ScoreBug_System_Drawings.pdf   all 9 sheets, 17 x 11 in, with title blocks
  png\  and  svg\                each sheet on its own (SVG scales without blur)

  SB-SYS-001  How ScoreBug works (plain-language functional schematic)
  SB-SYS-002  Life of a score change (the play to the flash on screen)
  SB-SYS-003  System context
  SB-SYS-004  Start-up and shutdown (flow chart)
  SB-SYS-005  Refresh decision (flow chart)
  SB-SYS-006  Data model
  SB-SYS-007  Screen logic (flow chart)
  SB-SYS-008  Error handling (flow chart)
  SB-SYS-009  Scoring animation (flow chart)

03_Images
  screenshots\  version 2 screens drawn from made-up games, with letter badges in place
                of team logos. 00_before_v1_bar.png is version 1.

Verification: 396 automated tests, and live scores checked against ESPN in an NBA and a college
football game on 23 December 2026. Not yet seen live: the full-screen scoring animation,
close-game alerts, NHL and World Juniors. Not tested: 150 to 200% scaling on real screens,
removing a monitor, full-screen programs, a full disk, sleep and resume.

Who made this: Jake (product owner and project lead) with Claude (Anthropic) as AI coworker.
Requirements by Jake; design decisions by both, each logged; code by Claude.
Claude also wrote the tests, drawings and documents. Jake tested version 2
during live games and approved it. Each decision is in docs\03_Decision_Log.md and Jake can reverse any of them.
Drawings are marked "Drawn: Claude (AI), Approved: Pending".

Professional status: Jake is not yet a licensed engineer (P.Eng.). ScoreBug is a personal
project, not professional engineering work. It is unofficial and not affiliated with ESPN.

To rebuild: powershell -ExecutionPolicy Bypass -File tools\portfolio\build.ps1
