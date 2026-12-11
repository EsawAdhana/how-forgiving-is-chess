// The real games under v1 and v2. Clicking a bar in the blunder chart or a dot in the lead chart
// opens a real game from that group on a board, drawn by game-chart.js the same way as the two
// lede games. pipeline/pick_examples.py picked 3 games at random for every bar and every dot, so
// "Show another game" steps through them.
//
// data/examples.json stores each game compactly, with only the moves and not the positions:
//   u  the moves as from-square then to-square ("e2e4 e7e5 ..."), s  the same in chess notation
//   c  Stockfish's score after each move, t  the mover's clock after each move
//   l  the loser (0 White, 1 Black), e  how it ended, k  the ply the board opens on
// so this file replays the moves to get the position after each one.

const START_POSITION = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR";
const FILES = "abcdefgh";

// { "e4": "P", "e8": "k", ... } back to the piece part of a FEN, rank 8 first
function piecesToFen(squares) {
  const rows = [];
  for (let rank = 8; rank >= 1; rank--) {
    let row = "";
    let empty = 0;
    for (const file of FILES) {
      const piece = squares[file + rank];
      if (!piece) {
        empty += 1;
        continue;
      }
      if (empty) row += empty; // a digit means that many empty squares
      empty = 0;
      row += piece;
    }
    rows.push(empty ? row + empty : row);
  }
  return rows.join("/");
}

// Plays the moves from the starting position and returns the position after each one, as the
// piece part of a FEN plus whose turn it is (all board.js reads). A move is just "from, to" with
// three special cases: castling also moves the rook, taking en passant removes a pawn that isn't
// on the square moved to, and a pawn reaching the last rank turns into the piece after the squares.
function replayMoves(ucis) {
  const squares = ChessBoard.parseFen(START_POSITION);
  return ucis.map((uci, ply) => {
    const from = uci.slice(0, 2);
    const to = uci.slice(2, 4);
    let piece = squares[from];
    const kind = piece.toLowerCase();
    // a pawn moving diagonally onto an empty square takes en passant: the pawn it takes is beside
    // it, on the rank it came from
    if (kind === "p" && from[0] !== to[0] && !squares[to]) delete squares[to[0] + from[1]];
    // a king moving two files is castling, so its rook jumps to the square the king crossed
    if (kind === "k" && Math.abs(FILES.indexOf(from[0]) - FILES.indexOf(to[0])) === 2) {
      const rank = from[1];
      const [rookFrom, rookTo] = to[0] === "g" ? ["h" + rank, "f" + rank] : ["a" + rank, "d" + rank];
      squares[rookTo] = squares[rookFrom];
      delete squares[rookFrom];
    }
    if (uci.length === 5) piece = ply % 2 === 0 ? uci[4].toUpperCase() : uci[4]; // a promotion
    delete squares[from];
    squares[to] = piece;
    return piecesToFen(squares) + (ply % 2 === 0 ? " b" : " w"); // after White's move it's Black's turn
  });
}

// A stored game in the shape drawGameChart takes (see game-chart.js)
function expandExample(ex) {
  const ucis = ex.u.split(" ");
  const sans = ex.s.split(" ");
  const fens = replayMoves(ucis);
  return {
    loser: ex.l === 0 ? "white" : "black",
    ending: ex.e,
    plies: ucis.map((uci, i) => ({ uci: uci, san: sans[i], cp: ex.c[i], clock: ex.t[i], fen: fens[i] })),
  };
}

// "the under-800 group", "the 1400 group", "the 2200+ group"
function groupWords(group) {
  if (group === 600) return "the under-800 group";
  return `the ${groupName(group)} group`;
}

// What the opponent's reply did, after "Press Next to see Black's reply, which ..."
const REPLY_WORDS = {
  back: "blundered right back",
  some: "gave some of it back",
  kept: "kept what the blunder gave them",
};

// Draws one of the stored games into box. state remembers which of the games is showing
// (state.shown) and the move on its board (state.ply), so a redraw stays on the same move, and a
// different game starts on its own key move.
function drawExample(box, games, title, noteFor, state, redraw) {
  const ex = games[state.shown % games.length];
  if (state.ex !== ex) {
    state.ex = ex;
    state.ply = ex.k;
  }
  const game = expandExample(ex);
  game.title = title;
  game.note = noteFor(ex.k) + " "; // the space separates the note from the button after it
  // the game is drawn from scratch, so if "Show another game" had keyboard focus, it gets it back
  const hadFocus = !box.select(".another").empty() && box.select(".another").node() === document.activeElement;
  box.selectAll("*").remove();
  const gameBox = box.append("div").attr("class", "game");
  drawGameChart(gameBox, game, state);
  const another = gameBox.select(".game-note")
    .append("button")
    .attr("type", "button")
    .attr("class", "another")
    .text(`Show another game (${(state.shown % games.length) + 1} of ${games.length})`)
    .on("click", () => {
      state.shown += 1;
      redraw();
    });
  if (hadFocus) another.node().focus();
}

// v1: a blunder from `group` whose reply was `kind`, opened on the blunder
function drawAfterExample(box, examples, group, kind, state, redraw) {
  drawExample(box, examples.after[group][kind], `A real blunder from ${groupWords(group)}`, ply => {
    const other = sideOf(ply + 1);
    return `The board opens on a blunder by ${sideOf(ply)} on move ${moveNumber(ply)}. ` +
      `Press Next to see ${other}'s reply, which ${REPLY_WORDS[kind]}.`;
  }, state, redraw);
}

// v2: a player from `group` who got `lead` pawns ahead (but never lead + 1) and still lost, opened
// on the move where they first got that far ahead. With no lead yet, a line saying what to do.
function drawLeadExample(box, examples, group, lead, state, redraw) {
  if (lead === 0) {
    box.selectAll("*").remove();
    box.append("p")
      .attr("class", "game-note")
      .text("Once you add a piece, a real game where a player got that far ahead and still lost shows up here.");
    return;
  }
  drawExample(box, examples.leads[group][lead], `A real game from ${groupWords(group)}`, ply => {
    const most = lead === LEAD_MAX ? "" : " (and never a full pawn more)";
    return `The board opens on move ${moveNumber(ply)}, where ${sideOf(ply)} got ${leadName(lead)} ahead${most}. ` +
      `${sideOf(ply)} still lost.`;
  }, state, redraw);
}
