"""Build the data file for the 10+5 rough draft (draft/data/draft.json).

Only rated 10+5 games (10 minutes each, plus 5 seconds a move) between players within 150
points. Rating groups are 200 points wide, with "under 800" at the bottom and "2200 and up"
at the top (2400+ alone is too rare in 10+5 to stand by itself).

Every share comes with a 95% margin of error. Two groups count as "clearly different" when
their 95% ranges don't overlap; a chart shows "no difference" when every group's range
overlaps every other group's.

Dec 1 rework ("how forgiving is chess"): the engine sample also gives
  swings        the share of decisive games where the loser was at 90%+ to win at some point,
                and where the winner made at least one blunder
  game_lines    60 random decisive games per group, as the winner's chance after each of the
                loser's moves
  after         what the blunderer's opponent did with the very next move
  leads         the share of players who first got T pawns ahead (T = 1 to 9) and still lost
  loose         swings and leads (3 and 9 pawns) counting every position, for About the data

"Had a 90%+ chance" and "got T pawns ahead" count only the positions right after the player's
own move (see best_score), so a player whose opponent just hung a queen isn't a queen ahead until
they've replied and are still that far ahead.

Usage: python3 -I build_draft.py <sf_dir> <out.json> <parsed_dir> [<parsed_dir> ...]
"""
import json, os, sys
from itertools import combinations
from multiprocessing import Pool

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parse_games import band, MATCHED_GAP  # noqa: E402
from build_data import read_games, load_samples, played_on, first_mate_chances  # noqa: E402

TC = "600+5"
TOP = 2200
GROUPS = list(range(600, TOP + 1, 200))  # 600 means "under 800", 2200 means "2200 and up"
ENDINGS = ("checkmate", "resignation", "timeout", "draw")
BLUNDER = 0.3  # a move that loses 30 points of win chance (Lichess's "blunder" line)
CLOCK_BINS = [0, 30, 60, 120, 300, 10_000]  # seconds left before the move
CLOCK_LABELS = ["under 30s", "30s to 1 min", "1 to 2 min", "2 to 5 min", "over 5 min"]
CLOSE = 150  # a "close" move: the mover is within 1.5 pawns (150 centipawns) either way before it
SLIP = 0.1   # a reply that loses 5 to 15 points of win chance "gives some back" (0.1 to 0.3 here)
CRUSHING = 0.9  # a 90% chance of winning, about 6 pawns ahead
LEAD_PAWNS = list(range(1, 10))  # leads of 1 to 9 pawns (a queen is worth about 9)
LINES_PER_GROUP = 60  # decisive games per group for the game-lines chart (two sets of 30)
LATE = 25  # the clock grid counts only moves 25 and later (see `pressure` below)


def win01(cp):
    """Lichess's win-chance curve on a 0 to 1 scale, from White's side (the article's "chance of
    winning"). Mate scores are stored as +-1000, which this treats as about 98%."""
    cp = np.clip(np.asarray(cp, dtype=float), -1000, 1000)
    return 1 / (1 + np.exp(-0.00368208 * cp))


def reply_kind(reply_drop):
    """What the opponent's very next move did after a blunder, from how much of their own win chance
    it lost (on Lichess's -1 to 1 scale, so 0.3 is 15 points): blundered right back, gave some back,
    or kept it."""
    if reply_drop >= BLUNDER:
        return "back"
    if reply_drop >= SLIP:
        return "some"
    return "kept"


def best_score(cps, sides, side, own_moves=True):
    """A side's best score (in centipawns, from its own side). cps are White-side scores after each
    move and sides holds who made each move (0 White, 1 Black). With own_moves (the article's
    rule), only the positions right after the side's own moves count, so not the moment right after
    the opponent's blunder, before the side has replied. own_moves=False counts every position
    (the looser check in About the data). None if there's nothing to count."""
    cps, sides = np.asarray(cps, dtype=float), np.asarray(sides)
    if own_moves:
        cps = cps[sides == side]
    return float((cps * (1 if side == 0 else -1)).max()) if len(cps) else None


def loser_peak(cps, sides, loser, own_moves=True):
    """The loser's highest chance of winning (0 to 1), by best_score's rule. loser is 0 for White,
    1 for Black. 0 if the loser never moved."""
    best = best_score(cps, sides, loser, own_moves)
    return 0.0 if best is None else float(win01(best))


def lead_results(cps, sides, score, own_moves=True):
    """For each side and each lead size T in LEAD_PAWNS that the side reached, one (T, result) row,
    where result is that side's final score (1 win, 0.5 draw, 0 loss). A side reaches T when its
    best_score is T pawns or more. Mates (+-1000) count as every lead."""
    rows = []
    for side, result in ((0, score), (1, 1 - score)):
        best = best_score(cps, sides, side, own_moves)
        if best is not None:
            rows.extend((t, result) for t in LEAD_PAWNS if best >= t * 100)
    return rows


def group(elo):
    return min(TOP, band(elo))


def is_close(mv):
    """True for each move made while the game was close. cp_before is the score from White's side,
    but "within 1.5 pawns either way" is the same from either side, so it doesn't need flipping."""
    return mv.cp_before.abs() <= CLOSE


def share(hits, n):
    """A share and its 95% margin of error (normal approximation)."""
    p = hits / n if n else 0.0
    return {"n": int(n), "p": round(p, 4), "moe": round(1.96 * np.sqrt(p * (1 - p) / n), 4) if n else None}


def mean(x):
    x = np.asarray(x, dtype=float)
    return {"n": int(len(x)), "p": round(float(x.mean()), 4), "moe": round(float(1.96 * x.std(ddof=1) / np.sqrt(len(x))), 4)}


def clustered(df, hit, by):
    """Share of rows where `hit` is true, with a margin that treats each game as one unit (the
    moves of one game aren't independent). Ratio estimator with a cluster-robust variance."""
    g = df.groupby(by).agg(y=(hit, "sum"), m=(hit, "size"))
    p = g.y.sum() / g.m.sum()
    k = len(g)
    var = ((g.y - p * g.m) ** 2).sum() / g.m.sum() ** 2 * k / max(1, k - 1)
    return {"n": int(g.m.sum()), "games": int(k), "p": round(float(p), 4), "moe": round(float(1.96 * np.sqrt(var)), 4)}


def verdict(rows):
    """Which pairs of groups are clearly different (95% ranges don't overlap)."""
    apart = [(a["group"], b["group"]) for a, b in combinations(rows, 2)
             if abs(a["p"] - b["p"]) > a["moe"] + b["moe"] + 1e-9]  # touching ranges overlap
    lo, hi = min(rows, key=lambda r: r["p"]), max(rows, key=lambda r: r["p"])
    return {"pairs": len(rows) * (len(rows) - 1) // 2, "apart": len(apart), "no_difference": not apart,
            "low": {"group": lo["group"], "p": lo["p"]}, "high": {"group": hi["group"], "p": hi["p"]}}


def per_group(fn, frame, key="gband"):
    rows = [dict(group=b, **fn(frame[frame[key] == b])) for b in GROUPS]
    return {"rows": rows, "verdict": verdict(rows)}


def main():
    sf_dir, out = sys.argv[1:3]
    dirs = sys.argv[3:]
    df = read_games(dirs)
    df = df[df.tc == TC]
    m = df[((df.welo - df.belo).abs() <= MATCHED_GAP) & (df.ending != "other")].copy()
    m["gband"] = ((m.welo + m.belo) // 2).map(group)

    endings = {e: per_group(lambda x, e=e: share((x.ending == e).sum(), len(x)), m) for e in ENDINGS}
    white = per_group(lambda x: mean(x.score), m)      # White's average score: 1 win, 0.5 draw, 0 loss
    length = per_group(lambda x: mean(x.plies / 2), m)  # full moves (a move by each player)

    # clocks, from the move sample (10% of 10+5 games, every game rated 2200+): minutes left on
    # each player's own clock right after their move 10, 20, 30 and 40, by their own rating
    samples = [g for g in load_samples(dirs).values()
               if g["tc"] == TC and abs(g["welo"] - g["belo"]) <= MATCHED_GAP]
    clock_rows = []
    for g in samples:
        for side, elo in ((0, g["welo"]), (1, g["belo"])):
            own = g["clocks"][side::2]
            if own and own[0] < 0.75 * g["base"]:
                continue  # "berserk" in an arena: this player started with half the clock
            for mv in (10, 20, 30, 40):
                if len(own) >= mv:
                    clock_rows.append({"site": g["site"], "pband": group(elo), "move": mv, "min": own[mv - 1] / 60})
    ck = pd.DataFrame(clock_rows)
    clock = {str(mv): per_group(lambda x: mean(x["min"]), ck[ck.move == mv], "pband") for mv in (10, 20, 30, 40)}

    # missed mate in one (python-chess replays, no engine): each player's first chance only
    with Pool(8) as pool:
        found = pool.map(first_mate_chances, samples, chunksize=200)
    mrows = [{"gband": group((g["welo"] + g["belo"]) // 2), "missed": not c["played"]}
             for g, cs in zip(samples, found) for c in cs]
    mf = pd.DataFrame(mrows)
    mate1 = per_group(lambda x: share(x.missed.sum(), len(x)), mf)

    # the Stockfish sample
    mv = pd.read_csv(f"{sf_dir}/moves.csv.gz")
    gm = pd.read_csv(f"{sf_dir}/games.csv.gz")
    mv, gm = mv[mv.tc == TC], gm[gm.tc == TC]
    gm["gband"] = gm.gband.map(lambda b: min(TOP, b))
    mv["gband"] = mv.gband.map(lambda b: min(TOP, b))
    mv["pband"] = mv.pband.map(lambda b: min(TOP, b))
    gm["ending"] = gm.site.map(df.drop_duplicates("site").set_index("site").ending)
    mv["blunder"] = mv["drop"] >= BLUNDER
    mv["clockbin"] = pd.cut(mv.clock_before, CLOCK_BINS, right=False, labels=CLOCK_LABELS)
    real = mv[mv.moveno > 1]  # the first move of each side is free in Lichess (no clock running)
    blunders = per_group(lambda x: clustered(x, "blunder", "site"), real, "pband")
    # blunder pressure counts only close moves. A move in a lost game rarely counts as a blunder (the
    # win chance has little left to lose), and low-rated players spend a lot of their clock in lost
    # games, so counting every move made low time look like it helped them.
    close = real[is_close(real)]
    # The grid also counts only moves 25 and later. Most moves made with over 5 minutes left come
    # in the opening, where blunders are rare, so comparing them with the late-game moves made on a
    # low clock mixes up "low time" with "later in the game". `pressure_all` keeps every close move,
    # and `pressure_moveno` is the middle (median) move number in each clock bin, for the text.
    late = close[close.moveno >= LATE]
    pressure = {lab: per_group(lambda x: clustered(x, "blunder", "site"), late[late.clockbin == lab], "pband")
                for lab in CLOCK_LABELS}
    pressure_all = {lab: per_group(lambda x: clustered(x, "blunder", "site"), close[close.clockbin == lab], "pband")
                    for lab in CLOCK_LABELS}
    pressure_moveno = {lab: float(close[close.clockbin == lab].moveno.median()) for lab in CLOCK_LABELS}
    po, _ = played_on(mv, gm)
    lost = po.dropna(subset=["after"])
    one_move = per_group(lambda x: share(x.one_move.astype(bool).sum(), len(x)), lost)

    # players who got 5+ pawns ahead at some point: the share who still lost
    ahead = []
    gi = gm.set_index("site")
    for site, h in mv.groupby("site"):
        cp = h.sort_values(["moveno", "side"]).cp_after.values
        ws = gi.at[site, "score"]
        for sign, res in ((1, ws), (-1, 1 - ws)):
            if (cp * sign >= 500).any():
                ahead.append({"gband": gi.at[site, "gband"], "lost": res == 0})
    af = pd.DataFrame(ahead)
    thrown = per_group(lambda x: share(x.lost.sum(), len(x)), af)

    # --- Dec 1 rework: how forgiving chess is at each rating ---
    mv = mv.sort_values(["site", "moveno", "side"])
    rng = np.random.default_rng(448)
    swing_rows, lead_rows, loose_rows, lines = [], [], [], {}
    for site, h in mv.groupby("site", sort=True):
        cps, sides = h.cp_after.values, h.side.values
        score = gi.at[site, "score"]
        gb = int(gi.at[site, "gband"])
        lead_rows.extend({"site": site, "gband": gb, "pawns": t, "lost": res == 0}
                         for t, res in lead_results(cps, sides, score))
        # the looser check for About the data: every position counts, including the moment right
        # after the opponent's blunder
        loose_rows.extend({"site": site, "gband": gb, "pawns": t, "lost": res == 0}
                          for t, res in lead_results(cps, sides, score, own_moves=False) if t in (3, 9))
        if score == 0.5:
            continue
        loser = 1 if score == 1.0 else 0
        bl = h[h.blunder]
        swing_rows.append({"site": site, "gband": gb,
                           "crushing": loser_peak(cps, sides, loser) >= CRUSHING,
                           "crushing_loose": loser_peak(cps, sides, loser, own_moves=False) >= CRUSHING,
                           "winner_blundered": bool((bl.side != loser).any())})
        # For the game-lines chart: the winner's chance right after each of the loser's own moves,
        # as a whole percent, so a line dips below 10% exactly when the game counts as one the loser
        # had won. m is the game's length in full moves, for the tooltip.
        w = win01(cps[sides == loser])
        lines.setdefault(gb, []).append({"w": [int(round(100 * (x if loser == 1 else 1 - x))) for x in w],
                                         "m": int((len(cps) + 1) // 2),
                                         "ending": gi.at[site, "ending"],
                                         "dip": swing_rows[-1]["crushing"]})
    sw = pd.DataFrame(swing_rows)
    swings = {"crushing": per_group(lambda x: share(x.crushing.sum(), len(x)), sw),
              "winner_blundered": per_group(lambda x: share(x.winner_blundered.sum(), len(x)), sw)}
    # Two sets of 30 games per group for the game-lines chart. Each set is picked at random, but
    # with as many dipping games as the group's overall share says (e.g. 12 of 30 under 800, where
    # 41% dip), so the chart doesn't tell a different story from its own title by luck of the draw.
    game_lines = {}
    half = LINES_PER_GROUP // 2
    for gb in GROUPS:
        pool = lines[gb]
        dipped = [g for g in pool if g["dip"]]
        rest = [g for g in pool if not g["dip"]]
        k = int(round(half * len(dipped) / len(pool)))  # dipping games per set of 30
        di, ri = rng.permutation(len(dipped)), rng.permutation(len(rest))
        game_lines[str(gb)] = [pool_game for s in range(2) for pool_game in
                               [dipped[i] for i in di[s * k:(s + 1) * k]] +
                               [rest[i] for i in ri[s * (half - k):(s + 1) * (half - k)]]]

    # after a blunder: the blunderer's opponent's very next move (the next row in the same game)
    nxt = mv.groupby("site")["drop"].shift(-1)
    ab = mv[mv.blunder & nxt.notna()].assign(kind=nxt[mv.blunder & nxt.notna()].map(reply_kind))
    after = {k: per_group(lambda x, k=k: clustered(x.assign(hit=x.kind == k), "hit", "site"), ab)
             for k in ("back", "some", "kept")}
    # the same, counting only blunders made while the blunderer was within 1.5 pawns (a check that
    # the gap isn't from blunders in games that were already lopsided)
    abc = ab[is_close(ab)]
    after_close = per_group(lambda x: clustered(x.assign(hit=x.kind == "back"), "hit", "site"), abc)

    # leads: of players who first got T pawns ahead, the share who still lost. A game can give a
    # row for each side, so the margins treat each game as one unit.
    lf = pd.DataFrame(lead_rows)
    leads = {str(t): per_group(lambda x: clustered(x, "lost", "site"), lf[lf.pawns == t]) for t in LEAD_PAWNS}

    # The looser check for the About the data section. The measures above count only the positions
    # right after a player's own move. Counting every position, including the moment right after
    # the opponent's blunder (like Black's 98% in the lede's first game), gives higher numbers, so
    # the text says whether the gaps between ratings still hold that way too.
    lo = pd.DataFrame(loose_rows)
    loose = {"crushing": per_group(lambda x: share(x.crushing_loose.sum(), len(x)), sw)}
    loose.update({str(t): per_group(lambda x: clustered(x, "lost", "site"), lo[lo.pawns == t]) for t in (3, 9)})

    data = {
        "meta": {"tc": TC, "dates": sorted(df.date.unique().tolist()), "n_games": int(len(df)),
                 "n_matched": int(len(m)), "groups": GROUPS, "n_sample": len(samples),
                 "sf_games": int(len(gm)), "sf_cell_min": int(gm.groupby("gband").size().min()),
                 "sf_cell_max": int(gm.groupby("gband").size().max())},
        "endings": endings, "white": white, "length": length, "clock": clock,
        "blunders": blunders, "pressure": pressure, "clock_labels": CLOCK_LABELS, "late_move": LATE,
        "pressure_all": pressure_all, "pressure_moveno": pressure_moveno,
        "one_move": one_move, "thrown": thrown, "mate1": mate1,
        "swings": swings, "game_lines": game_lines, "after": after, "after_close": after_close,
        "leads": leads, "lead_pawns": LEAD_PAWNS, "loose": loose,
    }
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out + ".tmp", "w") as f:
        json.dump(data, f, separators=(",", ":"))
    os.replace(out + ".tmp", out)
    print(f"wrote {out}: {len(m):,} evenly matched 10+5 games on {len(data['meta']['dates'])} days, "
          f"{len(gm):,} Stockfish games")


if __name__ == "__main__":
    main()
