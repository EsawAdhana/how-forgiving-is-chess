"""Run our own Stockfish over a stratified random sample of games.

Why: Lichess only ships engine evals for games someone asked to have analyzed
(~6-10%), which leans toward messy or interesting games. The parser copies out a
uniform ~3% sample of clocked games (sampleNN.jsonl.gz); here we pick an equal
number of evenly matched games per (time control, rating band) and evaluate
every position ourselves.

Usage: python3 -I sf_sample.py <out_dir> <parsed_dir> [<parsed_dir> ...]
Env:   SF_TCS (default 60+0,180+0,600+0), SF_TOP_BAND (default 2400), SF_PER_CELL (default 400), SF_NODES (default 10000), SF_WORKERS (default 9),
       SF_CELL_TOTAL (default 0, off: when set, every cell gets this many games in all, analyzed ones included),
       SF_VALIDATE (default 300 games that also have Lichess evals)
Rerunning into the same out_dir reuses games already evaluated there.

Outputs in out_dir:
  moves.csv.gz     one row per move: tc, band, moveno, clock, eval before/after, drop
  games.csv.gz     one row per game: tc, game band, result, eval after move 20
  validate.csv.gz  per-move drops in win chance from Lichess's evals vs ours, same games
                   (a check that our engine agrees with Lichess's; the article doesn't read it)
"""
import csv, glob, gzip, json, math, os, random, sys, time
from collections import defaultdict
from multiprocessing import Pool

import chess
import chess.engine

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parse_games import band, win_chance, MATCHED_GAP  # noqa: E402

TCS = tuple(os.environ.get("SF_TCS", "60+0,180+0,600+0").split(","))
TOP_BAND = int(os.environ.get("SF_TOP_BAND", 2400))  # 2200 merges 2200-2399 and 2400+ into one group
PER_CELL = int(os.environ.get("SF_PER_CELL", 400))
CELL_TOTAL = int(os.environ.get("SF_CELL_TOTAL", 0))  # same total per cell; 0 means use PER_CELL
NODES = int(os.environ.get("SF_NODES", 10000))
WORKERS = int(os.environ.get("SF_WORKERS", 9))
VALIDATE = int(os.environ.get("SF_VALIDATE", 300))

_engine = None


def _init():
    global _engine
    _engine = chess.engine.SimpleEngine.popen_uci("stockfish")
    _engine.configure({"Threads": 1, "Hash": 16})


def evaluate(g):
    """Return centipawn evals (White's view, mate = +-1000) after each ply."""
    board, out = chess.Board(), []
    for san in g["sans"]:
        try:
            board.push_san(san.rstrip("?!"))  # analyzed games carry ?? / ?! marks
        except ValueError:
            return None
        if board.is_checkmate():
            out.append(1000 if board.turn == chess.BLACK else -1000)
            continue
        if board.is_game_over():
            out.append(0)
            continue
        info = _engine.analyse(board, chess.engine.Limit(nodes=NODES))
        out.append(info["score"].white().score(mate_score=1000))
    return g, out


def drops(evals):
    """Win-chance lost by the mover on each ply (ply 0 uses the start position, ~+0.2).
    A ply whose eval, or the eval before it, is missing gets None."""
    prev, res = 20, []
    for i, cp in enumerate(evals):
        if cp is None or prev is None:
            res.append(None)
        else:
            d = win_chance(prev) - win_chance(cp)
            res.append(d if i % 2 == 0 else -d)
        prev = cp
    return res


def load(dirs):
    games = []
    for d in dirs:
        for p in sorted(glob.glob(os.path.join(d, "sample*.jsonl.gz"))):
            with gzip.open(p, "rt") as f:
                # only the time controls being scored, so the other sampled games don't fill memory
                games.extend(g for g in map(json.loads, f) if g["tc"] in TCS)
    return games


def pick(games, rng, done=frozenset()):
    """Equal-sized random picks per (time control, game band). Games already evaluated
    in an earlier run go first: they were themselves a uniform random pick from a subset
    of this pool, so keeping them and topping up at random is still a uniform sample."""
    cells = defaultdict(lambda: ([], []))  # (games nobody analyzed, games Lichess analyzed)
    for g in games:
        if g["tc"] in TCS and abs(g["welo"] - g["belo"]) <= MATCHED_GAP:
            cells[(g["tc"], min(TOP_BAND, band((g["welo"] + g["belo"]) // 2)))][g["evals"] is not None].append(g)
    chosen = []
    for key in sorted(cells):
        plain, analyzed = cells[key]
        for c in (plain, analyzed):
            rng.shuffle(c)
            c.sort(key=lambda g: g["site"] not in done)  # stable: done games first, rest stays shuffled
        # Analyzed games are part of the population too. Add them in proportion to their share
        # of this cell's pool, so the combined pick is self-weighting (no weights needed later).
        q = len(analyzed) / max(1, len(plain) + len(analyzed))
        if CELL_TOTAL:
            # the same number of games in every cell (the whole pool if it's smaller than that)
            n_an = min(len(analyzed), round(min(CELL_TOTAL, len(plain) + len(analyzed)) * q))
            take = plain[:CELL_TOTAL - n_an]
        else:
            take = plain[:PER_CELL]
            n_an = min(len(analyzed), round(len(take) * q / (1 - q))) if q < 1 else len(analyzed)
        chosen.extend(take + analyzed[:n_an])
        print(f"  cell {key}: {len(take)} of {len(plain)} unanalyzed + {n_an} of {len(analyzed)} analyzed "
              f"({q:.1%} of pool)", flush=True)
    analyzed = [g for g in games if g["evals"] is not None and g["tc"] in TCS]
    rng.shuffle(analyzed)
    analyzed.sort(key=lambda g: g["site"] not in done)
    return chosen, analyzed[:VALIDATE]


def read_done(out):
    """Rows from an earlier run in out_dir, keyed by game id, so they are not recomputed."""
    old = {}
    for name in ("moves", "games", "validate"):
        path = os.path.join(out, f"{name}.csv.gz")
        rows = defaultdict(list)
        header = None
        if os.path.exists(path):
            with gzip.open(path, "rt", newline="") as f:
                r = csv.reader(f)
                header = next(r, None)
                for row in r:
                    rows[row[0]].append(row)
        old[name] = (header, rows)
    return old


def main():
    out, dirs = sys.argv[1], sys.argv[2:]
    os.makedirs(out, exist_ok=True)
    rng = random.Random(448)
    games = load(dirs)
    print(f"{len(games):,} sampled games on disk", flush=True)
    old = read_done(out)
    done_main = set(old["games"][1])
    done_check = set(old["validate"][1])
    chosen, check = pick(games, rng, frozenset(done_main | done_check))
    work = ([dict(g, _role="main") for g in chosen if g["site"] not in done_main] +
            [dict(g, _role="check") for g in check if g["site"] not in done_check])
    reused = len(chosen) + len(check) - len(work)
    print(f"{len(chosen):,} games + {len(check)} validation games; reusing {reused:,}, "
          f"evaluating {len(work):,} at {NODES:,} nodes on {WORKERS} workers", flush=True)

    t0 = time.time()
    tmp = {n: os.path.join(out, f"{n}.csv.gz.tmp") for n in ("moves", "games", "validate")}
    mf, gf, vf = (gzip.open(tmp[n], "wt", newline="") for n in ("moves", "games", "validate"))
    mw, gw, vw = csv.writer(mf), csv.writer(gf), csv.writer(vf)
    heads = {"moves": ["site", "tc", "base", "inc", "gband", "pband", "side", "moveno", "clock_before",
                       "cp_before", "cp_after", "drop"],
             "games": ["site", "tc", "gband", "welo", "belo", "score", "plies", "cp_ply40"],
             "validate": ["site", "tc", "pband", "moveno", "ours_drop", "lichess_drop"]}
    mw.writerow(heads["moves"]); gw.writerow(heads["games"]); vw.writerow(heads["validate"])
    # carry over earlier rows for games that are still in the sample
    keep_main = {g["site"] for g in chosen} & done_main
    keep_check = {g["site"] for g in check} & done_check
    for name, w, keep in (("moves", mw, keep_main), ("games", gw, keep_main), ("validate", vw, keep_check)):
        header, rows = old[name]
        assert header in (None, heads[name]), f"{name}: column layout changed"
        for site in keep:
            w.writerows(rows.get(site, []))
    done = 0
    with Pool(WORKERS, initializer=_init) as pool:
        for res in pool.imap_unordered(evaluate, work, chunksize=2):
            done += 1
            if done % 250 == 0:
                rate = done / (time.time() - t0)
                print(f"  {done:,}/{len(work):,} games, {rate:.1f}/s, "
                      f"~{(len(work) - done) / rate / 60:.0f} min left", flush=True)
            if res is None:
                continue
            g, ev = res
            d = drops(ev)
            gb = band((g["welo"] + g["belo"]) // 2)
            if g["_role"] == "check":
                ld = drops(g["evals"])
                for i in range(min(len(ev), len(ld))):
                    if ld[i] is None:
                        continue
                    elo = g["welo"] if i % 2 == 0 else g["belo"]
                    vw.writerow([g["site"], g["tc"], band(elo), i // 2 + 1,
                                 round(d[i], 4), round(ld[i], 4)])
                continue
            last = [g["base"], g["base"]]
            prev = 20
            for i, cp in enumerate(ev):
                side = i % 2
                elo = g["welo"] if side == 0 else g["belo"]
                mw.writerow([g["site"], g["tc"], g["base"], g["inc"], gb, band(elo), side,
                             i // 2 + 1, last[side], prev, cp, round(d[i], 4)])
                last[side] = g["clocks"][i]
                prev = cp
            gw.writerow([g["site"], g["tc"], gb, g["welo"], g["belo"], g["score"], len(ev),
                         ev[39] if len(ev) > 40 else ""])
    for f in (mf, gf, vf):
        f.close()
    for n, path in tmp.items():
        os.replace(path, os.path.join(out, f"{n}.csv.gz"))
    print(f"done in {(time.time() - t0) / 60:.1f} min", flush=True)


if __name__ == "__main__":
    main()
