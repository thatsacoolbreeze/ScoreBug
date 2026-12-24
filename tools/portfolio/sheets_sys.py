"""SB-SYS-003 System context and SB-SYS-006 Data model."""
from lib import *

SYS = []

# ---------------- 003 SYSTEM CONTEXT ----------------
s = Sheet(3, 'context', 'System context', 'Who uses ScoreBug and what it depends on. It is one Windows program with no server of its own.')
s.actor(180, 300, 'Viewer', 'watches and clicks')
s.box(556, 290, 464, 250, 'SCOREBUG (Windows program)', [
    'Bottom line: strip that pages through games',
    'Score bugs: up to four floating panels',
    'Settings window and tray icon',
    'Refreshes each league on its own timer',
    'NFL, NHL, NBA, MLB, college football,',
    'college basketball, World Juniors',
    'Demo feed with made-up games for testing'], kind='core', tsize=19, size=14)
s.arrow([(204, 330), (552, 390)])
s.note(262, 300, 'click a game, drag the score bug,|right-click for the menu', size=13)
s.box(1240, 150, 396, 118, 'ESPN scores and details', ['Scores, team schedules, players and scorers', 'No key is sent by ScoreBug', 'No agreement or guarantee it stays the same'], kind='warn')
s.box(1240, 288, 396, 98, 'API-Sports (World Juniors only)', ['Needs the user’s own free key', 'At most 100 requests a day'], kind='warn')
s.box(1240, 406, 396, 98, 'ESPN logo images', ['Team logos, taken only over https from', 'ESPN’s image hosts (espncdn.com)'], kind='ext')
s.box(1240, 524, 396, 118, 'Windows desktop', ['Monitors, display scaling, taskbar, tray', 'The bar reserves its strip, so maximized', 'windows stop at it'], kind='ext')
s.arrow([(1020, 320), (1120, 320), (1120, 209), (1236, 209)])
s.arrow([(1020, 350), (1236, 350)])
s.arrow([(1020, 455), (1236, 455)])
s.arrow([(1020, 505), (1120, 505), (1120, 583), (1236, 583)])
s.cyl(588, 660, 400, 140, 'Files on the PC', ['%LOCALAPPDATA%\\ScoreBug', 'settings, last scores, team logos, log', 'API-Sports key, encrypted by Windows'])
s.arrow([(788, 540), (788, 656)])
s.note(800, 604, 'read and write', size=13)
s.actor(130, 660, 'Owner', 'Jake')
s.box(300, 660, 230, 100, 'GitHub', ['Source code', 'repository'], kind='ext')
s.arrow([(150, 690), (296, 700)], dash=True)
s.arrow([(415, 658), (415, 520), (552, 520)], dash=True)
s.note(403, 600, 'get the program', anchor='end', size=13)
s.legend(1240, 690, [('core', 'ScoreBug'), ('ext', 'Outside service or system'), ('warn', 'Outside dependency with a risk'),
                     ('store', 'Stored on the PC'), ('arrow', 'Use or data flow'), ('dash', 'Owner action')])
s.notes(['No sign-in or personal data. Settings stay on the PC; ESPN sees only which teams and games are asked for.',
         'If ESPN cannot be reached, the last good scores stay on screen (SB-SYS-008).',
         'First run: ScoreBug.cmd makes a private Python environment and downloads the display library (PySide6).'])
SYS.append(s)

# ---------------- 006 DATA MODEL ----------------
s = Sheet(6, 'data_model', 'Data model', 'The objects passed from the data side to the screen. The feed objects are frozen, so the screen never sees a half-changed game.')
s.table(64, 164, 344, 'Snapshot', [('', 'games', 'Game, many'), ('', 'leagues', 'LeagueStatus, many'), ('', 'events', 'ScoreEvent, many')])
s.table(64, 356, 344, 'LeagueStatus', [('', 'league', 'str'), ('', 'updated', 'datetime UTC'), ('', 'failing', 'bool'), ('', 'from_cache', 'bool')])
s.table(64, 556, 344, 'ScoreEvent', [('', 'game', 'Game'), ('', 'side', 'away | home'), ('', 'points', 'int'), ('', 'label', 'str, may be ""')])
s.table(498, 164, 420, 'Game', [('ID', 'id', 'str'), ('FK', 'league', 'League key'), ('', 'state', 'pre|live|final|off'),
    ('', 'start', 'datetime UTC'), ('', 'away, home', 'Team'), ('', 'away_score, home_score', 'int or none'),
    ('', 'status', 'ready to show'), ('', 'period, clock', 'int, str'), ('', 'away_line, home_line', 'by period'),
    ('', 'broadcast, note', 'str'), ('', 'headline, odds', 'str'), ('', 'situation', 'Situation')],
    note='key = league:id    winner = away, home or ""')
s.table(1000, 164, 300, 'Team', [('ID', 'id', 'str'), ('', 'abbr, name', 'str'), ('', 'full_name', 'str'), ('', 'color, alt_color', '#RRGGBB'),
    ('', 'logo_url', 'str'), ('', 'record', 'str'), ('', 'rank', 'int or none')], note='rank: college top 25 only')
s.table(1000, 448, 300, 'Situation', [('', 'down_distance', 'str'), ('', 'ball_on', 'str'), ('', 'possession', 'side'), ('', 'red_zone', 'bool'),
    ('', 'away/home_timeouts', 'int'), ('', 'balls, strikes, outs', 'int'), ('', 'bases', '3 x bool'), ('', 'power_play', 'side'),
    ('', 'last_play', 'str')], note='every field is optional')
s.table(1000, 730, 300, 'ScoringPlay', [('', 'side', 'away | home'), ('', 'when', '"Q2 11:27"'), ('', 'text', 'who and how'), ('', 'score', '"7-14"')],
    note='from the game summary, newest first')
s.table(1360, 164, 276, 'League', [('ID', 'key', 'str'), ('', 'label', 'str'), ('', 'path', 'str'), ('', 'sport', 'str'),
    ('', 'periods', 'int'), ('', 'params', 'dict'), ('', 'hours_ahead, back', 'int'), ('', 'source', 'espn|apisports'), ('', 'stale_after', 'seconds')])
s.table(1360, 418, 276, 'Settings', [('', 'leagues', 'list'), ('', 'favourites', '"NFL:BUF"'), ('', 'followed', 'game keys'), ('', 'motion', 'pages|scroll'),
    ('', 'edge', 'bottom|top'), ('', 'monitor', 'str'), ('', 'scale', '0.8 to 1.6'), ('', 'page_seconds', '4 to 30'),
    ('', 'scroll_speed', '1 to 5'), ('', 'show_odds', 'bool'), ('', 'score_alerts', 'bool'), ('', 'use_24h', 'bool'),
    ('', 'close_alerts', 'bool'), ('', 'auto_open', 'bool'), ('', 'bug_layout', 'row|block'), ('', 'splash, horn', 'bool'),
    ('', 'reserve_space', 'bool'), ('', 'day', 'not saved'), ('', 'bug_pos', 'x, y')], note='saved to disk on the PC', kind='store')
s.arrow([(408, 207), (494, 207)])                                  # Snapshot.games -> Game
s.arrow([(236, 265), (236, 352)])                                  # Snapshot.leagues -> LeagueStatus
s.arrow([(64, 249), (50, 249), (50, 590), (60, 590)])              # Snapshot.events -> ScoreEvent
s.arrow([(408, 599), (456, 599), (456, 400), (494, 400)])          # ScoreEvent.game -> Game
s.arrow([(918, 291), (996, 291)])                                  # Game.away/home -> Team
s.arrow([(918, 438), (958, 438), (958, 520), (996, 520)])          # Game.situation -> Situation
s.arrow([(708, 164), (708, 141), (1498, 141), (1498, 160)])        # Game.league -> League
s.box(498, 560, 420, 150, 'State of a game', ['`pre    not started', '`live   clock running or between periods', '`final  finished', '`off    postponed, cancelled or suspended'], kind='note', size=12.5)
s.box(64, 752, 854, 108, 'Rules that protect the screen', [
    'Frozen objects: a game being drawn cannot be changed by the fetching thread.',
    'Times are stored in UTC and shown in local time.',
    'Team colours are always #RRGGBB, with a fallback when ESPN omits them.'], kind='note', size=13)
s.notes(['Field names are taken from scorebug\\model.py, leagues.py, settings.py and details.py.',
         'Arrows point from a field to the object it holds or names.'])
SYS.append(s)
