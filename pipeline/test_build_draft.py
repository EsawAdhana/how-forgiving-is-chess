"""Tests for the statistics helpers in build_draft.py. Run: python3 -I pipeline/test_build_draft.py"""
import os, sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_draft import share, mean, clustered, verdict, group, is_close, win01, reply_kind, loser_peak, lead_results, best_score  # noqa: E402


def test_share_margin():
    s = share(50, 100)
    assert s["p"] == 0.5 and abs(s["moe"] - 0.098) < 1e-3, s
    assert share(0, 0)["moe"] is None  # an empty group doesn't crash


def test_mean_margin():
    m = mean([0, 1] * 50)
    assert m["p"] == 0.5 and abs(m["moe"] - 1.96 * np.std([0, 1] * 50, ddof=1) / 10) < 1e-4, m


def test_clustered_wider_when_games_differ():
    # 100 games of 10 moves: half the games blunder on every move, half never do. The share is
    # 50% either way, but per-game clustering must give a much wider margin than counting moves.
    df = pd.DataFrame({"site": np.repeat(range(100), 10), "blunder": np.repeat([True, False] * 50, 10)})
    c = clustered(df, "blunder", "site")
    naive = share(500, 1000)["moe"]
    assert c["p"] == 0.5 and c["games"] == 100 and c["moe"] > 2.5 * naive, (c, naive)


def test_clustered_matches_simple_when_moves_independent():
    df = pd.DataFrame({"site": range(1000), "blunder": [True] * 300 + [False] * 700})  # one move per game
    assert abs(clustered(df, "blunder", "site")["moe"] - share(300, 1000)["moe"]) < 1e-3


def test_verdict_overlap_rule():
    rows = [{"group": 600, "p": 0.50, "moe": 0.02}, {"group": 800, "p": 0.53, "moe": 0.02},
            {"group": 1000, "p": 0.56, "moe": 0.02}]
    v = verdict(rows)
    assert not v["no_difference"] and v["apart"] == 1 and v["pairs"] == 3, v  # only 600 vs 1000
    touching = [{"group": 600, "p": 0.50, "moe": 0.02}, {"group": 800, "p": 0.54, "moe": 0.02}]
    assert verdict(touching)["no_difference"]  # ranges that just touch still overlap


def test_top_group_merged():
    assert group(2250) == 2200 and group(2650) == 2200 and group(799) == 600 and group(1999) == 1800


def test_close_moves():
    # the edges count, mate scores (stored as huge numbers) and anything past 1.5 pawns don't, and
    # it's the same for White (side 0) and Black (side 1)
    mv = pd.DataFrame({"cp_before": [0, 150, -150, 151, -151, 9993, -9993, 40],
                       "side":      [0, 0,   1,    0,   1,    0,    1,     1]})
    assert is_close(mv).tolist() == [True, True, True, False, False, False, False, True]


def test_win_chance():
    # even is 50%, the curve is symmetric, and mate scores (+-1000 here, or anything bigger) are
    # capped at about 98% instead of reaching 100%
    assert abs(win01(0) - 0.5) < 1e-12
    assert abs(win01(300) + win01(-300) - 1) < 1e-12
    assert abs(win01(1000) - win01(99999)) < 1e-12 and 0.97 < win01(1000) < 0.99
    # Lichess's numbers: +100 cp is about 59%, +300 is about 75%
    assert abs(win01(100) - 0.591) < 0.002 and abs(win01(300) - 0.752) < 0.002


def test_reply_kind_edges():
    # drops are on Lichess's -1 to 1 scale: 0.3 is a blunder (15 points), 0.1 a slip (5 points).
    # The edges belong to the bigger kind, and a reply that gained (a negative drop) kept it.
    assert [reply_kind(x) for x in (0.3, 0.2999, 0.1, 0.0999, 0, -0.5, 1.9)] == \
        ["back", "some", "some", "kept", "kept", "kept", "back"]


def test_loser_peak_side():
    # White moves on even plies, Black on odd ones. White peaks at +500 (about 86%) after its own
    # move, and Black gets a mate score (-1000, about 98%) after its own move. The loser's side picks
    # which one counts, so a mate for Black counts as Black having it won.
    cps, sides = [20, -100, 500, -1000, 300], [0, 1, 0, 1, 0]
    assert abs(loser_peak(cps, sides, 0) - win01(500)) < 1e-12
    assert abs(loser_peak(cps, sides, 1) - (1 - win01(-1000))) < 1e-12
    assert loser_peak(cps, sides, 1) >= 0.9 and loser_peak(cps, sides, 0) < 0.9


def test_loser_peak_ignores_the_moment_after_a_blunder():
    # The lede's first game in miniature: White blunders (ply 2, -1000 for White, so Black at 98%),
    # then Black blunders right back (ply 3, +1000) and loses. Black never had it won after its own
    # move, so the article's rule says no, and only the looser check says yes.
    cps, sides = [20, -30, -1000, 1000], [0, 1, 0, 1]
    assert loser_peak(cps, sides, 1) < 0.9
    assert loser_peak(cps, sides, 1, own_moves=False) >= 0.9
    # a loser with no moves of their own has a peak of 0
    assert loser_peak([20], [0], 1) == 0.0


def test_lead_results():
    # White got 3.2 pawns ahead after its own move and lost (score 0), and Black got a mate score
    # after its own move and won. White counts at 1 to 3 pawns as a loss, and Black counts at every
    # lead (a mate is every lead) as a win.
    rows = lead_results([50, 100, 320, -1000], [0, 1, 0, 1], 0)
    assert [r for r in rows if r[1] == 0] == [(1, 0), (2, 0), (3, 0)]
    assert [t for t, res in rows if res == 1] == list(range(1, 10))
    # exactly 300 cp reaches 3 pawns, 299 doesn't, and a draw gives 0.5 to both sides
    assert lead_results([299], [0], 0.5) == [(1, 0.5), (2, 0.5)]
    assert lead_results([300], [0], 0.5) == [(1, 0.5), (2, 0.5), (3, 0.5)]
    # a game where nobody got a pawn ahead gives no rows at all
    assert lead_results([20, -40, 60], [0, 1, 0], 1) == []
    # Black hangs a queen (ply 1, +900 for White) and White misses it (ply 2, back to +50). White
    # was never a queen ahead after its own move, so it reaches no lead; the looser check says 9.
    assert lead_results([30, 900, 50], [0, 1, 0], 1) == []
    assert max(t for t, res in lead_results([30, 900, 50], [0, 1, 0], 1, own_moves=False)) == 9


def test_best_score():
    # White's moves are the even plies. Black hangs a queen on ply 1 (+900 for White), White
    # misses it on ply 2 (back to +50). After White's own moves, White's best is only +50.
    cps, sides = [30, 900, 50, -20], [0, 1, 0, 1]
    assert best_score(cps, sides, 0) == 50
    assert best_score(cps, sides, 0, own_moves=False) == 900
    # Black's best after its own moves, from Black's side: -900 and +20, so +20
    assert best_score(cps, sides, 1) == 20
    # a side that never moved has no best
    assert best_score([30], [0], 1) is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
