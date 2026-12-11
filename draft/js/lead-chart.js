// v2: how big a lead is safe. The reader sets a lead in pawns by adding pieces at their usual
// values (a pawn is 1, a knight or bishop 3, a rook 5, and a queen 9), and the chart shows
// how often players in each rating group who got at least that far ahead still lost. The other
// leads stay in the background in light gray. Clicking a group's dot opens a real game from that
// group below the chart (examples.js), where a player got that lead and still lost.
//
// drawLeadPicker(box, taken, onChange)
//   taken     the pieces the reader has added, like ["r", "p"] for a rook and a pawn
//   onChange  called with the new list when the reader adds or removes a piece
// leadSentence(data, lead)  the sentence over the chart, for a lead in pawns
// drawLeadChart(box, data, lead, group, onPick)
//   data    the contents of data/draft.json. data.leads["9"].rows holds one {group, p, moe, n}
//           per group: the share of players who got at least 9 pawns ahead and still lost, and so
//           on for 1 to 9.
//   lead    the lead in pawns, 0 to 9 (0 before the reader adds anything)
//   group   the group whose real game is showing below the chart (its dot gets a dark gray ring)
//   onPick  called with a group when the reader clicks its dot, or anywhere in its column

const LEAD_PIECES = [
  { key: "p", name: "pawn", value: 1 },
  { key: "n", name: "knight", value: 3 },
  { key: "b", name: "bishop", value: 3 },
  { key: "r", name: "rook", value: 5 },
  { key: "q", name: "queen", value: 9 },
];
const LEAD_MAX = 9; // the data stops at 9 pawns, about a queen

const pieceValue = key => LEAD_PIECES.find(piece => piece.key === key).value;
const leadOf = taken => d3.sum(taken, pieceValue);

// a piece from js/pieces.js as a small svg (the black set, since the pieces you're up are the
// ones you took from your opponent)
function pieceIcon(key) {
  return `<svg viewBox="0 0 45 45" aria-hidden="true">${window.PIECE_SVG[key]}</svg>`;
}

// "a queen" for a lead that is exactly one piece's worth, or "4 pawns" otherwise
function leadName(lead) {
  if (lead === 1) return "a pawn";
  if (lead === 3) return "a piece (3 pawns)";
  if (lead === 5) return "a rook (5 pawns)";
  if (lead === 9) return "a queen (9 pawns)";
  return `${lead} pawns`;
}

function drawLeadPicker(box, taken, onChange) {
  const lead = leadOf(taken);
  // Rebuilding the buttons would drop keyboard focus, so remember which one had it (by its
  // data-focus name) and focus the same one again at the end.
  const focused = box.select("button:focus");
  const focusName = focused.empty() ? null : focused.attr("data-focus");
  box.selectAll("*").remove();

  // the first row: the pieces you're up, each one a button that gives it back, and the total
  const now = box.append("div").attr("class", "lead-now");
  now.append("span").text("You're up");
  const takenBox = now.append("span").attr("class", "lead-taken");
  takenBox.selectAll("button")
    .data(taken)
    .join("button")
    .attr("type", "button")
    .attr("title", key => `Give back the ${LEAD_PIECES.find(piece => piece.key === key).name}`)
    .attr("aria-label", key => `Give back the ${LEAD_PIECES.find(piece => piece.key === key).name}`)
    .attr("data-focus", (key, i) => "give-" + i)
    .html(pieceIcon)
    .on("click", (event, key) => {
      const i = taken.indexOf(key);
      onChange(taken.slice(0, i).concat(taken.slice(i + 1)));
    });
  if (taken.length === 0) takenBox.append("span").attr("class", "lead-none").text("nothing yet");
  // the total, once there is one ("You're up nothing yet" already says zero)
  if (lead > 0) now.append("span").attr("class", "lead-total").text(`+${lead}`);
  if (lead === LEAD_MAX) now.append("span").attr("class", "lead-none").text("(the most the data goes up to)");

  // the second row: a button for each piece (greyed out if it would go past 9), and Clear
  const add = box.append("div").attr("class", "buttons lead-add");
  add.append("span").text("Add a");
  add.selectAll("button.piece")
    .data(LEAD_PIECES)
    .join("button")
    .attr("type", "button")
    .attr("class", "piece")
    .attr("data-focus", piece => "add-" + piece.key)
    .attr("aria-label", piece => `Add a ${piece.name}, worth ${piece.value}`)
    // a greyed-out piece says why: it would take the lead past +9, where the data stops
    .attr("title", piece => (lead + piece.value > LEAD_MAX
      ? `A ${piece.name} would go past +9, the most the data goes up to`
      : `${piece.name}, worth ${piece.value}`))
    .property("disabled", piece => lead + piece.value > LEAD_MAX)
    .html(piece => `${pieceIcon(piece.key)}+${piece.value}`)
    .on("click", (event, piece) => onChange(taken.concat([piece.key])));
  add.append("button")
    .attr("type", "button")
    .attr("class", "clear")
    .attr("data-focus", "clear")
    .property("disabled", taken.length === 0)
    .text("Clear")
    .on("click", () => onChange([]));

  // focus the button that had it, or if that one is gone or greyed out now, the first one that works
  if (focusName !== null) {
    const same = box.select(`[data-focus="${focusName}"]`);
    const target = !same.empty() && !same.property("disabled") ? same : box.select("button:not(:disabled)");
    if (!target.empty()) target.node().focus();
  }
}

function leadSentence(data, lead) {
  if (lead === 0) return "Try a pawn first, then build up to a queen.";
  const at = group => data.leads[lead].rows.find(row => row.group === group).p;
  let text = `Under 800, players who got at least ${leadName(lead)} ahead still lost ` +
    `<b style="color:${groupColor(600, true)}">${pct(at(600))}</b> of those games, against ` +
    `<b style="color:${groupColor(2200, true)}">${pct(at(2200))}</b> at 2200 and up.`;
  // the chart's title compares a queen lead under 800 with a piece lead at 2200+, so at those two
  // leads the sentence makes the comparison too
  const queenLow = data.leads[9].rows.find(row => row.group === 600).p;
  const pieceHigh = data.leads[3].rows.find(row => row.group === 2200).p;
  if (lead === 9) text += ` A whole queen ahead under 800 is only a little safer than a single piece ahead at 2200 and up, which lost ${pct(pieceHigh)}.`;
  if (lead === 3) text += ` A single piece ahead at 2200 and up is only a little less safe than a whole queen ahead under 800, which lost ${pct(queenLow)}.`;
  if (you !== null && you !== 600 && you !== 2200) text += ` In your group, it was <b>${pct(at(you))}</b>.`;
  return text;
}

function drawLeadChart(box, data, lead, group, onPick) {
  const groups = data.meta.groups;

  // 1. Size
  const width = box.node().clientWidth;
  const height = 300;
  const narrow = width < 520; // a phone: short group names
  const margin = { top: 24, right: 12, bottom: 28, left: 40 };
  const plotWidth = width - margin.left - margin.right;
  const plotHeight = height - margin.top - margin.bottom;

  // 2. Scales: a spot per group, and 0% to 35% of players
  // (on a phone, a full step of room at the left, so each line's name fits before its first dot)
  const xScale = d3.scalePoint(groups, [0, plotWidth]).padding(narrow ? 1 : 0.5);
  const yScale = d3.scaleLinear([0, 0.35], [plotHeight, 0]);

  // 3. The frame: the svg, the axes, and empty layers for the lines. It's
  // only built the first time, or when the width changes, so a new lead can slide the line from
  // where it was instead of drawing it from scratch.
  let svg = box.select("svg");
  if (svg.empty() || Number(svg.attr("width")) !== width) {
    box.selectAll("*").remove();
    svg = box.append("svg").attr("width", width).attr("height", height);
    const frame = svg.append("g")
      .attr("class", "frame")
      .attr("transform", `translate(${margin.left},${margin.top})`);
    frame.append("g")
      .attr("class", "grid")
      .call(d3.axisLeft(yScale).tickValues([0, 0.1, 0.2, 0.3]).tickSize(-plotWidth).tickFormat(pct));
    frame.append("g")
      .attr("class", "x-axis")
      .attr("transform", `translate(0,${plotHeight})`)
      .call(d3.axisBottom(xScale).tickFormat(narrow ? shortName : groupName))
      .selectAll("text")
      .style("font-size", narrow ? "10px" : null);
    frame.append("g").attr("class", "other-leads");

    frame.append("g").attr("class", "lead-names");
    // a column per group that catches clicks anywhere above it, under the line so its dots still
    // show their tooltips
    frame.append("g").attr("class", "columns")
      .selectAll("rect")
      .data(groups)
      .join("rect")
      .attr("x", g => xScale(g) - xScale.step() / 2)
      .attr("width", xScale.step())
      .attr("height", plotHeight)
      .attr("fill", "transparent");
    frame.append("g").attr("class", "other-hits"); // wide invisible copies of the gray lines, for hovering
    frame.append("g").attr("class", "picked-lead");
    frame.append("g").attr("class", "compare"); // the point the chart's title compares against
    frame.append("text") // what the y-axis measures, over its top left like the game lines' note
      .attr("class", "axis-note")
      .attr("x", -margin.left)
      .attr("y", -10)
      .text("Share of players who still lost");
    frame.append("circle").attr("class", "picked-ring"); // the ring around the picked group's dot
  }
  const frame = svg.select(".frame");
  colorGroupTicks(frame.select(".x-axis"), xScale.step() < 30); // every other name hidden if they're under 30px apart

  // 4. Every other lead as a light gray line, for context: bigger leads sit lower
  const others = data.lead_pawns.filter(pawns => pawns !== lead); // data.lead_pawns is [1, 2, ... 9]
  const line = d3.line().x(row => xScale(row.group)).y(row => yScale(row.p));
  frame.select(".other-leads")
    .selectAll("path")
    .data(others.map(pawns => data.leads[pawns].rows))
    .join("path")
    .attr("d", line)
    .attr("fill", "none")
    .attr("stroke", "#c8c8c8") // darker than the #e6e6e6 grid lines, so they don't blend in
    .attr("stroke-width", 1.5);

  // Hovering near a gray line shows its number for the nearest group, so every line you can see
  // can be checked. The wide invisible copies catch the mouse, and a click on one still picks
  // the nearest group, like a click anywhere else in its column.
  const nearestGroup = event => {
    const [mouseX] = d3.pointer(event, frame.node());
    const i = Math.round((mouseX - xScale(groups[0])) / xScale.step());
    return groups[Math.max(0, Math.min(groups.length - 1, i))];
  };
  frame.select(".other-hits")
    .selectAll("path")
    .data(others)
    .join("path")
    .attr("d", pawns => line(data.leads[pawns].rows))
    .attr("fill", "none")
    .attr("stroke", "transparent")
    .attr("stroke-width", 12)
    .style("cursor", lead === 0 ? null : "pointer")
    .on("pointermove pointerdown", (event, pawns) => {
      const g = nearestGroup(event);
      const row = data.leads[pawns].rows.find(r => r.group === g);
      showTip(event, `<b>${groupLabel(g)}</b><br>Got at least ${leadName(pawns)} ahead and still lost: ${pct1(row.p)}<br>` +
        `<span class="tip-range">${rangeText(row, pct1)}, out of ${comma(row.n)} players</span>`);
    })
    .on("pointerleave", hideTipForMouse)
    .on("click", event => { if (lead > 0) onPick(nearestGroup(event)); });

  // each lead's size at the left end of its line, the picked one in bold black
  frame.select(".lead-names")
    .selectAll("text")
    .data(data.lead_pawns)
    .join("text")
    .attr("class", "halo")
    // clear of the ring around a picked dot (radius 9), and on a phone, of the axis's percentages too
    .attr("x", xScale(groups[0]) - (narrow ? 11 : 14))
    .attr("y", pawns => yScale(data.leads[pawns].rows[0].p) + 4)
    .attr("text-anchor", "end")
    .style("font-size", "11px")
    .style("font-weight", pawns => (pawns === lead ? 700 : 400))
    .attr("fill", pawns => (pawns === lead ? INK : GRAY_TEXT))
    .text(pawns => "+" + pawns);

  // 5. The picked lead, in black, with its dots, ranges, and values (nothing before a lead is set)
  const layer = frame.select(".picked-lead");
  const ring = frame.select(".picked-ring");
  frame.select(".columns").selectAll("rect")
    .style("cursor", lead === 0 ? null : "pointer")
    .on("click", (event, g) => { if (lead > 0) onPick(g); });
  // The chart's title compares a queen lead under 800 with a piece lead at 2200+. At those two
  // leads, the other side of the comparison (a point on a gray line) gets a circle and a label.
  const compare = lead === 9 ? { pawns: 3, group: 2200, text: "A piece ahead at 2200+" }
    : lead === 3 ? { pawns: 9, group: 600, text: "A queen ahead under 800" }
      : null;
  const compareLayer = frame.select(".compare");
  compareLayer.selectAll("*").remove();
  if (compare) {
    const cx = xScale(compare.group);
    const cy = yScale(data.leads[compare.pawns].rows.find(r => r.group === compare.group).p);
    compareLayer.append("circle")
      .attr("cx", cx).attr("cy", cy).attr("r", 4)
      .attr("fill", "#fff").attr("stroke", INK).attr("stroke-width", 1.5)
      .attr("pointer-events", "none");
    compareLayer.append("text")
      .attr("class", "halo")
      .attr("x", compare.group === 2200 ? cx - 9 : cx + 9) // inward from the chart's edge
      .attr("y", cy - 9)
      .attr("text-anchor", compare.group === 2200 ? "end" : "start")
      .style("font-size", "12px")
      .text(`${compare.text}: ${pct(data.leads[compare.pawns].rows.find(r => r.group === compare.group).p)}`);
  }

  if (lead === 0) {
    layer.selectAll("*").remove();
    ring.attr("r", 0); // no line yet: the sentence over the chart says to add a piece
    return;
  }
  drawShareLine(layer, data.leads[lead].rows, xScale, yScale, row =>
    `<b>${groupLabel(row.group)}</b><br>` +
    `Got at least ${leadName(lead)} ahead and still lost: ${pct1(row.p)}<br>` +
    `<span class="tip-range">${rangeText(row, pct1)}, out of ${comma(row.n)} players<br>` +
    `Click to see a real game</span>`);
  layer.selectAll("circle.share-dot")
    .style("cursor", "pointer")
    .on("click", (event, row) => onPick(row.group));

  // the ring around the picked group's dot, which slides with the line (or, if it was hidden,
  // shows up right on the dot instead of sliding in from the corner)
  const row = data.leads[lead].rows.find(r => r.group === group);
  if (!(Number(ring.attr("r")) > 0)) ring.attr("cx", xScale(group)).attr("cy", yScale(row.p));
  // (in dark gray, since black means the reader's own group)
  ring.attr("fill", "none")
    .attr("stroke", GRAY_TEXT)
    .attr("stroke-width", 1.5)
    .attr("pointer-events", "none")
    .attr("r", 9)
    .transition()
    .duration(450)
    .ease(d3.easeCubicInOut)
    .attr("cx", xScale(group))
    .attr("cy", yScale(row.p));
}

// The picked lead's share across the rating groups, as a line. Every group gets a dot in its
// color, the two ends and the reader's group also get their 95% range and their value, and
// hovering over a dot shows its numbers. Redrawing into the same layer slides the line, dots, and
// labels to their new spots when the reader changes the lead.
//   layer    the <g> to draw in
//   rows     one {group, p, moe, n} per group
//   xScale   gives each group's center, yScale gives a share's height
//   tipText  tipText(row) is the tooltip for a dot
function drawShareLine(layer, rows, xScale, yScale, tipText) {
  const radius = 4;
  const fontSize = 13;
  const t = layer.transition().duration(450).ease(d3.easeCubicInOut);
  const x = row => xScale(row.group);
  const line = d3.line().x(x).y(row => yScale(row.p));
  const marked = rows.filter(row => standsOut(row.group));

  // the 95% ranges, as thin vertical lines through the marked dots
  layer.selectAll("line.range")
    .data(marked, row => row.group)
    .join(enter => enter.append("line").attr("class", "range")
      .attr("y1", row => yScale(row.p - row.moe)).attr("y2", row => yScale(row.p + row.moe)))
    .attr("x1", x).attr("x2", x)
    .attr("stroke", row => groupColor(row.group))
    .attr("stroke-width", 1.5)
    .transition(t)
    .attr("y1", row => yScale(Math.max(0, row.p - row.moe)))
    .attr("y2", row => yScale(row.p + row.moe));

  // the line, then a dot on top of it for each group
  layer.selectAll("path.share-line")
    .data([rows])
    .join(enter => enter.append("path").attr("class", "share-line").attr("d", line))
    .attr("fill", "none")
    .attr("stroke", INK)
    .attr("stroke-width", 2)
    .transition(t)
    .attr("d", line);
  const dots = layer.selectAll("circle.share-dot")
    .data(rows, row => row.group)
    .join(enter => enter.append("circle").attr("class", "share-dot").attr("cy", row => yScale(row.p)))
    .attr("cx", x)
    .attr("r", row => (standsOut(row.group) ? radius + 1 : radius))
    .attr("fill", row => groupColor(row.group))
    .attr("stroke", "#fff")
    .attr("stroke-width", 1.5);
  dots.transition(t).attr("cy", row => yScale(row.p));
  addTooltip(dots, tipText);

  // the marked groups' values, just above their range
  layer.selectAll("text.share-value")
    .data(marked, row => row.group)
    .join(enter => enter.append("text").attr("class", "share-value label")
      .attr("y", row => yScale(row.p + row.moe) - 7))
    // the first group's value goes up and to the right of its dot, clear of the "+N" names at the
    // left end of the lines (the line runs downhill from there, so the spot is free)
    .attr("x", row => (row.group === rows[0].group ? x(row) + 6 : x(row)))
    .attr("text-anchor", row => (row.group === rows[0].group ? "start" : "middle"))
    .attr("fill", row => groupColor(row.group, true))
    .style("font-size", fontSize + "px")
    .text(row => pct(row.p))
    .transition(t)
    .attr("y", row => yScale(row.p + row.moe) - 7);
}
