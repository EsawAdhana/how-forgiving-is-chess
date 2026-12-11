"""Combine the parsed games and our Stockfish sample into the one JSON file the article loads.

Usage: python3 -I build_data.py <sf_dir> <out.json> <parsed_dir> [<parsed_dir> ...]
"""
import glob, gzip, json, os, re, sys
from collections import Counter
from multiprocessing import Pool

import chess
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parse_games import band, MATCHED_GAP  # noqa: E402

MIN_N = 300                          # drop cells with fewer games (or moves) than this
TCS = ("60+0", "180+0", "600+0")     # the three time controls the article compares
ENDINGS = ("checkmate", "resignation", "timeout", "draw")


def read_part(p):
    """A worker chunk can be empty (ONLY_DATE dropped all its games); skip it."""
    try:
        return pd.read_csv(p, dtype={"hour": str})
    except pd.errors.EmptyDataError:
        return None


def read_games(dirs):
    df = pd.concat(read_part(p) for d in dirs for p in sorted(glob.glob(f"{d}/part*.csv.gz")))
    df = df[df.speed.isin(["Bullet", "Blitz", "Rapid", "Classical"])]
    df["gband"] = ((df.welo + df.belo) // 2).map(band)  # a game's rating group: the players' average
    return df


def merge_aggs(dirs):
    """Add up the per-month clock sums that parse_games.py wrote."""
    merged = {}
    for d in dirs:
        for name, cells in json.load(open(f"{d}/moves_agg.json")).items():
            m = merged.setdefault(name, {})
            for k, v in cells.items():
                m[k] = [a + b for a, b in zip(m[k], v)] if k in m else list(v)
    return merged


def endings_tc(m):
    """Share of games ending each way, for every time control and rating group."""
    e = m[(m.ending != "other") & m.tc.isin(TCS)].groupby(["tc", "gband", "ending"]).size().unstack(fill_value=0)
    return [{"tc": t, "band": int(b), "n": int(r.sum()), **{k: round(float(r.get(k, 0) / r.sum()), 4) for k in ENDINGS}}
            for (t, b), r in e.iterrows() if r.sum() >= MIN_N]


def early_mates(m):
    """Three-minute games that ended in checkmate within each player's first 10 moves (20 plies),
    as a share of all games in each rating group."""
    g = m[(m.tc == "180+0") & (m.ending != "other")]
    quick = lambda x: (x.ending == "checkmate") & (x.plies <= 20)
    return [{"band": int(b), "n": int(len(x)), "count": int(quick(x).sum()), "share": round(float(quick(x).mean()), 5)}
            for b, x in g.groupby("gband")]


def quick_mates(agg, tc="180+0", band_=600):
    """Every evenly matched three-minute game under 800 that ended in checkmate within each
    player's first 10 moves (20 plies), counted by parse_games.py over all games. Returns how many
    there were, how many landed on f7 or f2 (the pawn squares next to each king), the most common
    mating move, and the most common whole game (the shortest one if tied), with its final
    position for the board."""
    squares = Counter()
    for k, (n,) in agg["quick"].items():
        t, b, matched, sq = k.split("|")
        if t == tc and int(b) == band_ and matched == "1":
            squares[sq] += n
    games = Counter()
    for k, (n,) in agg["quick_games"].items():
        t, b, matched, moves = k.split("|")
        if t == tc and int(b) == band_ and matched == "1":
            games[tuple(moves.split(" "))] += n
    total = sum(squares.values())
    assert total == sum(games.values()), "every quick mate should have its game"
    finals = Counter()
    for sans, n in games.items():
        finals[sans[-1]] += n
    top_final, top_count = finals.most_common(1)[0]
    example, count = min(games.items(), key=lambda kv: (-kv[1], len(kv[0]), kv[0]))  # the most common game
    board = chess.Board()
    for san in example:
        last = board.push_san(san)
    assert board.is_checkmate()
    # four-move mates that end Qxf7# (7 plies), the pattern of the example game
    four_move = sum(n for sans, n in games.items() if len(sans) == 7 and sans[-1] == "Qxf7#")
    return {"quick_mates": total, "on_f7_f2": squares["f7"] + squares["f2"], "top_final": top_final,
            "top_count": top_count, "four_move_qxf7": four_move,
            "example": {"sans": list(example), "count": count, "fen": board.fen(),
                        "last": [chess.square_name(last.from_square), chess.square_name(last.to_square)]}}


def by_day(m):
    """The three-minute headline shares computed separately for each day, to show they aren't one-day flukes."""
    rows = []
    for date, g in m[(m.tc == "180+0") & (m.ending != "other")].groupby("date"):
        for b in (600, 2400):
            x = g[g.gband == b]
            rows.append({"date": date, "band": b, "n": int(len(x)),
                         **{k: round(float((x.ending == k).mean()), 4) for k in ENDINGS}})
    return rows


def reach_30(agg):
    """Share of players (by their own rating) who made at least 30 moves, per time control:
    players counted at move 30 divided by players counted at move 1."""
    a = agg["clock"]
    return [{"tc": tc, "band": b, "share": round(a[f"{tc}|{b}|30"][0] / a[f"{tc}|{b}|1"][0], 4)}
            for tc in TCS for b in range(600, 2600, 200)]


def clock(agg, name="clock30", last_move=30):
    """For each time control, rating group and move: average share of the starting clock left
    and average seconds spent, by each player's own rating. The chart uses "clock30": only
    players who made at least 30 moves, so each line follows the same players at every move."""
    rows = []
    for k, (n, frac, spent) in agg[name].items():
        tc, b, mv = k.split("|")
        if n >= MIN_N and tc in TCS and int(mv) <= last_move:
            rows.append({"tc": tc, "band": int(b), "move": int(mv), "n": n,
                         "left": round(frac / n, 4), "sec": round(spent / n, 3)})
    return sorted(rows, key=lambda r: (r["tc"], r["band"], r["move"]))


def load_samples(dirs):
    """The games copied out for the Stockfish pass, with their moves and clocks."""
    out = {}
    for d in dirs:
        for path in glob.glob(f"{d}/sample*.jsonl.gz"):
            with gzip.open(path, "rt") as f:
                for line in f:
                    g = json.loads(line)
                    g["_date"] = os.path.basename(d.rstrip("/")) + "-01"  # each dir holds day 1 of a month
                    out[g["site"]] = g
    return out


def played_on(mv, gm):
    """For decisive games in the engine sample: the ply where the eventual loser's position was
    lost for good (5+ pawns down and never back above 3 pawns down), whether that happened in
    one move (the loser was within 1.5 pawns, or ahead, right before it), how many more moves
    the loser played after it, and whether the game ended in checkmate. If gm has an "ending"
    column, the summary also says how often a game lost on time was lost by the player who was
    ahead (by 1.5 pawns or more on the last move)."""
    mv = mv.sort_values(["site", "moveno", "side"])
    gm = gm.set_index("site")
    rows = []
    for site, h in mv.groupby("site", sort=False):
        score = gm.at[site, "score"]
        if score == 0.5:
            continue
        loser = 1 if score == 1.0 else 0  # side index: 0 white, 1 black
        ev = h.cp_after.values * (1 if loser == 0 else -1)  # the score from the loser's side
        sides = h.side.values
        best_after = np.maximum.accumulate(ev[::-1])[::-1]  # the loser's best score from each ply on
        lost = None
        for i in range(len(ev)):
            if ev[i] <= -500 and best_after[i] <= -300:
                lost = i
                break
        after = int((sides[lost + 1:] == loser).sum()) if lost is not None else None
        one_move = None if lost is None else bool((ev[lost - 1] if lost > 0 else 0) >= -150)
        # How the game ended, when we know it. A last score of +-1000 alone isn't enough: Stockfish
        # also gives that when it sees a forced mate, and the loser may resign or flag first.
        mate = (gm.at[site, "ending"] == "checkmate" if "ending" in gm
                else abs(int(h.cp_after.values[-1])) == 1000)
        rows.append({"site": site, "tc": h.tc.iat[0], "gband": int(gm.at[site, "gband"]), "loser": loser,
                     "lost_ply": lost, "after": after, "one_move": one_move, "mate": mate, "plies": len(ev),
                     "final_loser_cp": int(ev[-1]), "ending": gm.at[site, "ending"] if "ending" in gm else None})
    po = pd.DataFrame(rows)
    summary = []
    for (tc, b), h in po[po.tc == "180+0"].groupby(["tc", "gband"]):
        lost = h.dropna(subset=["after"])
        timeouts = h[h.ending == "timeout"]
        never = h[h.after.isna()]  # decisive games where the loser was never lost for good
        summary.append({"tc": tc, "band": int(b), "decisive": int(len(h)), "lost_games": int(len(lost)),
                        "never_lost_timeouts": int((never.ending == "timeout").sum()),
                        "median_after": float(lost.after.median()), "mate_share": round(float(h.mate.mean()), 4),
                        "mate_share_lost": round(float(lost.mate.mean()), 4),  # among games lost for good
                        # the move where lost games were lost for good: the median and the middle half
                        "lost_move_median": float((lost.lost_ply // 2 + 1).median()),
                        "lost_move_p25": float((lost.lost_ply // 2 + 1).quantile(0.25)),
                        "lost_move_p75": float((lost.lost_ply // 2 + 1).quantile(0.75)),
                        "one_move_share": round(float(lost.one_move.astype(bool).mean()), 4),
                        "timeouts": int(len(timeouts)),
                        "timeout_ahead_share": round(float((timeouts.final_loser_cp >= 150).mean()), 4) if len(timeouts) else None})
    return po, summary


def ahead_then_lost(mv, gm):
    """Three-minute games in the engine sample: for every player who was 5 or more pawns ahead
    after some move, did they still lose? One row per rating group: how many players got that
    far ahead, the share of them who lost or drew, and how the losses split between running out
    of time and losing on the board (checkmate or resignation)."""
    gm = gm.set_index("site")
    rows = []
    for site, h in mv[mv.tc == "180+0"].groupby("site"):
        cp = h.sort_values(["moveno", "side"]).cp_after.values  # engine score from White's side
        white_score = gm.at[site, "score"]                      # 1 White won, 0 Black won, 0.5 draw
        for sign, result in ((1, white_score), (-1, 1 - white_score)):  # White, then Black
            if (cp * sign >= 500).any():
                rows.append({"band": int(gm.at[site, "gband"]), "result": result, "ending": gm.at[site, "ending"]})
    r = pd.DataFrame(rows)
    lost = lambda x: x.result == 0
    return [{"band": int(b), "players": int(len(x)), "lost_share": round(float(lost(x).mean()), 4),
             "lost_time_share": round(float((lost(x) & (x.ending == "timeout")).mean()), 4),
             "lost_board_share": round(float((lost(x) & (x.ending != "timeout")).mean()), 4),
             "drew_share": round(float((x.result == 0.5).mean()), 4)} for b, x in r.groupby("band")]


def _gives_mate(board, move):
    board.push(move)
    mate = board.is_checkmate()
    board.pop()
    return mate


def first_mate_chances(g):
    """Replay one game and find each player's first chance at a mate in one: a position where
    the player to move had a move that checkmates. Returns one row per player who got such a
    chance: their side (0 White, 1 Black), whether they played a mating move, and the seconds on
    their clock before that move. Only the first chance counts, so a player who misses the same
    mate several moves running counts once. A game whose moves can't be read gives no rows."""
    board, rows = chess.Board(), {}
    for i, san in enumerate(g["sans"]):
        side = i % 2
        try:
            move = board.parse_san(san.rstrip("?!"))
        except ValueError:
            return []
        if side not in rows:
            # only a move that gives check can mate, so test those first
            mates = [m for m in board.legal_moves if board.gives_check(m) and _gives_mate(board, m)]
            if mates:
                clock = g["clocks"][i - 2] if i >= 2 else g["base"]  # their clock after their last move
                rows[side] = {"side": side, "played": move in mates, "clock": clock}
                if len(rows) == 2:
                    break
        board.push(move)
    return list(rows.values())


def mate_in_one(samples):
    """Three-minute games between players within 150 points, from the move sample (no engine
    needed: python-chess finds the mates). Returns one row per player's first chance at a mate in
    one (with the game id, for repeat_players.py) and, per rating group, how many players got a
    chance, the share who missed it, the same share counting only chances with 10 or more seconds
    on the clock, and the share of players who missed it and went on to lose the game. Takes
    about two minutes on 8 cores."""
    games = [g for g in samples.values()
             if g["tc"] == "180+0" and abs(g["welo"] - g["belo"]) <= MATCHED_GAP]
    with Pool(8) as pool:
        found = pool.map(first_mate_chances, games, chunksize=200)
    rows = []
    for g, chances in zip(games, found):
        for c in chances:
            own_score = g["score"] if c["side"] == 0 else 1 - g["score"]
            rows.append({"site": g["site"], "band": band((g["welo"] + g["belo"]) // 2), "side": c["side"],
                         "missed": not c["played"], "clock": c["clock"], "lost": own_score == 0})
    r = pd.DataFrame(rows)
    summary = []
    for b, x in r.groupby("band"):
        x10 = x[x.clock >= 10]
        summary.append({"band": int(b), "n": int(len(x)), "missed_share": round(float(x.missed.mean()), 4),
                        "n_10s": int(len(x10)), "missed_share_10s": round(float(x10.missed.mean()), 4),
                        "missed_lost_share": round(float(x[x.missed].lost.mean()), 4)})
    return r, summary


def loser_last_clock(g, loser):
    """Seconds on the loser's clock after their last move (side 0 = white)."""
    if g is None:
        return -1
    own = [c for i, c in enumerate(g["clocks"]) if i % 2 == loser]
    return own[-1] if own else -1


def anecdote(po, mv, samples, band_, kind):
    """A typical three-minute game for the lede: the one whose 'moves played after the game was
    lost' is closest to its rating group's median."""
    h = po[(po.tc == "180+0") & (po.gband == band_)].dropna(subset=["after"])
    med = h.after.median()
    if kind == "mate":
        h = h[h.mate & (h.plies.between(40, 110))]
    else:  # resigned: no mate, loser still had 20+ seconds, and 1.5 to 7 pawns down
        h = h[~h.mate & h.final_loser_cp.between(-700, -150) & h.plies.between(40, 110)]
        h = h[[loser_last_clock(samples.get(s), l) >= 20 for s, l in zip(h.site, h.loser)]]
    h = h.assign(gap=(h.after - med).abs()).sort_values(["gap", "site"])
    site = h.site.iat[0]
    g = samples[site]
    board, plies = chess.Board(), []
    cps = mv[mv.site == site].sort_values(["moveno", "side"]).cp_after.tolist()
    for i, san in enumerate(g["sans"]):
        move = board.parse_san(san.rstrip("?!"))
        uci = move.uci()
        board.push(move)
        plies.append({"san": san.rstrip("?!"), "uci": uci, "cp": int(cps[i]), "clock": g["clocks"][i],
                      "fen": board.fen()})
    row = h.iloc[0]
    return {"band": band_, "date": g["_date"], "tc": g["tc"], "score": g["score"],
            "ending": "checkmate" if row.mate else "resigned", "loser": "white" if row.loser == 0 else "black",
            "lost_ply": int(row.lost_ply), "after": int(row.after), "band_median_after": float(med),
            "plies": plies, "_site": site}


def add_repeat_margins(endings, early, played, mate1, rep):
    """Attach the margins of error that allow for players who appear in many games, worked out by
    repeat_players.py from the raw files (which have the player names), to the endings, quick-mate
    and missed-mate rows as "moe". Fails if that file was made from different games than these rows.
    Returns the widest endings margin and the most the one-move margins in the engine sample
    change when repeat players are allowed for."""
    def same(a, b, what):
        assert a == b or (isinstance(a, float) and abs(a - b) < 1e-4), f"repeat_margins.json is stale: {what} {a} vs {b}"
    by_cell = {(r["tc"], r["band"]): r for r in rep["endings"]}
    assert len(by_cell) == len(endings), "repeat_margins.json is stale: different endings cells"
    for row in endings:
        r = by_cell[(row["tc"], row["band"])]
        same(row["n"], r["n"], (row["tc"], row["band"], "n"))
        for k in ENDINGS:
            same(row[k], r[k]["p"], (row["tc"], row["band"], k))
        row["moe"] = {k: r[k]["clustered"] for k in ENDINGS}
    by_band = {r["band"]: r for r in rep["early"]}
    for row in early:
        r = by_band[row["band"]]
        same(row["n"], r["n"], ("early", row["band"], "n"))
        same(row["share"], r["p"], ("early", row["band"], "share"))
        row["moe"] = r["clustered"]
    one = {r["band"]: r for r in rep["one_move"]}
    change = 0.0
    for row in played:
        r = one[row["band"]]
        same(row["lost_games"], r["n"], ("one move", row["band"], "n"))
        same(row["one_move_share"], r["p"], ("one move", row["band"], "share"))
        change = max(change, abs(r["clustered"] - r["simple"]))
    by_band = {r["band"]: r for r in rep["mate_in_one"]}
    assert len(by_band) == len(mate1), "repeat_margins.json is stale: different missed-mate groups"
    for row in mate1:
        r = by_band[row["band"]]
        same(row["n"], r["n"], ("mate in one", row["band"], "n"))
        same(row["missed_share"], r["p"], ("mate in one", row["band"], "share"))
        row["moe"] = r["clustered"]
    widest = max(row["moe"][k] for row in endings for k in ENDINGS)
    return widest, change


def main():
    sf_dir, out = sys.argv[1:3]
    dirs = sys.argv[3:]
    df = read_games(dirs)
    m = df[(df.welo - df.belo).abs() <= MATCHED_GAP]  # evenly matched games
    agg = merge_aggs(dirs)
    samples = load_samples(dirs)
    sf_moves = pd.read_csv(f"{sf_dir}/moves.csv.gz")
    sf_games = pd.read_csv(f"{sf_dir}/games.csv.gz")
    sf_games["ending"] = sf_games.site.map(df.drop_duplicates("site").set_index("site").ending)  # how each sampled game ended
    po, played = played_on(sf_moves, sf_games)
    stories = [anecdote(po, sf_moves, samples, 600, "mate"), anecdote(po, sf_moves, samples, 2400, "resign")]
    endings = endings_tc(m)
    in_tcs = m[m.tc.isin(TCS)]  # the evenly matched 1-, 3- and 10-minute games the endings chart uses
    # the engine sample only takes games of 10+ plies: how many three-minute games that leaves out
    g3 = m[(m.tc == "180+0") & (m.ending != "other")]
    short = {str(b): round(float((g3[g3.gband == b].plies < 10).mean()), 4) for b in (600, 2400)}
    short_600 = g3[(g3.gband == 600) & (g3.plies < 10)]
    short["600_resigned"] = round(float((short_600.ending == "resignation").mean()), 4)  # of those short games
    per_cell = sf_games.groupby(["tc", "gband"]).size()
    per_cell_3 = per_cell.loc["180+0"]
    early = early_mates(m)
    _, mate1 = mate_in_one(samples)
    # margins that allow for repeat players (python3 -I pipeline/repeat_players.py, run first)
    rep_path = os.path.join(os.path.dirname(sf_dir.rstrip("/")) or ".", "repeat_margins.json")
    assert os.path.exists(rep_path), f"{rep_path} is missing: run pipeline/repeat_players.py first"
    with open(rep_path) as f:
        widest, sf_moe_change = add_repeat_margins(endings, early, played, mate1, json.load(f))
    quick = quick_mates(agg)
    # the full-data count of quick mates under 800 must match the count behind the bar chart
    assert quick["quick_mates"] == next(r["count"] for r in early if r["band"] == 600), (quick["quick_mates"], early)
    data = {
        "meta": {"n_games": int(len(df)), "n_matched": int(len(m)), "dates": sorted(df.date.unique().tolist()),
                 "n_other_ending": int((df.ending == "other").sum()),  # abandoned or rules infraction
                 "n_endings": int((in_tcs.ending != "other").sum()), "n_endings_other": int((in_tcs.ending == "other").sum()),
                 "sf_games": int(len(sf_games)), "sf_games_3min": int((sf_games.tc == "180+0").sum()),
                 "sf_cell_min": int(per_cell.min()), "sf_cell_max": int(per_cell.max()),
                 "sf_cell_3min_min": int(per_cell_3.min()), "sf_cell_3min_max": int(per_cell_3.max()),
                 "short_share": short,
                 "endings_min_n": int(min(r["n"] for r in endings)), "endings_max_halfwidth": round(widest, 4),
                 "sf_moe_change_max": round(sf_moe_change, 4)},
        "endings_tc": endings,
        "by_day": by_day(m),
        "clock": clock(agg),
        "reach_30": reach_30(agg),
        "played_on": played,
        "ahead_then_lost": ahead_then_lost(sf_moves, sf_games),
        "early_mates": early,
        "quick_mate": quick,
        "mate_in_one": mate1,
        "stories": [{k: v for k, v in s.items() if not k.startswith("_")} for s in stories],
    }
    with open(out + ".tmp", "w") as f:  # write then rename, so a failure never leaves a broken file
        json.dump(data, f, separators=(",", ":"))
    os.replace(out + ".tmp", out)
    # game ids of the two story games stay out of the public JSON (they identify players)
    with open(os.path.join(os.path.dirname(sf_dir.rstrip("/")) or ".", "story_games.txt"), "w") as f:
        f.write("\n".join(s["_site"] for s in stories) + "\n")
    print(f"wrote {out} ({os.path.getsize(out) / 1e3:.0f} KB): {len(df):,} games, {len(sf_games):,} Stockfish games")


if __name__ == "__main__":
    main()
