"""Pick the two lede games for the 10+5 draft and write them to draft/data/lede.json.

Dec 1 rework: the article is about how forgiving chess is at each rating, so the lede shows one
game of each kind, both picked by rule from the Stockfish sample rather than by hand:
  - low:  two players under 800. The game swung: the eventual loser had a 90%+ chance of winning
          at some point (true in about four in ten decisive under-800 games), the lead changed
          hands at least twice, and at least one blunder was answered by a blunder right back.
  - high: two players rated 2400+. One blunder decided it: the loser never had better than a
          60% chance, made exactly one blunder, and the winner made none.
Both ended in checkmate or resignation, not on time, and run 20 to 50 moves. Of the games that
pass, the pick is the one whose number of blunders (both players) is closest to its group's
median, then whose length is closest to the median length (ties go to the game id), so it isn't
a freak game and the pick is the same every run.

A blunder is a move that loses 15+ points of the mover's chance of winning (0.3 on Lichess's -1 to
1 scale). "The lead" belongs to whoever has a 75%+ chance (about 3 pawns ahead).

The game ids stay out of the published file (they identify the players); they go to
data/lede_game.txt instead. Ratings are not published either, only the range.

Usage (from Final/): .venv/bin/python -I pipeline/pick_lede.py data/sf_10plus5 data/parsed_10day/*

Dec 3: the article's two games were picked from data/sf_10plus5 (the first 6,902 games). On the
bigger data/sf_10plus5_full sample this rule picks two other games, and the lede text is written
around the current two, so don't rerun it there unless the lede is rewritten too.
"""
import glob, gzip, json, os, sys

import chess
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_draft import win01  # noqa: E402

TC = "600+5"


def lead_changes(cps):
    """How many times the lead (a 75%+ chance) passed from one player to the other."""
    w = win01(cps)
    leader = [1 if x >= 0.75 else -1 for x in w if x >= 0.75 or x <= 0.25]
    return sum(a != b for a, b in zip(leader, leader[1:]))


def describe(h, score):
    """Facts about one game from its engine rows (sorted by ply)."""
    cps = h.cp_after.values
    loser = 1 if score == 1.0 else 0
    w = win01(cps)
    lw = w if loser == 0 else 1 - w
    drops = h["drop"].values
    sides = h.side.values
    bl = drops >= 0.3
    back = bool((bl[:-1] & bl[1:]).any())  # a blunder answered by a blunder right back
    return {"loser": loser, "peak": float(lw.max()), "changes": lead_changes(cps), "back": back,
            "loser_bl": int((bl & (sides == loser)).sum()), "winner_bl": int((bl & (sides != loser)).sum()),
            "moves": (len(cps) + 1) // 2}


PICKS = [
    {"key": "low", "who": "two players rated under 800", "group": "Under 800",
     "players": lambda r: r.welo < 800 and r.belo < 800,
     "rule": lambda f: f["peak"] >= 0.9 and f["changes"] >= 2 and f["back"]},
    {"key": "high", "who": "two players rated 2200 and up", "group": "2200+",
     "players": lambda r: r.welo >= 2400 and r.belo >= 2400,
     "rule": lambda f: f["peak"] < 0.6 and f["loser_bl"] == 1 and f["winner_bl"] == 0},
]


def main():
    sf_dir, parsed = sys.argv[1], sys.argv[2:]
    mv = pd.read_csv(f"{sf_dir}/moves.csv.gz")
    gm = pd.read_csv(f"{sf_dir}/games.csv.gz")
    mv, gm = mv[mv.tc == TC], gm[gm.tc == TC].copy()
    sites = set(gm.site)

    # how each sampled game ended, and its moves and clocks
    ending, samples = {}, {}
    for d in parsed:
        for p in glob.glob(f"{d}/part*.csv.gz"):
            try:
                df = pd.read_csv(p, usecols=["site", "tc", "ending"])
            except pd.errors.EmptyDataError:  # a part with no games in it
                continue
            df = df[df.site.isin(sites)]
            ending.update(zip(df.site, df.ending))
        for p in glob.glob(f"{d}/sample*.jsonl.gz"):
            with gzip.open(p, "rt") as f:
                for line in f:
                    g = json.loads(line)
                    if g["site"] in sites:
                        samples[g["site"]] = g
    gm["ending"] = gm.site.map(ending)
    gm = gm[(gm.score != 0.5)].set_index("site")
    rows = mv[mv.site.isin(gm.index)].sort_values(["site", "moveno", "side"])
    facts = {site: describe(h, gm.at[site, "score"]) for site, h in rows.groupby("site")}

    games, picked = [], []
    for spec in PICKS:
        pool = gm[[spec["players"](r) for r in gm.itertuples()]]
        median_moves = np.median([facts[s]["moves"] for s in pool.index])
        nbl = lambda s: facts[s]["loser_bl"] + facts[s]["winner_bl"]
        median_bl = np.median([nbl(s) for s in pool.index])
        ok = [s for s in pool.index
              if pool.at[s, "ending"] in ("checkmate", "resignation") and s in samples
              and 20 <= facts[s]["moves"] <= 50 and spec["rule"](facts[s])]
        ok.sort(key=lambda s: (abs(nbl(s) - median_bl), abs(facts[s]["moves"] - median_moves), s))
        site = ok[0]
        g = samples[site]
        cps = rows[rows.site == site].cp_after.tolist()
        assert len(cps) == len(g["sans"]) == len(g["clocks"]), (len(cps), len(g["sans"]), len(g["clocks"]))
        board, plies = chess.Board(), []
        for san, cp, clock in zip(g["sans"], cps, g["clocks"]):
            move = board.parse_san(san.rstrip("?!"))
            plies.append({"san": board.san(move), "uci": move.uci(), "cp": int(cp), "clock": int(clock)})
            board.push(move)
            plies[-1]["fen"] = board.fen()
        f = facts[site]
        games.append({"key": spec["key"], "who": spec["who"], "group": spec["group"],
                      "ending": pool.at[site, "ending"], "loser": "white" if f["loser"] == 0 else "black",
                      "lead_changes": f["changes"], "loser_peak": round(f["peak"], 3),
                      "median_moves": float(median_moves), "blunders": nbl(site), "median_blunders": float(median_bl),
                      "plies": plies})
        picked.append(site)
        print(f"{spec['key']}: {len(ok)} candidates of {len(pool)}; picked a {pool.at[site, 'ending']} game, "
              f"{f['moves']} moves (median {median_moves}), {nbl(site)} blunders (median {median_bl}), facts {f}")

    with open("draft/data/lede.json", "w") as f:
        json.dump({"tc": TC, "games": games}, f)
    with open("data/lede_game.txt", "w") as f:
        f.write("\n".join(picked) + "\n")


if __name__ == "__main__":
    main()
