// v0: the two lede games. Each game gets its own board, buttons to step through the moves, a line
// showing White's chance of winning after every move, the way Lichess draws its own game graphs
// (drag along it to jump to a move), an orange dot on every blunder, and a caption about the move on the board. The real
// games under v1 and v2 (examples.js) are drawn the same way.
//
// A game's moves are stored as plies, or half-moves: ply 0 is White's first move, ply 1 is
// Black's reply, ply 2 is White's second move, and so on, so even plies are White's and odd
// plies are Black's. Each ply has
//   san    the move in chess notation, e.g. "Bxe5"
//   uci    the same move as from-square then to-square, e.g. "c3e5"
//   cp     Stockfish's score after the move, in hundredths of a pawn, from White's side
//   clock  the mover's clock after the move, in seconds
//   fen    the position after the move, as text the board can draw
// The game itself also has loser ("white" or "black") and ending ("checkmate", "resignation", or
// "timeout"), and either who (the lede games, "two players rated under 800") or title and note
// (the real games under v1 and v2: a heading, and a line on what to look at).

// Lichess's formula for turning a score into White's chance of winning, from 0 to 1. A score of
// 0 gives 0.5, three pawns up (+300) gives 0.75, and five pawns down (-500) gives 0.14.
function winChance(cp) {
  return 1 / (1 + Math.exp(-0.00368208 * cp));
}

// A blunder is a move that cuts the mover's own chance of winning by 15 points or more.
const BLUNDER_DROP = 0.15;

// plies 0 and 1 are move 1, plies 2 and 3 are move 2, ...
function moveNumber(ply) {
  return Math.floor(ply / 2) + 1;
}

function sideOf(ply) {
  return ply % 2 === 0 ? "White" : "Black";
}

// "13. Bxe5" for a White move, "13... Bxe5" for a Black one
function moveName(game, ply) {
  const dots = ply % 2 === 0 ? "." : "...";
  return moveNumber(ply) + dots + " " + game.plies[ply].san;
}

// 125 seconds -> "2:05"
function clockText(seconds) {
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
}

// White's chance after each ply, and how much each move cost its own mover. The game starts at
// +0.20 (Stockfish's usual score for the starting position).
function gameNumbers(game) {
  const white = game.plies.map(p => winChance(p.cp));
  // Stockfish's score for a checkmate converts to about 98%, but a checkmate is a sure win
  if (game.ending === "checkmate") white[white.length - 1] = game.loser === "white" ? 0 : 1;
  const drops = white.map((chance, ply) => {
    const before = ply > 0 ? white[ply - 1] : winChance(20);
    return ply % 2 === 0 ? before - chance : chance - before; // White's loss on White's moves, Black's on Black's
  });
  const blunders = drops.map(drop => drop >= BLUNDER_DROP);
  return { white: white, drops: drops, blunders: blunders };
}

// The move each game opens on: the first blunder answered by a blunder right back if there is
// one (the under-800 game), or else the loser's first blunder (the 2200+ game).
function keyPly(game) {
  const blunders = gameNumbers(game).blunders;
  const back = blunders.findIndex((b, ply) => b && blunders[ply + 1]);
  if (back >= 0) return back;
  const loserSide = game.loser === "white" ? 0 : 1;
  return blunders.findIndex((b, ply) => b && ply % 2 === loserSide);
}

// In a lede game with no blunder answered by a blunder (the 2200+ game), the loser's biggest drop
// before their first blunder, which the text points at ("mostly on move 16"), so the chart can mark
// it. -1 if that drop is under 10 points, and for the under-800 game and the real games under the
// other charts, since no text points at a move in those.
function slidePly(game) {
  if (!game.who) return -1; // only the two lede games have who
  const numbers = gameNumbers(game);
  if (numbers.blunders.some((b, ply) => b && numbers.blunders[ply + 1])) return -1;
  const first = keyPly(game);
  const loserSide = game.loser === "white" ? 0 : 1;
  const before = d3.range(first).filter(ply => ply % 2 === loserSide);
  const ply = before[d3.maxIndex(before, p => numbers.drops[p])];
  return ply !== undefined && numbers.drops[ply] >= 0.1 ? ply : -1;
}

// Draws one game into box. state.ply is the move on the board. It lives outside this function,
// so redrawing the game (when the window is resized) stays on the same move.
function drawGameChart(box, game, state) {
  box.selectAll("*").remove(); // clear the last drawing
  const plies = game.plies;
  const lastPly = plies.length - 1;
  const winner = game.loser === "white" ? "Black" : "White";
  const loser = game.loser === "white" ? "White" : "Black";
  const numbers = gameNumbers(game);
  const blunderPlies = d3.range(plies.length).filter(ply => numbers.blunders[ply]);

  // 1. Layout: the game's name, then its board, buttons, line, and caption, top to bottom
  const name = game.title || "Both players " + game.who.replace("two players ", "");
  const how = { checkmate: "by checkmate", resignation: "by resignation", timeout: "on time" }[game.ending];
  box.append("p")
    .attr("class", "game-name")
    .text(name);
  box.append("p")
    .attr("class", "game-meta")
    .text(`${winner} won ${how} after ${moveNumber(lastPly)} moves.`);
  if (game.note) box.append("p").attr("class", "game-note").html(game.note);
  const boardBox = box.append("div").attr("class", "game-board");
  const buttonBox = box.append("div").attr("class", "buttons game-ctrl");
  const lineBox = box.append("div").attr("class", "game-line");
  const caption = box.append("p")
    .attr("class", "game-cap")
    .attr("aria-live", "polite"); // screen readers read the caption out when it changes

  // 2. Moving through the game. goTo(ply) is the only way the move on the board changes: the
  // buttons, the arrow keys, and dragging along the line all call it.
  function goTo(ply) {
    state.ply = Math.max(0, Math.min(lastPly, ply)); // stay between the first and last move
    showPly();
  }

  function addButton(name, onClick) {
    return buttonBox.append("button")
      .attr("type", "button")
      .text(name)
      .on("click", onClick);
  }
  addButton("‹ Back", () => goTo(state.ply - 1));
  addButton("Next ›", () => goTo(state.ply + 1));
  // the next blunder after the move on the board, or the first one again after the last (a game
  // with no blunders, which a few of the real games under the charts are, gets no button)
  if (blunderPlies.length > 0) {
    addButton("Next blunder", () => {
      const next = blunderPlies.find(ply => ply > state.ply);
      goTo(next === undefined ? blunderPlies[0] : next);
    }).style("color", BLUNDER_COLOR);
  }
  addButton("Reset", () => goTo(0)); // back to the first move

  // the left and right arrow keys step through the game once it has keyboard focus
  box.attr("tabindex", 0)
    .attr("role", "group")
    .attr("aria-label", name + ": use the left and right arrow keys to step through the game")
    .on("keydown", event => {
      if (event.key === "ArrowLeft") {
        goTo(state.ply - 1);
        event.preventDefault(); // don't also scroll the page
      }
      if (event.key === "ArrowRight") {
        goTo(state.ply + 1);
        event.preventDefault();
      }
    });

  // 3. The line: White's chance of winning after every move
  const width = lineBox.node().clientWidth;
  const height = 150;
  const margin = { top: 24, right: 26, bottom: 26, left: 36 }; // room for the last "move 30" on the right
  const plotWidth = width - margin.left - margin.right;
  const plotHeight = height - margin.top - margin.bottom;
  const plot = lineBox.append("svg")
    .attr("width", width)
    .attr("height", height)
    .append("g")
    .attr("transform", `translate(${margin.left},${margin.top})`);

  // x: White's move n sits at n and Black's reply at n + 0.5, so the axis can count moves
  const xOf = ply => moveNumber(ply) + (ply % 2) * 0.5;
  const xScale = d3.scaleLinear([1, xOf(lastPly)], [0, plotWidth]);
  const yScale = d3.scaleLinear([0, 1], [plotHeight, 0]); // a 0% to 100% chance

  // White's chance after each ply (the text quotes White's chance in both lede games)
  const chances = numbers.white;
  // each ply's [x, y] spot on the chart, in pixels
  const points = plies.map((p, i) => [xScale(xOf(i)), yScale(chances[i])]);

  // axes: grid lines at 0%, 50%, and 100%, and move numbers along the bottom
  plot.append("g")
    .attr("class", "grid")
    .call(d3.axisLeft(yScale).tickValues([0, 0.5, 1]).tickSize(-plotWidth).tickFormat(pct));
  const tickCount = Math.max(2, Math.min(8, Math.floor(plotWidth / 70))); // about one per 70px
  plot.append("g")
    .attr("transform", `translate(0,${plotHeight})`)
    .call(d3.axisBottom(xScale).ticks(tickCount).tickFormat(d => "move " + d));
  plot.append("text")
    .attr("class", "axis-note")
    .attr("x", -margin.left)
    .attr("y", -10)
    .text("White's chance of winning (" + winner + " won)");

  // the line itself (d3.line() turns the list of [x, y] spots into an SVG path)
  plot.append("path")
    .attr("d", d3.line()(points))
    .attr("fill", "none")
    .attr("stroke", INK)
    .attr("stroke-width", 2);

  // an orange dot on every blunder: filled for the loser's, hollow for the winner's
  plot.selectAll(".blunder-dot")
    .data(blunderPlies)
    .join("circle")
    .attr("class", "blunder-dot")
    .attr("cx", ply => points[ply][0])
    .attr("cy", ply => points[ply][1])
    .attr("r", 4.5)
    .attr("fill", ply => (sideOf(ply) === loser ? BLUNDER_COLOR : "#fff"))
    .attr("stroke", BLUNDER_COLOR)
    .attr("stroke-width", 2);

  // the move the text points at in the 2200+ game: a small gray dot, and its numbers under the line
  const slide = slidePly(game);
  if (slide > 0) {
    const [x, y] = points[slide];
    plot.append("circle")
      .attr("class", "slide-dot")
      .attr("cx", x)
      .attr("cy", y)
      .attr("r", 3.5)
      .attr("fill", "#555");
    plot.append("text")
      .attr("class", "axis-note halo")
      .attr("x", x)
      .attr("y", Math.min(y + 22, plotHeight - 6))
      .attr("text-anchor", "middle")
      .text(`move ${moveNumber(slide)}: ${pct(chances[slide - 1])} to ${pct(chances[slide])}`);
  }

  // a vertical line and a hollow dot that mark the move on the board (showPly moves them)
  const crosshair = plot.append("line")
    .attr("class", "crosshair")
    .attr("y1", 0)
    .attr("y2", plotHeight);
  const marker = plot.append("circle")
    .attr("r", 6)
    .attr("fill", "none")
    .attr("stroke", INK)
    .attr("stroke-width", 2);

  // pressing or dragging anywhere on the chart jumps to the nearest move, and hovering with a
  // mouse (without pressing) shows that move's numbers in a tooltip
  function nearestPly(event) {
    const pointerX = xScale.invert(d3.pointer(event, plot.node())[0]); // pixels back to a move number
    return d3.minIndex(plies, (p, i) => Math.abs(xOf(i) - pointerX));
  }
  function goToPointer(event) {
    goTo(nearestPly(event));
  }
  function hoverTip(event) {
    const ply = nearestPly(event);
    const blunder = numbers.blunders[ply] ? `<br><span style="color:${BLUNDER_COLOR}">A blunder by ${sideOf(ply)}</span>` : "";
    showTip(event, `<b>${moveName(game, ply)}</b><br>White's chance after it: ${pct(chances[ply])}${blunder}`);
  }
  plot.append("rect") // an invisible rectangle over the chart that catches the presses
    .attr("class", "hit")
    .attr("x", -6)
    .attr("width", plotWidth + 12)
    .attr("height", plotHeight)
    .attr("fill", "transparent")
    .style("cursor", "pointer")
    .style("touch-action", "pan-y") // on a phone, a sideways drag scrubs and an up-down one scrolls
    .on("pointerdown", event => {
      event.target.setPointerCapture(event.pointerId); // keep following the drag even off the chart
      goToPointer(event);
    })
    .on("pointermove", event => {
      if (event.buttons) goToPointer(event); // only while the mouse button or finger is down
      else if (event.pointerType === "mouse") hoverTip(event);
    })
    .on("pointerleave", hideTipForMouse);

  // 4. Show the current move: the board, the marker, and the caption
  function showPly() {
    const ply = state.ply;
    const p = plies[ply];
    const lastMove = [p.uci.slice(0, 2), p.uci.slice(2, 4)]; // "c3e5" -> ["c3", "e5"], tinted on the board
    // a blunder gets a "??" badge on the square it landed on, in the blunder color
    const badge = numbers.blunders[ply] ? { square: lastMove[1], text: "??", color: BLUNDER_COLOR } : null;
    ChessBoard.drawBoard(boardBox.node(), ChessBoard.parseFen(p.fen), lastMove, ChessBoard.checkedKing(p.fen, p.san), badge);
    crosshair.attr("x1", points[ply][0]).attr("x2", points[ply][0]);
    marker.attr("cx", points[ply][0]).attr("cy", points[ply][1]);
    caption.html(captionLines(game, ply, chances, numbers).join("<br>"));
  }
  showPly();
}

// The caption under a game's line, as a list of lines: the move, White's chance of winning,
// the clocks, and a note when the move is a blunder.
function captionLines(game, ply, chances, numbers) {
  const plies = game.plies;
  const p = plies[ply];
  const lines = [];

  // "13. Bxe5 (White)"
  lines.push(`<b>${moveName(game, ply)}</b> (${sideOf(ply)})`);

  // White's chance, and where it came from whenever the rounded percentage changed
  // (each <span class="nowrap"> stays on one line, so a wrapped caption doesn't strand "57%.")
  const chance = chances[ply];
  const before = ply > 0 ? chances[ply - 1] : winChance(20);
  let chanceLine = `White's chance of winning: <span class="nowrap">${pct(chance)}`;
  if (pct(chance) !== pct(before)) {
    chanceLine += `,</span> <span class="nowrap">${chance < before ? "down" : "up"} from ${pct(before)}.</span>`;
  } else {
    chanceLine += ".</span>";
  }
  lines.push(chanceLine);

  // Think time and clocks. A ply only stores the mover's clock, so the other side's clock comes
  // from the ply before (or the starting 10 minutes, 600 seconds, before anyone has moved).
  // The mover's think time is their clock at their last move (two plies back), plus the
  // 5-second increment, minus their clock now: 300 + 5 - 290 means they took 15 seconds.
  const otherClock = ply > 0 ? plies[ply - 1].clock : 600;
  const whiteClock = ply % 2 === 0 ? p.clock : otherClock;
  const blackClock = ply % 2 === 1 ? p.clock : otherClock;
  let clockLine = "";
  if (ply >= 2) {
    const took = Math.max(0, plies[ply - 2].clock + 5 - p.clock);
    clockLine += `${sideOf(ply)} took ${took} ${took === 1 ? "second" : "seconds"}. `;
  }
  clockLine += `Clocks: <span class="nowrap">White ${clockText(whiteClock)},</span> <span class="nowrap">Black ${clockText(blackClock)}.</span>`;
  lines.push(clockLine);

  // a note on blunders: who made it and how much of their own chance it cost
  if (numbers.blunders[ply]) {
    // the drop between the two rounded percentages, so it matches the numbers the reader sees
    // (57% to 2% is 55 points, even if the exact drop is 54.6)
    const white = numbers.white;
    const mover = chance => (ply % 2 === 0 ? chance : 1 - chance); // the mover's own chance
    const beforeMove = ply > 0 ? white[ply - 1] : winChance(20);
    const lost = Math.round(100 * mover(beforeMove)) - Math.round(100 * mover(white[ply]));
    let note = `<span style="color:${BLUNDER_COLOR}">This move is a blunder</span>, and it cost ${sideOf(ply)} ${lost} points of their own chance of winning.`;
    if (ply > 0 && numbers.blunders[ply - 1]) note += " It answers the last blunder with a blunder right back.";
    lines.push(note);
  }
  if (ply === plies.length - 1) {
    const loser = game.loser === "white" ? "White" : "Black";
    lines.push({
      checkmate: "This move is checkmate.",
      resignation: `${loser} resigned here.`,
      timeout: `After this move, ${loser} ran out of time.`,
    }[game.ending]);
  }
  return lines;
}
