"""Parse a (possibly truncated) Lichess PGN dump into a per-game table plus
move-level aggregates, in parallel.

Usage: [ONLY_DATE=2026.08.01] python3 -I parse_games.py <games.pgn> <out_dir> [workers]

Outputs in out_dir:
  partNN.csv.gz     one row per game (ratings, speed, ending, opening, ...)
  sampleNN.jsonl.gz a deterministic ~3% sample of clocked games (moves + clocks
                    [+ Lichess evals]) for our own Stockfish pass (sf_sample.py)
  moves_agg.json    clock-usage and quick-mate sums for the article, plus blunder-vs-clock and
                    eval-calibration sums that only analyze.py (the October exploration page) reads
"""
import csv, gzip, json, math, os, re, sys, zlib
from collections import defaultdict
from multiprocessing import Pool

CLK = re.compile(r"\[%clk (\d+):(\d+):(\d+)\]")
EVAL = re.compile(r"\[%eval ([^\]\s]+)\]")
# a move token followed by its comment block, e.g. "e4 { [%eval 0.17] [%clk 0:00:30] }"
PLY = re.compile(r"(?:\d+\.(?:\.\.)?\s*)?([^\s{}]+)\s*\{([^}]*)\}")

MATCHED_GAP = 150  # a game counts as "evenly matched" when ratings differ by <= this
ONLY_DATE = os.environ.get("ONLY_DATE")  # e.g. "2026.08.01": keep exactly one UTC day
SAMPLE_PER_MILLE = 30  # share of clocked games copied out for the Stockfish pass
SAMPLE_TCS = {"60+0", "180+0", "180+2", "300+0", "600+0", "600+5"}


RARE_PER_MILLE = 300  # rare cells (under 800, 2400+, strong rapid) are sampled 10x more


def in_sample(site, per_mille=SAMPLE_PER_MILLE):
    """Deterministic, uniform pick on the game id, so reruns choose the same games.
    A lower rate picks a subset of a higher rate's games (same hash, lower cut)."""
    return zlib.crc32(site.encode()) % 1000 < per_mille


def sample_rate(tc, gband):
    if tc == "600+5":  # the 10+5 article keeps every game's moves (Dec 3; it was 10%, and every
        return 1000      # game rated 2200+), so the Stockfish sample can be the same size in every group
    if gband in (600, 2400) or (tc == "600+0" and gband >= 2200):
        return RARE_PER_MILLE
    return SAMPLE_PER_MILLE


def band(elo):
    """200-point rating bands; <800 and 2400+ are open-ended."""
    if elo < 800:
        return 600
    if elo >= 2400:
        return 2400
    return (elo // 200) * 200


def win_chance(cp):
    """Lichess winning-chances curve, White's view, in [-1, 1]."""
    cp = max(-1000, min(1000, cp))
    return 2 / (1 + math.exp(-0.00368208 * cp)) - 1


def parse_eval(tok):
    if tok.startswith("#"):
        return 1000 if not tok.startswith("#-") else -1000
    return round(float(tok) * 100)


def clock_bucket(sec):
    """Seconds left before a move, bucketed finely near zero."""
    if sec < 30:
        return int(sec)
    if sec < 120:
        return int(sec // 5) * 5
    return min(int(sec // 30) * 30, 1800)


def parse_game(headers, movetext, agg, sample=None):
    """Return the per-game row (or None to skip) and add move stats into agg.
    If `sample` is a list, games picked by in_sample() are appended to it."""
    if headers.get("WhiteTitle") == "BOT" or headers.get("BlackTitle") == "BOT":
        return None
    if ONLY_DATE and headers.get("UTCDate") != ONLY_DATE:
        return None
    try:
        welo, belo = int(headers["WhiteElo"]), int(headers["BlackElo"])
    except (KeyError, ValueError):
        return None
    tc = headers.get("TimeControl", "-")
    if tc == "-" or "+" not in tc:
        return None
    base, inc = map(int, tc.split("+"))
    event = headers.get("Event", "")
    # "UltraBullet" contains "Bullet", so it has to be matched first or it lands in bullet
    speed = next((s for s in ("UltraBullet", "Bullet", "Blitz", "Rapid", "Classical", "Correspondence")
                  if s in event), "Other")
    res = headers.get("Result", "*")
    score = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}.get(res)
    if score is None:
        return None
    term = headers.get("Termination", "")

    plies = PLY.findall(movetext)
    sans = [p[0] for p in plies]
    if not plies:  # games without comments: count moves from plain SAN
        sans = [t for t in re.sub(r"\d+\.(\.\.)?", " ", movetext).split()
                if t not in ("1-0", "0-1", "1/2-1/2", "*")]
    nply = len(sans)
    mate = bool(sans) and sans[-1].endswith("#")

    if term == "Abandoned" or term == "Rules infraction":
        ending = "other"
    elif score == 0.5:
        ending = "draw"
    elif term == "Time forfeit":
        ending = "timeout"
    elif mate:
        ending = "checkmate"
    else:
        ending = "resignation"

    clocks = []
    evals = []
    for _, comment in plies:
        m = CLK.search(comment)
        clocks.append(int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) if m else None)
        e = EVAL.search(comment)
        evals.append(parse_eval(e[1]) if e else None)
    has_clk = bool(clocks) and all(c is not None for c in clocks)
    has_eval = bool(evals) and sum(e is not None for e in evals) >= max(1, len(evals) - 1)

    matched = abs(welo - belo) <= MATCHED_GAP
    gband = band((welo + belo) // 2)

    # quick checkmates (within each player's first 10 moves): where the mate landed, and the
    # whole game for three-minute and 10+5 games, so the article can show the most common one
    if ending == "checkmate" and nply <= 20:
        final = sans[-1].rstrip("?!")
        sq = re.search(r"([a-h][1-8])(=[QRBN])?#$", final)
        agg["quick"][f"{tc}|{gband}|{int(matched)}|{sq[1] if sq else '?'}"][0] += 1
        if tc in ("180+0", "600+5"):
            agg["quick_games"][f"{tc}|{gband}|{int(matched)}|{' '.join(s.rstrip('?!') for s in sans)}"][0] += 1

    if has_clk and speed in ("Bullet", "Blitz", "Rapid") and base > 0:
        last = [base, base]  # clock before each side's next move
        # A player who "berserks" in a Lichess arena starts with half the clock. Their first
        # clock reading shows it; they're left out of the clock sums, which assume a full clock.
        berserk = [len(clocks) > s and clocks[s] < 0.75 * base for s in (0, 1)]
        own_moves = [(len(clocks) + 1) // 2, len(clocks) // 2]  # moves White and Black made
        for i, c in enumerate(clocks):
            side = i % 2
            elo = welo if side == 0 else belo
            pb = band(elo)
            moveno = i // 2 + 1
            before = last[side]
            spent = max(0, before - c + inc) if i >= 2 else 0
            if moveno <= 100 and not berserk[side]:
                k = f"{tc}|{pb}|{moveno}"
                a = agg["clock"][k]
                a[0] += 1; a[1] += c / base; a[2] += spent
                # the same sums for players who made at least 30 moves, so every move compares
                # the same players
                if own_moves[side] >= 30 and moveno <= 30:
                    a = agg["clock30"][k]
                    a[0] += 1; a[1] += c / base; a[2] += spent
            if has_eval and i >= 1 and evals[i] is not None and evals[i - 1] is not None:
                drop = win_chance(evals[i - 1]) - win_chance(evals[i])
                if side == 1:
                    drop = -drop
                kb = f"{speed}|{pb}|{clock_bucket(before)}"
                b = agg["blunder"][kb]
                b[0] += 1; b[1] += drop >= 0.3; b[2] += drop >= 0.2
                kf = f"{tc}|{pb}|{min(19, int(20 * before / base))}"
                f = agg["blunder_frac"][kf]
                f[0] += 1; f[1] += drop >= 0.3
            last[side] = c

    if has_eval and matched and len(evals) > 40 and evals[39] is not None:
        cp = max(-600, min(600, evals[39]))
        kc = f"{speed}|{gband}|{int(round(cp / 50.0)) * 50}"
        c = agg["calib"][kc]
        c[0] += 1; c[1] += score

    site = headers.get("Site", "").rsplit("/", 1)[-1]
    if (sample is not None and has_clk and tc in SAMPLE_TCS and len(sans) >= 10
            and in_sample(site, sample_rate(tc, gband))):
        sample.append({"site": site, "tc": tc, "speed": speed, "base": base, "inc": inc,
                       "welo": welo, "belo": belo, "score": score, "sans": sans,
                       "clocks": clocks, "evals": evals if has_eval else None})

    opening = headers.get("Opening", "?")
    return {
        "speed": speed, "tc": tc, "base": base, "inc": inc,
        "welo": welo, "belo": belo, "score": score, "ending": ending,
        "termination": term, "plies": nply, "has_clk": int(has_clk),
        "has_eval": int(has_eval), "eco": headers.get("ECO", "?"),
        "opening": opening, "family": opening.split(":")[0].strip(),
        "hour": headers.get("UTCTime", "??")[:2],
        "date": headers.get("UTCDate", "?"), "site": site,
    }


def new_agg():
    return {"clock": defaultdict(lambda: [0, 0.0, 0]),
            "clock30": defaultdict(lambda: [0, 0.0, 0]),
            "quick": defaultdict(lambda: [0]),
            "quick_games": defaultdict(lambda: [0]),
            "blunder": defaultdict(lambda: [0, 0, 0]),
            "blunder_frac": defaultdict(lambda: [0, 0]),
            "calib": defaultdict(lambda: [0, 0.0])}


def iter_games(path, start, end):
    """Yield (headers, movetext) for games whose [Event line starts in [start, end)."""
    with open(path, "rb") as f:
        f.seek(start)
        if start:
            f.readline()  # skip the partial line we landed in
        headers, movetext, pos = {}, None, f.tell()
        started = False  # lines before our first [Event belong to the previous chunk
        while True:
            line = f.readline()
            if not line:
                break
            if line.startswith(b"[Event "):
                if pos >= end:
                    break
                headers, movetext, started = {}, None, True
            pos = f.tell()
            if not started:
                continue
            line = line.decode("utf-8", "replace").rstrip("\n")
            if line.startswith("["):
                m = re.match(r'\[(\w+) "(.*)"\]$', line)
                if m:
                    headers[m[1]] = m[2]
            elif line.strip() and headers:
                movetext = line
                # a game is complete only when its movetext ends in a result
                if re.search(r"(1-0|0-1|1/2-1/2|\*)\s*$", movetext):
                    yield headers, movetext
                headers = {}


def work(args):
    path, start, end, out_csv = args
    agg = new_agg()
    n = 0
    sample = []
    with gzip.open(out_csv, "wt", newline="") as fo:
        w = None
        for h, mt in iter_games(path, start, end):
            row = parse_game(h, mt, agg, sample)
            if row is None:
                continue
            if w is None:
                w = csv.DictWriter(fo, fieldnames=list(row))
                w.writeheader()
            w.writerow(row)
            n += 1
    d, b = os.path.split(out_csv)
    with gzip.open(os.path.join(d, b.replace("part", "sample").replace(".csv.gz", ".jsonl.gz")), "wt") as fs:
        for s in sample:
            fs.write(json.dumps(s, separators=(",", ":")) + "\n")
    return n, {k: dict(v) for k, v in agg.items()}


def main():
    path, out = sys.argv[1], sys.argv[2]
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else os.cpu_count()
    os.makedirs(out, exist_ok=True)
    size = os.path.getsize(path)
    step = size // workers + 1
    jobs = [(path, i * step, min(size, (i + 1) * step), os.path.join(out, f"part{i:02d}.csv.gz"))
            for i in range(workers)]
    total = 0
    merged = {k: {} for k in new_agg()}
    with Pool(workers) as pool:
        for n, agg in pool.imap_unordered(work, jobs):
            total += n
            for name, d in agg.items():
                m = merged[name]
                for k, v in d.items():
                    if k in m:
                        m[k] = [a + b for a, b in zip(m[k], v)]
                    else:
                        m[k] = list(v)
    with open(os.path.join(out, "moves_agg.json"), "w") as f:
        json.dump(merged, f)
    print(f"parsed {total:,} games into {out}")


if __name__ == "__main__":
    main()
