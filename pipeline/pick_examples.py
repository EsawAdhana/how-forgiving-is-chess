"""Pick the real games that open on a board when the reader clicks a bar in the blunder chart (v1)
or a dot in the lead chart (v2), and write them to draft/data/examples.json.

For every rating group, from the Stockfish sample:
  v1  for each kind of reply (blundered right back, gave some back, kept it), 3 blunders whose
      opponent's very next move was that kind. The board opens on the blunder.
  v2  for each lead of T = 1 to 9 pawns, 3 players who got T pawns ahead right after one of their
      own moves, but never T + 1 (so a "+1" game isn't one where they were a queen up; for 9,
      anything from 9 up, mates included), and still lost. The board opens on the move where they
      first got T ahead.
Each set of 3 is picked at random (seed 448) from decisive games that ended in checkmate,
resignation, or on time and ran 10 to 80 moves, so the reader can step through a whole game. A
blunder only counts here if the page's own rule (game-chart.js, which works from the score after
each move) agrees with the pipeline's on both the blunder and the reply, so the board's "??" marks
always match the bar that was clicked.

Each game is stored compactly, and the page works out the positions from the moves:
  u  the moves as from-square then to-square ("e2e4 e7e5 ...")
  s  the same moves in chess notation ("e4 e5 ...")
  c  Stockfish's score after each move, from White's side, in hundredths of a pawn
  t  the mover's clock after each move, in seconds
  l  the loser (0 White, 1 Black)
  e  how it ended ("checkmate", "resignation", or "timeout")
  k  the ply the board opens on
No game ids, player names, or ratings are written, the same as for the lede games.

Usage (from Final/): .venv/bin/python -I pipeline/pick_examples.py data/sf_10plus5_5000 data/parsed_10day_full/*
"""
import glob, gzip, json, os, sys
from multiprocessing import Pool

import chess
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_draft import BLUNDER, GROUPS, LEAD_PAWNS, SLIP, TC, TOP, reply_kind  # noqa: E402

PER_CELL = 3
ENDINGS = ("checkmate", "resignation", "timeout")
MIN_MOVES, MAX_MOVES = 10, 80
KINDS = ("back", "some", "kept")
OUT = "draft/data/examples.json"


def endings_in(args):
    """{site: ending} for the sampled games in one part file."""
    path, sites = args
    try:
        df = pd.read_csv(path, usecols=["site", "tc", "ending"])
    except pd.errors.EmptyDataError:  # a part with no games in it
        return {}
    df = df[df.site.isin(sites)]
    return dict(zip(df.site, df.ending))


def page_drops(cps):
    """Each move's cost to its own mover the way game-chart.js works it out: from the score after
    the move before (the game starts at +0.20), on Lichess's -1 to 1 scale like the pipeline's."""
    white = 2 / (1 + np.exp(-0.00368208 * np.asarray(cps, dtype=float))) - 1
    before = np.concatenate([[2 / (1 + np.exp(-0.00368208 * 20)) - 1], white[:-1]])
    sign = np.where(np.arange(len(white)) % 2 == 0, 1, -1)  # White moves on even plies
    return (before - white) * sign


def page_kind(drop):
    return "back" if drop >= BLUNDER else "some" if drop >= SLIP else "kept"


def main():
    sf_dir, parsed = sys.argv[1], sys.argv[2:]
    mv = pd.read_csv(f"{sf_dir}/moves.csv.gz")
    gm = pd.read_csv(f"{sf_dir}/games.csv.gz")
    mv, gm = mv[mv.tc == TC], gm[(gm.tc == TC) & (gm.score != 0.5)].copy()
    gm["gband"] = gm.gband.map(lambda b: min(TOP, b))
    gm = gm[gm.plies.between(2 * MIN_MOVES, 2 * MAX_MOVES)]
    sites = set(gm.site)

    parts = [p for d in parsed for p in glob.glob(f"{d}/part*.csv.gz")]
    with Pool(8) as pool:
        ending = {k: v for found in pool.map(endings_in, [(p, sites) for p in parts]) for k, v in found.items()}
    samples = {}
    for d in parsed:
        for p in glob.glob(f"{d}/sample*.jsonl.gz"):
            with gzip.open(p, "rt") as f:
                for line in f:
                    if f'"{TC}"' not in line:  # skip the other time controls without parsing them
                        continue
                    g = json.loads(line)
                    if g["site"] in sites:
                        samples[g["site"]] = g
    gm["ending"] = gm.site.map(ending)
    gm = gm[gm.ending.isin(ENDINGS) & gm.site.isin(samples.keys())].set_index("site")
    mv = mv[mv.site.isin(gm.index)].sort_values(["site", "moveno", "side"])
    print(f"{len(gm)} games to pick from")

    after_pool = {(g, k): [] for g in GROUPS for k in KINDS}
    lead_pool = {(g, t): [] for g in GROUPS for t in LEAD_PAWNS}
    rows = {}
    for site, h in mv.groupby("site", sort=True):
        g = samples[site]
        if not (len(h) == len(g["sans"]) == len(g["clocks"])):
            continue  # the engine rows and the moves disagree, so skip the game
        cps, sides, drops = h.cp_after.values, h.side.values, h["drop"].values
        if np.isnan(cps).any():
            continue
        rows[site] = cps
        gb = int(gm.at[site, "gband"])
        mine = page_drops(cps)
        for ply in range(len(h) - 1):
            if drops[ply] >= BLUNDER and mine[ply] >= BLUNDER:
                kind = reply_kind(drops[ply + 1])
                if page_kind(mine[ply + 1]) == kind:
                    after_pool[(gb, kind)].append((site, ply))
        loser = 1 if gm.at[site, "score"] == 1.0 else 0
        own = np.flatnonzero(sides == loser)
        if len(own):
            mine_l = cps[own] * (1 if loser == 0 else -1)  # the loser's score after each of their moves
            t = min(LEAD_PAWNS[-1], int(mine_l.max() // 100))
            if t >= 1:
                first = own[np.argmax(mine_l >= t * 100)]
                lead_pool[(gb, t)].append((site, int(first)))

    def pack(site, key):
        g = samples[site]
        board, u, s = chess.Board(), [], []
        for san in g["sans"]:
            move = board.parse_san(san.rstrip("?!"))
            s.append(board.san(move))
            u.append(move.uci())
            board.push(move)
        return {"u": " ".join(u), "s": " ".join(s), "c": [int(x) for x in rows[site]],
                "t": [int(x) for x in g["clocks"]], "l": 1 if gm.at[site, "score"] == 1.0 else 0,
                "e": gm.at[site, "ending"], "k": key}

    rng = np.random.default_rng(448)
    out = {"after": {}, "leads": {}, "counts": {"after": {}, "leads": {}}}
    for (gb, kind), pool in after_pool.items():
        pick = rng.choice(len(pool), size=min(PER_CELL, len(pool)), replace=False)
        out["after"].setdefault(str(gb), {})[kind] = [pack(*pool[i]) for i in sorted(pick)]
        out["counts"]["after"].setdefault(str(gb), {})[kind] = len(pool)
    for (gb, t), pool in lead_pool.items():
        pick = rng.choice(len(pool), size=min(PER_CELL, len(pool)), replace=False)
        out["leads"].setdefault(str(gb), {})[str(t)] = [pack(*pool[i]) for i in sorted(pick)]
        out["counts"]["leads"].setdefault(str(gb), {})[str(t)] = len(pool)

    with open(OUT, "w") as f:
        json.dump(out, f, separators=(",", ":"))
    fewest = min(min(v.values()) for part in out["counts"].values() for v in part.values())
    print(f"wrote {OUT} ({os.path.getsize(OUT) / 1024:.0f} KB); the smallest cell had {fewest} games to pick from")


if __name__ == "__main__":
    main()
