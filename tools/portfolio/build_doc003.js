// SB-DOC-003 System architecture and drawing set (landscape, all nine sheets).
const K = require('./make.js');
const { P, H1, BR, CONTENTS, FIG, TABLE, CALLOUT, SP, makeDoc, docNo } = K;
const W = 13680;
const no = docNo(3);
const sheets = [
  ['how_it_works', 'How ScoreBug works', 'The whole program in plain language: ask for the scores, tidy the answer, decide what changed, show it. Start here.'],
  ['life_of_a_score_change', 'Life of a score change', 'One score followed from the play to the flash on screen. ScoreBug adds two waits of its own: until it next asks (at most 15 s for a live league) and until the game’s page comes round for the flash (at most 20 s).'],
  ['context', 'System context', 'Who uses it and what it depends on. The main outside risk is the ESPN scoreboard address, which carries no agreement or guarantee. The World Juniors come from a second source, API-Sports, with the user’s own free key.'],
  ['startup_shutdown', 'Start-up and shutdown', 'Only one copy runs. A damaged settings file is set aside rather than stopping the program, and saved scores appear while the first fetch is running.'],
  ['refresh_decision', 'Refresh decision', 'Each league chooses its own next fetch from what its games are doing, and backs off when fetches fail. The delayed check runs apart from fetching, so a fetch that hangs cannot hide old scores.'],
  ['data_model', 'Data model', 'The objects handed from the data side to the screen. They cannot be changed once made, so the screen never draws a half-updated game.'],
  ['screen_logic', 'Screen logic', 'Two independent loops. New scores appear at once; pages turn on their own clock, and games change places only at a turn.'],
  ['error_handling', 'Error handling', 'What happens with no network, a failing league, bad data or a damaged settings file. None of these stops the program.'],
  ['scoring_animation', 'Scoring animation', 'A score flashes at once. For favourite teams and followed games, a banner then crosses the screen when ESPN says who scored, or after 60 s without a name.'],
];
const num = i => `${K.CFG.code}-SYS-${String(i + 1).padStart(3, '0')}`;
const body = [
  ...CONTENTS(sheets.map((s, i) => `${s[1]} (${num(i)})`)), SP(200),
  P('ScoreBug is one Windows program with no server of its own. The data side (fetching, reading and remembering scores) never uses the window toolkit, and the display side draws only what it is handed. These drawings were checked against the program code; the full-size 17 x 11 in sheets are in 02_System_Drawings.'),
  CALLOUT('How to read the flow charts', 'Red pills start and end a path, grey boxes are actions, gold diamonds are decisions with their exits labelled Yes or No.', W),
  ...sheets.flatMap(([file, title, text], i) => [BR(), H1(`${title} (${num(i)})`), P(text),
    ...FIG(`Deliverables/02_System_Drawings/png/${num(i)}_${file}.png`, 760, `${num(i)}: ${title}.`)]),
];
makeDoc({ file: `${no}_ScoreBug_System_Architecture_and_Drawing_Set.docx`, docNo: no, title: 'System architecture and drawing set', land: true,
  coverOpts: { status: 'Issued for portfolio use. Jake approved Rev B on 24 December 2026; approval of Rev C is pending',
    subtitle: 'How ScoreBug is put together, with nine numbered system drawings' }, body });
