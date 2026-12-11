"""Cut the Stockfish sample down to the same number of games in every rating group.

sf_sample.py scored about 5,400 games per group, but 2200+ only had 5,387 games to pick from.
Every group's games are already a uniform random pick from its pool, so a uniform random 5,000
of them (seed 448) is still one, and every group ends up the same size: 9 x 5,000 = 45,000.

Usage (from Final/):
  .venv/bin/python -I pipeline/subsample_sf.py data/sf_10plus5_full data/sf_10plus5_5000 5000
"""
import os
import shutil
import sys

import numpy as np
import pandas as pd

TOP_GROUP = 2200  # games rated 2400+ on average count as 2200+, as in build_draft.py


def main():
    src, out, per = sys.argv[1], sys.argv[2], int(sys.argv[3])
    os.makedirs(out, exist_ok=True)
    games = pd.read_csv(f"{src}/games.csv.gz")
    group = games.gband.clip(upper=TOP_GROUP)
    rng = np.random.default_rng(448)
    keep = []
    for g, rows in games.groupby(group):
        if len(rows) < per:
            sys.exit(f"group {g} has only {len(rows)} games, fewer than {per}")
        keep.append(rows.iloc[rng.permutation(len(rows))[:per]])
    keep = pd.concat(keep)
    keep.to_csv(f"{out}/games.csv.gz", index=False)
    moves = pd.read_csv(f"{src}/moves.csv.gz")
    moves[moves.site.isin(set(keep.site))].to_csv(f"{out}/moves.csv.gz", index=False)
    shutil.copy(f"{src}/validate.csv.gz", f"{out}/validate.csv.gz")
    print(f"wrote {out}: {len(keep):,} games, {per:,} in each of {keep.gband.clip(upper=TOP_GROUP).nunique()} groups")


if __name__ == "__main__":
    main()
