// A small SVG chess board that draws a position given in FEN, the standard text format for a
// chess position (for example "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1").
// It copies Lichess's default look: the brown board, the same pieces (js/pieces.js), the
// yellow-green tint on the two squares of the last move, a red glow on a king in check, and
// small coordinates inside the edge squares in the opposite square's color.
(function () {
  const FILES = "abcdefgh";
  const LIGHT = "#f0d9b5", DARK = "#b58863", DARK_TEXT = "#946f51"; // Lichess's "brown" colors
  let boards = 0; // each board's check glow needs its own id on the page

  // turn the piece part of a FEN into { "e4": "P", "e8": "k", ... } (capitals are White)
  function parseFen(fen) {
    const rows = fen.split(" ")[0].split("/");
    const squares = {};
    rows.forEach((row, r) => {
      let f = 0;
      for (const ch of row) {
        if (/\d/.test(ch)) { f += +ch; continue; } // a digit means that many empty squares
        squares[FILES[f] + (8 - r)] = ch;
        f += 1;
      }
    });
    return squares;
  }

  // the square of the king that the move just played gives check to, or null. A move that gives
  // check ends in "+" (or "#" for checkmate), and the king in check belongs to the side to move.
  function checkedKing(fen, san) {
    if (!/[+#]$/.test(san)) return null;
    const king = fen.split(" ")[1] === "w" ? "K" : "k";
    const squares = parseFen(fen);
    return Object.keys(squares).find((sq) => squares[sq] === king) || null;
  }

  // draw the squares, the last-move tint (`highlight`, two square names), the check glow
  // (`check`, a square name or null), the coordinates, the pieces, and an optional badge on one
  // square (`badge`: { square, text, color }), like the "??" chess.com puts on a blunder
  function drawBoard(container, squares, highlight = [], check = null, badge = null) {
    const S = 45, N = 8 * S; // the pieces are drawn in 45 by 45 boxes, so one square is 45
    const el = d3.select(container);
    el.selectAll("*").remove();
    const svg = el.append("svg").attr("viewBox", `0 0 ${N} ${N}`).attr("class", "board");
    const corner = (name) => [FILES.indexOf(name[0]) * S, (8 - +name[1]) * S]; // top-left of a square
    const isLight = (name) => (FILES.indexOf(name[0]) + +name[1]) % 2 === 0;    // a1 is dark, h1 light

    for (let f = 0; f < 8; f++) {
      for (let r = 1; r <= 8; r++) {
        const name = FILES[f] + r, [x, y] = corner(name);
        svg.append("rect").attr("x", x).attr("y", y).attr("width", S).attr("height", S)
          .attr("fill", isLight(name) ? LIGHT : DARK);
      }
    }
    for (const name of highlight) {
      const [x, y] = corner(name);
      svg.append("rect").attr("x", x).attr("y", y).attr("width", S).attr("height", S).attr("class", "last-move");
    }
    if (check) {
      // Lichess's check glow: solid red in the middle of the square, fading out toward the edges
      const id = `check-glow-${++boards}`;
      // (a radius of 71% reaches the square's corners, like the CSS gradient Lichess uses)
      const grad = svg.append("defs").append("radialGradient").attr("id", id).attr("r", "71%");
      [[0, "#ff0000", 1], [0.25, "#e70000", 1], [0.89, "#a90000", 0], [1, "#9e0000", 0]].forEach(([o, c, a]) =>
        grad.append("stop").attr("offset", o).attr("stop-color", c).attr("stop-opacity", a));
      const [x, y] = corner(check);
      svg.append("rect").attr("x", x).attr("y", y).attr("width", S).attr("height", S).attr("fill", `url(#${id})`);
    }

    // rank numbers in the top-right corner of the h-file squares, file letters in the bottom-left
    // corner of the first rank, each in the color of the other kind of square so it shows up
    for (let i = 0; i < 8; i++) {
      const rankSq = "h" + (8 - i), fileSq = FILES[i] + "1";
      svg.append("text").attr("class", "coord").attr("x", N - 2).attr("y", i * S + 9).attr("text-anchor", "end")
        .attr("fill", isLight(rankSq) ? DARK_TEXT : LIGHT).text(8 - i);
      svg.append("text").attr("class", "coord").attr("x", i * S + 2).attr("y", N - 3)
        .attr("fill", isLight(fileSq) ? DARK_TEXT : LIGHT).text(FILES[i]);
    }

    for (const [name, piece] of Object.entries(squares)) {
      const [x, y] = corner(name);
      svg.append("g").attr("transform", `translate(${x},${y})`).html(window.PIECE_SVG[piece]);
    }

    // the badge: white text in a colored circle tucked into the square's top-right corner
    if (badge) {
      const [x, y] = corner(badge.square), r = 10;
      const g = svg.append("g").attr("class", "move-badge").attr("transform", `translate(${x + S - r + 1},${y + r - 1})`);
      g.append("circle").attr("r", r).attr("fill", badge.color).attr("stroke", "#fff").attr("stroke-width", 1.5);
      g.append("text").attr("text-anchor", "middle").attr("dy", "0.35em").attr("fill", "#fff")
        .attr("font-family", "'Libre Franklin', sans-serif").attr("font-size", 10).attr("font-weight", 700).text(badge.text);
    }
  }

  window.ChessBoard = { parseFen, checkedKing, drawBoard };
})();
