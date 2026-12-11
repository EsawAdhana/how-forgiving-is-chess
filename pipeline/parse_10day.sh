#!/bin/zsh
# Parse day 1 of each month into data/parsed_10day/<month>, one month at a time.
# zstd exits non-zero on the cut-off end of each file; that is expected.
# Usage: zsh pipeline/parse_10day.sh 2026-08 2026-09 ...
# OUT=data/somewhere picks another output folder (default data/parsed_10day).
cd "$(dirname "$0")/.."
OUT=${OUT:-data/parsed_10day}
for M in "$@"; do
  [ -f $OUT/$M/moves_agg.json ] && { echo "skip $M"; continue; }
  echo "start $M $(date +%T)"
  zstd -dcq data/raw/games_$M.pgn.zst > data/raw/games_$M.pgn 2>/dev/null
  ONLY_DATE=${M//-/.}.01 .venv/bin/python -I pipeline/parse_games.py data/raw/games_$M.pgn $OUT/$M 9
  rm -f data/raw/games_$M.pgn
  echo "done $M $(date +%T)"
done
echo PARSE_DONE
