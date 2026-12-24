"""Cut readable pieces out of the wide screenshots for the documents (into out/img, rebuilt every time)."""
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / 'Deliverables' / '03_Images' / 'screenshots'
OUT = HERE / 'out' / 'img'
OUT.mkdir(parents=True, exist_ok=True)


def crop(name, out, w=1.0, h=None):
    """Top-left part of a screenshot: w is a fraction of the width, h a height in pixels."""
    im = Image.open(SRC / f'{name}.png').convert('RGB')
    im.crop((0, 0, round(im.width * w), h or im.height)).save(OUT / f'{out}.png')


# case study: narrow page, so show less of the strip at a readable size
crop('00_before_v1_bar', 'cs_before', w=0.53)
crop('01_bar_nfl', 'cs_bar', w=0.4, h=112)
crop('11_score_alert', 'cs_alert', w=0.4, h=112)
crop('12_delayed', 'cs_delayed', w=0.4, h=112)
crop('20_bug_football', 'cs_bug', w=0.5)
crop('16_close_game', 'cs_close', w=0.4, h=112)
# screenshot book: landscape page, half of a 1920 px strip
for n in ('01_bar_nfl', '02_bar_nhl', '03_bar_nba', '04_bar_mlb', '05_bar_cfb', '06_bar_cbb', '07_bar_wjc', '15_my_games', '16_close_game'):
    crop(n, f'bk_{n}', w=0.5, h=112)
for n in ('10_scroll', '11_score_alert', '12_delayed', '30_scale_160', '30_scale_80'):
    crop(n, f'bk_{n}', w=0.5)
crop('13_no_games', 'bk_13_no_games', w=0.4)
print('crops written to', OUT)
