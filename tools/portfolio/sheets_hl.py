"""SB-SYS-001 How ScoreBug works, and SB-SYS-002 Life of a score change (plain language)."""
from lib import *

HL = []

# ---------------- 001 HOW SCOREBUG WORKS ----------------
s = Sheet(1, 'how_it_works', 'How ScoreBug works',
          'Plain-language schematic: get the scores, tidy them up, decide what changed, show it on the desktop.')
stages = [(64, 'A', 'ASK', 'ESPN, plus one more source', FILL['ext'][1]), (464, 'B', 'TIDY UP', 'one shape for every sport', FILL['core'][1]),
          (864, 'C', 'DECIDE', 'what changed, when to ask again', COL['gold']), (1264, 'D', 'SHOW', 'on top of the Windows desktop', RED)]
for x, letter, t, sub, color in stages:
    on = INK if color == COL['gold'] else '#FFFFFF'
    s.el.append(f'<rect x="{x}" y="142" width="372" height="56" rx="8" fill="{color}"/>')
    s.el.append(f'<circle cx="{x+30}" cy="170" r="17" fill="#FFFFFF"/>')
    s.text(x + 30, 176, letter, 17, 700, INK if color == COL['gold'] else color, anchor='middle', family='Barlow Condensed')
    s.text(x + 58, 167, t, 19, 700, on, family='Barlow Condensed')
    s.text(x + 58, 188, sub, 12, 400, on)
    if x < 1264:
        s.el.append(f'<path d="M{x+376} 170 l16 0" stroke="{PANEL}" stroke-width="3"/><path d="M{x+389} 162 l10 8 l-10 8 z" fill="{PANEL}"/>')


def col(x, items):
    y = 224
    for i, (t, lines, kind) in enumerate(items):
        h = 42 + 19 * len(lines)
        s.box(x, y, 372, h, t, lines, kind=kind, size=13, tsize=15)
        if i < len(items) - 1:
            s.arrow([(x + 186, y + h), (x + 186, y + h + 24)])
        y += h + 28
    return y


col(64, [('1  Pick the sports', ['NFL, NHL, NBA, MLB to start with;', 'college sports and World Juniors too'], 'box'),
         ('2  Ask for each league’s games', ['Each league is asked on its own,', 'so one failing does not stop the rest'], 'core'),
         ('3  Get team logos', ['Downloaded once and kept on the PC', 'for next time'], 'box')])
col(464, [('4  Read the answer', ['Pull out teams, score, clock and', 'situation from ESPN’s data'], 'core'),
          ('5  Skip broken or far-off games', ['A damaged or far-away game is left', 'out; the others still come through'], 'core'),
          ('6  Keep the last good scores', ['If a fetch fails, what was on screen', 'stays on screen'], 'core')])
col(864, [('7  Spot new scores', ['Compare with the last answer: who', 'scored (not tracked for basketball)'], 'core'),
          ('8  Set the next check', ['8 s for my games, 15 s for others;', 'much less often when nothing is on'], 'core'),
          ('9  Be honest about old data', ['No good fetch for 3 minutes during a', 'live game: mark it as delayed'], 'warn')])
col(1264, [('10  Bottom line', ['A thin strip that pages through', 'today’s games'], 'core'),
           ('11  Score alert', ['The cell fills with the team’s colour;', 'my games then cross the whole screen'], 'core'),
           ('12  Score bug', ['Click a game for a floating panel', 'with the clock. Up to four at once'], 'core'),
           ('13  You stay in control', ['Menu: my teams, follow a game,', 'settings, screen, pause, hide, quit'], 'box')])

# repeat loop: from "decide" back to "ask"
s.arrow([(1050, 524), (1050, 640), (250, 640), (250, 524)], dash=True)
s.note(650, 664, 'wait, then ask again (steps 2 to 9 repeat while ScoreBug is open)', anchor='middle', size=13)

s.box(64, 730, 772, 130, 'What makes it work this way', [
    'Fetching runs on its own timer, separate from what is on screen.',
    'Scores change in place: the bar is never wiped to reload.',
    'No server of its own. Only the World Juniors need a free key.',
    'It never takes the keyboard away from the program in use.'], kind='note', size=13)
s.legend(1264, 730, [('core', 'Main path'), ('box', 'Occasional or your choice'), ('warn', 'Safety check'), ('dash', 'Repeats')])
s.notes(['ScoreBug is an unofficial personal project. It uses no ESPN logo, name or artwork on screen.',
         'Detail drawings: refresh decision (SB-SYS-005), screen logic (007), error handling (008), scoring animation (009).',
         '"My games" are those of favourite teams, and single games followed from the right-click menu.'])
HL.append(s)

# ---------------- 002 LIFE OF A SCORE CHANGE ----------------
s = Sheet(2, 'life_of_a_score_change', 'Life of a score change',
          'One score followed from the field to a flash on your screen. Delays outside ScoreBug are not measured.')
steps = [
    ('the play', 'Team scores', ['At the game.', 'ScoreBug knows', 'nothing yet.'], 'box'),
    ('not measured', 'ESPN updates', ['The new score', 'appears in ESPN’s', 'scoreboard data.'], 'ext'),
    ('up to 15 s', 'ScoreBug asks', ['Every 8 seconds', 'for my games, 15', 'for other games.'], 'core'),
    ('', 'Reads it', ['The data becomes', 'a Game: teams,', 'score, clock.'], 'core'),
    ('', 'Compares', ['Higher than last', 'time? That makes', 'a score event.'], 'core'),
    ('', 'Screen told', ['The new picture', 'of all games is', 'handed to screen.'], 'core'),
    ('for 4 s', 'Flash', ['When its page shows,', 'the cell fills with', 'the team’s colour.'], 'core')]
bw, gap, x0 = 198, 31, 64
for i, (t, title, lines, kind) in enumerate(steps):
    x = x0 + i * (bw + gap)
    if t:
        s.el.append(f'<rect x="{x+24}" y="158" width="{bw-48}" height="34" rx="17" fill="{FILL["decision"][0]}" stroke="{FILL["decision"][1]}" stroke-width="1.5"/>')
        s.text(x + bw / 2, 180, t, 13.5, 700, COL['goldText'], anchor='middle', family='IBM Plex Mono')
    s.box(x, 212, bw, 140, None, [], kind=kind)
    s.badge(x + 24, 238, i + 1, SOFT if kind == 'box' else FILL[kind][1])
    s.text(x + 44, 243, title, 14, 700)
    for j, ln in enumerate(lines):
        s.text(x + 14, 280 + j * 21, ln, 13, 400, SOFT)
    if i < len(steps) - 1:
        s.arrow([(x + bw + 2, 282), (x + bw + gap - 2, 282)])

s.head(64, 408, 'WHICH PART OF THE PROGRAM DOES IT')
parts = [('espn.py', ['Asks ESPN and turns the', 'answer into Game objects.', 'Steps 3 and 4.'], 'core'),
         ('service.py', ['Decides when to ask, keeps', 'the last answer, finds what', 'changed. Steps 3, 5 and 6.'], 'core'),
         ('model.py', ['The shared words: Game,', 'Team, Situation, Snapshot,', 'ScoreEvent.'], 'box'),
         ('ui\\', ['Draws the bar and the score', 'bug, and runs the flash.', 'Step 7.'], 'core')]
for i, (t, lines, kind) in enumerate(parts):
    s.box(64 + i * 400, 424, 372, 112, t, lines, kind=kind)

s.head(64, 578, 'WHAT THE ALERT SAYS')
alerts = [('Football', ['TOUCHDOWN, FIELD GOAL', 'or SAFETY']), ('Hockey', ['GOAL']),
          ('Baseball', ['HOME RUN, RUN SCORES', 'or 2 RUNS SCORE']), ('When unsure', ['The cell just says', 'SCORE'])]
for i, (t, lines) in enumerate(alerts):
    s.box(64 + i * 400, 594, 372, 84, t, lines, kind='box')

s.head(64, 724, 'IF SOMETHING GOES WRONG ON THE WAY')
wrong = [('The fetch fails', ['The last good score stays up.', 'Next try after 15 s, then', 'doubling, at most 5 min.'], 'warn'),
         ('Three minutes with no news', ['A league with a live game is', 'marked delayed, so an old', 'score is not shown as new.'], 'warn'),
         ('Network comes back', ['The next good fetch brings the', 'current score and clears the', 'marker. No alert for old news.'], 'core'),
         ('Alerts switched off', ['The score still changes in', 'place; the cell does not', 'fill with colour.'], 'box')]
for i, (t, lines, kind) in enumerate(wrong):
    s.box(64 + i * 400, 740, 372, 112, t, lines, kind=kind)
    if i == 1:
        pass
s.arrow([(438, 796), (462, 796)]); s.arrow([(838, 796), (862, 796)])
s.notes(['The 8 s, 15 s, 3 min and 4 s figures are settings. In one live game Jake judged the whole delay at about 1 min behind the broadcast.',
         'A flash waits up to 20 s for its page to come round. Basketball has no alerts. The full-screen animation is SB-SYS-009.',
         'Refresh timing in full: SB-SYS-005. Data shapes: SB-SYS-006.'])
HL.append(s)
