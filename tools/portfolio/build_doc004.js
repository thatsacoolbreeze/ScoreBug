// SB-DOC-004 Screenshots (landscape, captioned). Run crops.py first.
const K = require('./make.js');
const { P, H1, BR, FIG, CALLOUT, SP, makeDoc, docNo } = K;
const W = 13680, PXL = 912;
const no = docNo(4);
const shot = n => `Deliverables/03_Images/screenshots/${n}.png`;
const crop = n => `tools/portfolio/out/img/bk_${n}.png`;
const body = [
  CALLOUT('About these screens', 'Drawn by the program’s own screen code from made-up games, with letter badges in place of team logos. Player names are made up too. They are rendered to images, not photographed on a monitor. The one exception is the first picture, version 1. Wide strips are cut to their left part so the text stays readable.', W),
  H1('Before and after'),
  ...FIG(shot('00_before_v1_bar'), PXL, 'Version 1 bar, for comparison (team logos covered).'),
  ...FIG(crop('01_bar_nfl'), PXL, 'Version 2, NFL: live, coming up and finished games.'),
  H1('The bottom line, sport by sport'),
  ...FIG(crop('02_bar_nhl'), PXL, 'NHL, with a power play.'),
  ...FIG(crop('03_bar_nba'), PXL, 'NBA.'),
  ...FIG(crop('04_bar_mlb'), PXL, 'MLB, with bases, count and outs.'),
  ...FIG(crop('05_bar_cfb'), PXL, 'College football, with rankings.'),
  ...FIG(crop('06_bar_cbb'), PXL, 'College basketball.'),
  ...FIG(crop('07_bar_wjc'), PXL, 'World Juniors, from the second score source.'),
  ...FIG(crop('15_my_games'), PXL, 'My games: a favourite team’s game and a followed game stay in front of the NBA games.'),
  BR(), H1('Motion, alerts and old data'),
  ...FIG(crop('10_scroll'), 820, 'Scroll mode at three points along the strip.'),
  ...FIG(crop('11_score_alert'), 820, 'Score alerts: the cell fills with the scoring team’s colour.'),
  ...FIG(crop('16_close_game'), 820, 'Close-game alert: the bar turns to the game, once.'),
  ...FIG(crop('12_delayed'), 820, 'Scores marked as delayed when the feed has not answered.'),
  BR(), H1('Scoring animation'),
  ...FIG(shot('25_scoring_animation'), 860, 'Across the whole screen for 10 s, in games of favourite teams and followed games.'),
  H1('Messages and controls'),
  ...FIG(crop('13_no_games'), 760, 'No games, feed unreachable, and loading: the strip says which.'),
  ...FIG(shot('14_hover_controls'), PXL, 'With the mouse over the bar: previous, next, settings and hide.'),
  BR(), H1('The score bug'),
  ...FIG(shot('20_bug_football'), 770, 'Football: possession, timeouts, down and distance, red zone; closed (top) and open.'),
  ...FIG(shot('20_bug_hockey'), 770, 'Hockey: power play, and a shootout final.'),
  BR(),
  ...FIG(shot('20_bug_baseball'), 770, 'Baseball: bases, count, outs and innings.'),
  ...FIG(shot('20_bug_basketball'), 770, 'Basketball: professional and college.'),
  BR(), H1('Several games at once'),
  ...FIG(shot('21_four_in_a_row'), PXL, 'Four score bugs in one row, as wide as a 1920 px screen.'),
  ...FIG(shot('22_two_by_two'), 620, 'The same four, two by two.'),
  H1('My teams'),
  ...FIG(shot('26_my_teams'), 520, 'Last result and next game for each favourite team.'),
  BR(), H1('Players and scorers'),
  ...FIG(shot('23_players_and_scorers'), 880, 'The open drawer during a live game: score by period, best players and who scored.'),
  BR(), H1('Other states'),
  ...FIG(shot('24_bug_states'), 880, 'Before the game, postponed, halftime, delayed, a score alert and finals.'),
  BR(), H1('Size'),
  ...FIG(crop('30_scale_160'), 700, 'Size set to 160%.'),
  ...FIG(crop('30_scale_80'), 700, 'Size set to 80%.'),
  BR(), H1('Settings'),
  ...FIG(shot('40_settings'), 590, 'Leagues and their order, favourite teams and display choices.'),
];
makeDoc({ file: `${no}_ScoreBug_Screenshots.docx`, docNo: no, title: 'Screenshots', land: true,
  coverOpts: { subtitle: 'The bottom line, score bugs, scoring animation and settings', hero: 'tools/portfolio/out/img/cs_bar.png' }, body });
