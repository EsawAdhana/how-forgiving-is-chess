# How forgiving is chess?

An interactive article about how much a single mistake costs at each rating, using ten-minute
games from Lichess. It's my final project for Stanford CS 448B (Data Visualization), Fall 2026.

Live site: https://esawadhana.github.io/how-forgiving-is-chess/

## What's here

- `index.html`: the published page, as one self-contained file (built from `draft/` by
  `pipeline/bundle_draft.py`). It only loads D3 and two fonts from the web.
- `draft/`: the page's source. `index.html` holds all the text and `style.css` the look. `js/`
  has one file per chart (`game-chart.js` for the two games at the top, `after-chart.js` for
  the blunder chart, and `lead-chart.js` for the lead chart), plus `examples.js`, which opens a
  real game under a chart when you click it, `facts.js`, which fills the numbers into the text,
  `board.js` and `pieces.js` for the chess boards, and `main.js`, which draws everything.
  `data/draft.json`, `data/lede.json`, and `data/examples.json` are the only data the page reads.
- `pipeline/`: the Python that downloads the Lichess games, parses them, scores a sample with
  Stockfish, and builds the page's data, with tests.

## Run it locally

Open `index.html` in Chrome. To work on the source instead, serve `draft/` with
`python3 -m http.server 8000 -d draft` and open http://localhost:8000 (the browser blocks the
data files on a `file://` page).

## Rebuild the data

The raw and parsed games (about 13 GB) aren't in this repository. These commands rebuild them
from the Lichess open database, run from the repository root, with zstd and Stockfish installed
and a Python 3 virtual environment at `.venv` (`pip install -r requirements.txt`).

1. Download the start (about one day) of each month's file:
   `.venv/bin/python -I pipeline/fetch.py data/raw 2026-01 2026-02 2026-03 2026-04 2026-05 2026-06 2026-07 2026-08 2026-09 2026-10`
2. Parse day 1 of each month (about 25 minutes in all):
   `OUT=data/parsed_10day_full zsh pipeline/parse_10day.sh 2026-01 2026-02 2026-03 2026-04 2026-05 2026-06 2026-07 2026-08 2026-09 2026-10`
3. Score about 5,400 evenly matched games per rating group with Stockfish (about 2.5 hours on 9
   cores, and rerunning it reuses the games already scored):
   `SF_TCS=600+5 SF_TOP_BAND=2200 SF_CELL_TOTAL=5400 SF_VALIDATE=0 .venv/bin/python -I pipeline/sf_sample.py data/sf_10plus5_full data/parsed_10day_full/*`
4. Keep a random 5,000 of each group's scored games, so every group is the same size (2200+ only
   had 5,387 games to pick from):
   `.venv/bin/python -I pipeline/subsample_sf.py data/sf_10plus5_full data/sf_10plus5_5000 5000`
5. Build the page's data (about 16 minutes, most of it replaying every game to find mates in one):
   `.venv/bin/python -I pipeline/build_draft.py data/sf_10plus5_5000 draft/data/draft.json data/parsed_10day_full/*`
6. Bundle the page: `python3 -I pipeline/bundle_draft.py`, then copy `draft/dist/index.html` to `index.html`.

`pipeline/pick_lede.py` picked the two games at the top of the article by rule, from the first
6,902 games I scored, and its output is already in `draft/data/lede.json`. The real games under
the two charts come from
`.venv/bin/python -I pipeline/pick_examples.py data/sf_10plus5_5000 data/parsed_10day_full/*`
(about 20 seconds), which writes `draft/data/examples.json`.

Tests: `.venv/bin/python -I pipeline/test_parse_games.py`, `pipeline/test_sf_sample.py`, and
`pipeline/test_build_draft.py`.

## Data and credits

The games come from the [Lichess open database](https://database.lichess.org/), which is in the
public domain, and player names and game IDs are left out of the published data. Positions were
scored with [Stockfish 19](https://stockfishchess.org/) through
[python-chess](https://python-chess.readthedocs.io/), and the chance of winning uses
[Lichess's formula](https://lichess.org/page/accuracy). The charts use [D3](https://d3js.org/)
v7. The boards copy Lichess's default look, with Colin M.L. Burnett's chess pieces (GPL), taken
from python-chess.

I did this project alone. I used Claude Code to help write the data pipeline and some of the
chart code.
