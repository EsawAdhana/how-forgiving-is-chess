"""Inputs meant to break parse_games.py. Run: python3 -I test_parse_games.py"""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parse_games as pg


def game(event, white_elo, black_elo, tc, term, result, moves, white_title=None):
    h = [f'[Event "{event}"]', '[Site "https://lichess.org/x"]', f'[Result "{result}"]',
         f'[WhiteElo "{white_elo}"]', f'[BlackElo "{black_elo}"]',
         f'[TimeControl "{tc}"]', f'[Termination "{term}"]',
         '[Opening "Sicilian Defense: Old Sicilian"]', '[ECO "B30"]', '[UTCTime "11:32:01"]']
    if white_title:
        h.append(f'[WhiteTitle "{white_title}"]')
    return "\n".join(h) + "\n\n" + moves + "\n\n"


# The sample game from database.lichess.org (first 6 plies), Black wins on time.
SAMPLE = game("Rated Blitz game", 2100, 2000, "300+0", "Time forfeit", "0-1",
              "1. e4 { [%eval 0.17] [%clk 0:05:00] } 1... c5 { [%eval 0.19] [%clk 0:05:00] } "
              "2. Nf3 { [%eval 0.25] [%clk 0:04:50] } 2... Nc6 { [%eval 0.33] [%clk 0:04:58] } "
              "3. Bc4?? { [%eval -3.15] [%clk 0:04:40] } 3... e6 { [%eval #-4] [%clk 0:04:55] } 0-1")
MATE = game("Rated Bullet game", 1200, 1250, "60+0", "Normal", "1-0",
            "1. e4 { [%clk 0:01:00] } 1... f6 { [%clk 0:01:00] } 2. d4 { [%clk 0:00:59] } "
            "2... g5 { [%clk 0:00:59] } 3. Qh5# { [%clk 0:00:58] } 1-0")
DRAW = game("Rated Rapid game", 1800, 1790, "600+5", "Normal", "1/2-1/2",
            "1. d4 { [%clk 0:10:00] } 1... d5 { [%clk 0:10:00] } 1/2-1/2")
RESIGN_NOCLK = game("Rated Classical game", 1500, 1500, "1800+0", "Normal", "1-0",
                    "1. e4 e5 2. Qh5 Nc6 1-0")
BOT = game("Rated Blitz game", 2500, 2400, "180+0", "Normal", "1-0",
           "1. e4 { [%clk 0:03:00] } 1-0", white_title="BOT")
CORR = game("Rated Correspondence game", 1500, 1500, "-", "Normal", "1-0", "1. e4 e5 1-0")
TRUNCATED = game("Rated Blitz game", 1500, 1500, "180+0", "Normal", "1-0",
                 "1. e4 { [%clk 0:03:00] } 1... e5 { [%clk 0:0")[:-2]


def run(text, chunks=1):
    with tempfile.NamedTemporaryFile("w", suffix=".pgn", delete=False) as f:
        f.write(text)
        path = f.name
    size = os.path.getsize(path)
    step = size // chunks + 1
    agg, rows = pg.new_agg(), []
    for i in range(chunks):
        for h, mt in pg.iter_games(path, i * step, min(size, (i + 1) * step)):
            r = pg.parse_game(h, mt, agg)
            if r:
                rows.append(r)
    os.unlink(path)
    return rows, agg


def test_endings():
    rows, _ = run(SAMPLE + MATE + DRAW + RESIGN_NOCLK)
    assert [r["ending"] for r in rows] == ["timeout", "checkmate", "draw", "resignation"], rows
    assert rows[0]["family"] == "Sicilian Defense"
    assert rows[0]["plies"] == 6 and rows[1]["plies"] == 5 and rows[3]["plies"] == 4
    assert rows[3]["has_clk"] == 0 and rows[0]["has_eval"] == 1 and rows[1]["has_eval"] == 0


def test_skips_bots_correspondence_and_truncated_tail():
    rows, _ = run(SAMPLE + BOT + CORR + TRUNCATED)
    assert len(rows) == 1, rows


def test_blunder_and_mate_eval():
    _, agg = run(SAMPLE)
    # White's 3.Bc4?? drops 0.25 -> -3.15: one blunder by a 2000-band player
    w = {k: v for k, v in agg["blunder"].items() if k.startswith("Blitz|2000|")}
    assert sum(v[1] for v in w.values()) == 1, w
    # Black's 3...e6 (-3.15 -> mate for Black) is an improvement for Black, not a blunder
    b = {k: v for k, v in agg["blunder"].items() if k.startswith("Blitz|2000|") is False}
    assert sum(v[1] for v in b.values()) == 0, b
    assert pg.parse_eval("#-4") == -1000 and pg.parse_eval("0.17") == 17


def test_every_game_counted_once_across_chunk_splits():
    text = (SAMPLE + MATE + DRAW + RESIGN_NOCLK) * 50
    base, _ = run(text, chunks=1)
    for chunks in (2, 3, 7, 13, 40):
        rows, _ = run(text, chunks=chunks)
        assert len(rows) == len(base) == 200, (chunks, len(rows))


def test_clock_spent():
    _, agg = run(MATE)
    # Both players (1200, 1250) share the 1200 band and each go 60 -> 59 on move 2,
    # so 2s spent across 2 moves; move 1 is never charged
    assert agg["clock"]["60+0|1200|2"][:1] == [2] and agg["clock"]["60+0|1200|2"][2] == 2
    assert agg["clock"]["60+0|1200|3"][2] == 1  # only White plays move 3 (59 -> 58)
    assert agg["clock"]["60+0|1200|1"][2] == 0


def test_berserk_players_left_out_of_clock_sums():
    # White berserked (starts on 0:30 of a 1-minute game); Black didn't. Only Black is counted.
    g = game("Rated Bullet tournament https://lichess.org/tournament/x", 1200, 1250, "60+0", "Normal", "1-0",
             "1. e4 { [%clk 0:00:30] } 1... f6 { [%clk 0:01:00] } 2. d4 { [%clk 0:00:29] } "
             "2... g5 { [%clk 0:00:59] } 3. Qh5# { [%clk 0:00:28] } 1-0")
    _, agg = run(g)
    assert agg["clock"]["60+0|1200|1"][0] == 1 and agg["clock"]["60+0|1200|2"][0] == 1, dict(agg["clock"])
    assert "60+0|1200|3" not in agg["clock"]  # move 3 was White's only
    assert abs(agg["clock"]["60+0|1200|2"][1] - 59 / 60) < 1e-9


def test_clock30_only_counts_players_who_reached_move_30():
    # a 60-ply game (both made 30 moves) and a 59-ply game (Black made only 29)
    def long_game(plies):
        moves = " ".join(f"{'Nf3' if i % 4 == 0 else 'Nc6' if i % 4 == 1 else 'Ng1' if i % 4 == 2 else 'Nb8'} "
                         f"{{ [%clk 0:02:{59 - i // 2:02d}] }}" for i in range(plies))
        return game("Rated Blitz game", 1500, 1500, "180+0", "Normal", "1-0", moves + " 1-0")
    _, agg = run(long_game(60) + long_game(59))
    assert agg["clock30"]["180+0|1400|30"][0] == 3, agg["clock30"]["180+0|1400|30"]  # 2 + White of game 2
    assert agg["clock30"]["180+0|1400|1"][0] == 3                                     # same players at move 1
    assert agg["clock"]["180+0|1400|1"][0] == 4                                       # everyone at move 1
    assert "180+0|1400|31" not in agg["clock30"]


def test_quick_mates_record_square_and_game():
    scholar = game("Rated Blitz game", 700, 720, "180+0", "Normal", "1-0",
                   "1. e4 { [%clk 0:03:00] } 1... e5 { [%clk 0:03:00] } 2. Bc4 { [%clk 0:02:59] } "
                   "2... Nc6 { [%clk 0:02:59] } 3. Qh5 { [%clk 0:02:58] } 3... Nf6?? { [%clk 0:02:57] } "
                   "4. Qxf7# { [%clk 0:02:57] } 1-0")
    _, agg = run(scholar + MATE + SAMPLE)
    assert agg["quick"]["180+0|600|1|f7"] == [1], dict(agg["quick"])
    assert agg["quick"]["60+0|1200|1|h5"] == [1]          # 3.Qh5# in the 1-minute game
    assert len(agg["quick"]) == 2                          # the time-forfeit game isn't a mate
    assert agg["quick_games"]["180+0|600|1|e4 e5 Bc4 Nc6 Qh5 Nf6 Qxf7#"] == [1], dict(agg["quick_games"])
    assert len(agg["quick_games"]) == 1                    # whole games are kept for 3-minute games only


def test_sample_is_deterministic_and_keeps_moves():
    picked = [s for s in (f"g{i:06d}" for i in range(20000)) if pg.in_sample(s)]
    assert 450 < len(picked) < 750, len(picked)  # ~3%
    assert picked == [s for s in (f"g{i:06d}" for i in range(20000)) if pg.in_sample(s)]
    site = picked[0]
    moves = " ".join(f"{i}. e4 {{ [%clk 0:03:00] }} {i}... e5 {{ [%clk 0:03:00] }}" for i in range(1, 7))
    g = game("Rated Blitz game", 1500, 1500, "180+0", "Normal", "1-0", moves + " 1-0")
    g = g.replace("https://lichess.org/x", "https://lichess.org/" + site)
    agg, sample = pg.new_agg(), []
    with tempfile.NamedTemporaryFile("w", suffix=".pgn", delete=False) as f:
        f.write(g)
    for h, mt in pg.iter_games(f.name, 0, os.path.getsize(f.name)):
        pg.parse_game(h, mt, agg, sample)
    os.unlink(f.name)
    assert len(sample) == 1 and len(sample[0]["sans"]) == 12 and sample[0]["evals"] is None
    assert sample[0]["clocks"][0] == 180 and sample[0]["site"] == site


def test_only_date_filter():
    other = SAMPLE.replace('[UTCTime', '[UTCDate "2026.08.02"]\n[UTCTime')
    same = SAMPLE.replace('[UTCTime', '[UTCDate "2026.08.01"]\n[UTCTime')
    pg.ONLY_DATE = "2026.08.01"
    try:
        rows, _ = run(same + other + same)
    finally:
        pg.ONLY_DATE = None
    assert len(rows) == 2 and all(r["date"] == "2026.08.01" for r in rows), rows


def test_rare_cells_sampled_more_and_nested():
    ids = [f"g{i:06d}" for i in range(20000)]
    common = {s for s in ids if pg.in_sample(s, pg.sample_rate("180+0", 1600))}
    rare = {s for s in ids if pg.in_sample(s, pg.sample_rate("180+0", 600))}
    assert common < rare and 4500 < len(rare) < 7500, (len(common), len(rare))
    assert pg.sample_rate("600+0", 2200) == pg.RARE_PER_MILLE
    assert pg.sample_rate("60+0", 2200) == pg.SAMPLE_PER_MILLE


def test_ultrabullet_is_not_bullet():
    ub = game("Rated UltraBullet game", 1500, 1500, "15+0", "Normal", "1-0", "1. e4 { [%clk 0:00:15] } 1-0")
    b = game("Rated Bullet game", 1500, 1500, "60+0", "Normal", "1-0", "1. e4 { [%clk 0:01:00] } 1-0")
    rows, _ = run(ub + b)
    assert [r["speed"] for r in rows] == ["UltraBullet", "Bullet"], rows


def test_band_edges():
    assert [pg.band(x) for x in (400, 799, 800, 1199, 1200, 2399, 2400, 3100)] == \
           [600, 600, 800, 1000, 1200, 2200, 2400, 2400]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
