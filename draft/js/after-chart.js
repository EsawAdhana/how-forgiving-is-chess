// v1: what happens right after a blunder, as stacked bars. There's one bar per rating group, made
// of every blunder in that group, split by what the blunderer's opponent did with the very next
// move: blundered right back, gave some of it back, or kept it. The picked kind sits at the
// bottom of every bar, so its share is easy to compare across groups, and the other kinds stack
// above it. Picking a different kind slides the bars into their new order. Clicking a segment
// also picks its group, and the real game below the chart (examples.js) shows a blunder of that
// kind from that group, so the picked group's bar gets a dark gray outline.
//
// (Adapted from the "how games end" chart in the Nov 29 draft.)
//
// drawAfterChart(box, data, picked, group, onPick)
//   data    the contents of data/draft.json. data.after.back.rows holds one {group, p, moe, n}
//           per group: the share of blunders answered with a blunder right back, and so on.
//   picked  the kind at the bottom: "back", "some", or "kept"
//   group   the group whose real game is showing below the chart
//   onPick  called with a kind and a group when a segment is clicked
const AFTER_ORDER = ["back", "some", "kept"];
const AFTER_NAMES = { back: "Blundered right back", some: "Gave some back", kept: "Kept it" };
// The three kinds are ordered (the reply cost 15+ points, 5 to 15, or under 5), so they get lighter
// in that order, with a different color name each (Lec11, "Color", p.38 and p.44). Orange means
// blunders, so a blunder right back is the page's orange. A smaller mistake is a light orange, and
// keeping it is a light blue, the two light ends of ColorBrewer's red-blue scheme (RdBu). None of
// them is gray, which means the in-between rating groups everywhere else on the page.
const AFTER_COLORS = { back: BLUNDER_COLOR, some: "#f4a582", kept: "#d1e5f0" };
// what each kind means, for the tooltip
const AFTER_MEANING = {
  back: "the reply cost the opponent 15+ points of their own chance",
  some: "the reply cost the opponent 5 to 15 points",
  kept: "the reply cost the opponent under 5 points",
};

function drawAfterChart(box, data, picked, group, onPick) {
  const groups = data.meta.groups;

  // 1. Size
  const width = box.node().clientWidth;
  const height = 280;
  const narrow = width < 520; // a phone: short group names and no kind names on the right
  // on the right, room for "Blundered right back 19%", and on top, for the axis note
  const margin = { top: 28, right: narrow ? 8 : 178, bottom: 28, left: 40 };
  const plotWidth = width - margin.left - margin.right;
  const plotHeight = height - margin.top - margin.bottom;

  // 2. Scales
  const xScale = d3.scaleBand(groups, [0, plotWidth]).padding(0.22); // one slot per bar
  const yScale = d3.scaleLinear([0, 1], [plotHeight, 0]);            // 0% to 100% of blunders

  // 3. The frame: the svg, the axes, and empty layers for the bars, ranges, and labels. It's
  // only built the first time, or when the width changes. Picking a new kind reuses it, so
  // the bars can slide from where they were instead of being drawn from scratch.
  let svg = box.select("svg");
  if (svg.empty() || Number(svg.attr("width")) !== width) {
    box.selectAll("*").remove();
    svg = box.append("svg")
      .attr("width", width)
      .attr("height", height);
    const frame = svg.append("g")
      .attr("class", "frame")
      .attr("transform", `translate(${margin.left},${margin.top})`);
    frame.append("g")
      .attr("class", "grid")
      .call(d3.axisLeft(yScale).tickValues([0, 0.25, 0.5, 0.75, 1]).tickSize(-plotWidth).tickFormat(pct));
    frame.append("g")
      .attr("class", "x-axis")
      .attr("transform", `translate(0,${plotHeight})`)
      .call(d3.axisBottom(xScale).tickFormat(narrow ? shortName : groupName))
      .selectAll("text")
      .style("font-size", narrow ? "10px" : null);
    frame.append("g").attr("class", "bars");
    frame.append("text") // what the y-axis measures, over its top left like the game lines' note
      .attr("class", "axis-note")
      .attr("x", -margin.left)
      .attr("y", -12)
      .text("Share of each group's blunders");
    frame.append("rect").attr("class", "picked-bar"); // the outline around the picked group's bar
    frame.append("g").attr("class", "ranges");
    frame.append("g").attr("class", "bar-labels");
  }
  const frame = svg.select(".frame");
  // the two ends in their colors, the reader's group in black (and every other name hidden when
  // the bars are under 30px apart)
  colorGroupTicks(frame.select(".x-axis"), xScale.step() < 30);

  // 4. Stack the segments. For each group, start at 0 and pile the kinds on top of each other,
  // picked one first. Each segment remembers where it starts (y0) and ends (y1), so with
  // "back" picked, a group's "back" segment runs from 0 to its share, the next segment from
  // there up by its share, and so on up to 1.
  const order = [picked].concat(AFTER_ORDER.filter(kind => kind !== picked));
  const segments = [];
  groups.forEach((group, i) => {
    let y0 = 0;
    order.forEach(kind => {
      const row = data.after[kind].rows[i]; // {p, moe, n} for this kind and group
      segments.push({ kind: kind, group: group, p: row.p, moe: row.moe, n: row.n, y0: y0, y1: y0 + row.p });
      y0 += row.p;
    });
  });

  // every change below animates over 550 milliseconds
  const t = d3.transition().duration(550).ease(d3.easeCubicInOut);

  // 5. Bars. The key (kind + group, like "back-600") tells D3 which rect from the last draw
  // belongs to which segment now, so each rect slides to its new spot. A new rect starts flat at
  // the bottom of the chart and grows up from there.
  const bars = frame.select(".bars")
    .selectAll("rect")
    .data(segments, d => d.kind + "-" + d.group)
    .join(enter => enter.append("rect").attr("y", plotHeight).attr("height", 0))
    .attr("x", d => xScale(d.group))
    .attr("width", xScale.bandwidth())
    .attr("fill", d => AFTER_COLORS[d.kind])
    .style("cursor", "pointer")
    .on("click", (event, d) => onPick(d.kind, d.group));
  addTooltip(bars, d =>
    `<b>${AFTER_NAMES[d.kind]}, ${groupLabel(d.group)}</b><br>` +
    `${pct1(d.p)} of blunders (${rangeText(d, pct1)}):<br>` +
    `${AFTER_MEANING[d.kind]}<br>` +
    `${comma(d.n)} blunders<br>` +
    `<span class="tip-range">Click to see a real one</span>`);
  // the picked kind's segments slide over the others instead of behind them
  bars.filter(d => d.kind === picked).raise();
  bars.transition(t)
    .attr("y", d => yScale(d.y1) + 1) // 1px in from each end leaves a 2px white gap between segments
    .attr("height", d => Math.max(0, yScale(d.y0) - yScale(d.y1) - 2));

  // the outline around the picked group's bar, 2px out from it on every side
  // (the first time, it starts on its bar instead of sliding in from the left)
  const outline = frame.select(".picked-bar");
  if (outline.attr("x") === null) outline.attr("x", xScale(group) - 2);
  outline
    .attr("fill", "none")
    .attr("stroke", GRAY_TEXT) // dark gray, since black means the reader's own group
    .attr("stroke-width", 1.5)
    .attr("pointer-events", "none")
    .attr("y", yScale(1) - 2)
    .attr("height", plotHeight + 4 - yScale(1))
    .attr("width", xScale.bandwidth() + 4)
    .transition(t)
    .attr("x", xScale(group) - 2);

  // 6. The picked kind's 95% range: a thin black line at the top of each of its bars
  const pickedSegments = segments.filter(d => d.kind === picked);
  frame.select(".ranges")
    .selectAll("line")
    .data(pickedSegments, d => d.group)
    .join(enter => enter.append("line").attr("y1", d => yScale(d.p)).attr("y2", d => yScale(d.p)))
    .attr("x1", d => xScale(d.group) + xScale.bandwidth() / 2)
    .attr("x2", d => xScale(d.group) + xScale.bandwidth() / 2)
    .attr("stroke", INK)
    .attr("stroke-width", 1.5)
    .transition(t)
    .attr("y1", d => yScale(d.p - d.moe))
    .attr("y2", d => yScale(d.p + d.moe));

  // 7. Labels. The picked kind's share goes inside the top of its segment, white on orange and
  // black on the light colors (on a phone, only on the two ends, the reader's group, and the outlined bar,
  // since the rest don't fit). If there's room, the outlined bar's three kinds are listed to the
  // right of the chart under the bar's name, top to bottom in the order they're stacked. (They
  // aren't lined up with the segments, which would put them next to the 2200+ bar instead.)
  const labeled = narrow ? pickedSegments.filter(d => standsOut(d.group) || d.group === group) : pickedSegments;
  const labels = labeled.map(d => ({
    key: "value-" + d.kind + "-" + d.group, // a new kind gets new labels, which fade in
    x: xScale(d.group) + xScale.bandwidth() / 2,
    y: yScale(d.y1) + (narrow ? 14 : 16),
    anchor: "middle",
    text: pct(d.p),
    bold: standsOut(d.group) || d.group === group,
    inside: true,
    fill: d.kind === "back" ? "#fff" : INK,
  }));
  if (!narrow) {
    labels.push({
      key: "bar-name",
      x: plotWidth + 8,
      y: 10,
      anchor: "start",
      text: group === 600 ? "The under-800 bar" : `The ${groupName(group)} bar`,
      bold: true,
      fill: INK,
    });
    segments.filter(d => d.group === group).reverse().forEach((d, i) => {
      labels.push({
        key: "name-" + d.kind,
        x: plotWidth + 8,
        y: 34 + i * 20,
        anchor: "start",
        text: AFTER_NAMES[d.kind] + " " + pct(d.p),
        bold: d.kind === picked,
        fill: INK,
      });
    });
  }
  // a new label starts where it ends up, so it doesn't fly in from the corner
  frame.select(".bar-labels")
    .selectAll("text")
    .data(labels, d => d.key)
    .join(enter => enter.append("text").attr("x", d => d.x).attr("y", d => d.y).attr("opacity", 0))
    .attr("class", d => (d.inside ? "label inside" : "label"))
    .attr("text-anchor", d => d.anchor)
    .attr("fill", d => d.fill)
    .style("font-size", d => (d.inside && narrow ? "11px" : null))
    .style("font-weight", d => (d.bold ? 700 : 400)) // .style, since .label in style.css sets bold
    .text(d => d.text)
    .transition(t)
    .attr("x", d => d.x)
    .attr("y", d => d.y)
    .attr("opacity", 1);
}
