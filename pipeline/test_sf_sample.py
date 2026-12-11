"""Checks for sf_sample.py's bookkeeping. Run: ../.venv/bin/python -I test_sf_sample.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sf_sample as sf


def test_drops_sign_and_missing():
    # White blunders on ply 2 (+0.3 -> -3.0); Black's reply keeps it; last eval missing
    d = sf.drops([30, 25, -300, -310, None])
    assert abs(d[0]) < 0.02 and d[1] < 0 and d[2] > 0.3 and abs(d[3]) < 0.02, d
    assert d[4] is None


def test_evaluate_scores_mate_and_bad_san():
    sf._init()
    try:
        g, ev = sf.evaluate({"sans": ["f3", "e5", "g4", "Qh4#"]})
        assert ev[-1] == -1000 and len(ev) == 4, ev  # Black mates
        assert sf.evaluate({"sans": ["e4", "Ke7", "Qxz9"]}) is None
        # Lichess-analyzed games annotate moves; those must still evaluate
        g, ev = sf.evaluate({"sans": ["e4", "e5", "Qh5", "Ke7??", "Qxe5#"]})
        assert len(ev) == 5 and ev[-1] == 1000, ev
    finally:
        sf._engine.quit()


def test_pick_keeps_done_games_and_tops_up_at_random():
    import random
    games = [{"site": f"s{i}", "tc": "180+0", "evals": None, "welo": 1500, "belo": 1500}
             for i in range(50)]
    done = frozenset({"s3", "s7", "s40"})
    old = sf.PER_CELL
    sf.PER_CELL = 10
    try:
        chosen, _ = sf.pick(list(games), random.Random(1), done)
        again, _ = sf.pick(list(games), random.Random(1), done)
    finally:
        sf.PER_CELL = old
    sites = [g["site"] for g in chosen]
    assert len(sites) == 10 and done <= set(sites), sites   # every earlier game is kept
    assert sites == [g["site"] for g in again]               # deterministic
    assert len(set(sites) - done) == 7


def test_pick_includes_analyzed_games_in_proportion():
    import random
    plain = [{"site": f"p{i}", "tc": "180+0", "evals": None, "welo": 2450, "belo": 2450} for i in range(60)]
    an = [{"site": f"a{i}", "tc": "180+0", "evals": [10, 20], "welo": 2450, "belo": 2450} for i in range(40)]
    old = sf.PER_CELL
    sf.PER_CELL = 30
    try:
        chosen, _ = sf.pick(plain + an, random.Random(2))
    finally:
        sf.PER_CELL = old
    n_an = sum(g["evals"] is not None for g in chosen)
    assert len(chosen) - n_an == 30 and n_an == 20, (len(chosen), n_an)  # 40% of the pick, like the pool


def test_pick_equal_totals_per_cell():
    import random
    def cell(elo, n_plain, n_an):
        return ([{"site": f"p{elo}-{i}", "tc": "180+0", "evals": None, "welo": elo, "belo": elo} for i in range(n_plain)] +
                [{"site": f"a{elo}-{i}", "tc": "180+0", "evals": [1, 2], "welo": elo, "belo": elo} for i in range(n_an)])
    # a mostly unanalyzed cell, a mostly analyzed cell, and a cell smaller than the target
    games = cell(700, 64, 16) + cell(2500, 12, 28) + cell(1500, 15, 5)
    done = frozenset({"p700-3", "a2500-0"})
    old = sf.CELL_TOTAL
    sf.CELL_TOTAL = 30
    try:
        chosen, _ = sf.pick(games, random.Random(3), done)
    finally:
        sf.CELL_TOTAL = old
    by = {}
    for g in chosen:
        key = (g["welo"], g["evals"] is not None)
        by[key] = by.get(key, 0) + 1
    assert by[(700, False)] + by[(700, True)] == 30 and by[(700, True)] == 6, by     # 20% analyzed, like its pool
    assert by[(2500, False)] + by[(2500, True)] == 30 and by[(2500, True)] == 21, by  # 70% analyzed
    assert by[(1500, False)] == 15 and by[(1500, True)] == 5, by                       # the whole small cell
    assert done <= {g["site"] for g in chosen}                                         # earlier games are kept


def test_read_done_round_trip(tmp_path=None):
    import csv, gzip, tempfile
    d = tempfile.mkdtemp()
    with gzip.open(os.path.join(d, "games.csv.gz"), "wt", newline="") as f:
        w = csv.writer(f); w.writerow(["site", "tc"]); w.writerow(["a", "180+0"]); w.writerow(["b", "60+0"])
    old = sf.read_done(d)
    assert set(old["games"][1]) == {"a", "b"} and old["moves"][0] is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
