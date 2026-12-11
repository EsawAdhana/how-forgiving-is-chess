// Fills in the numbers in the article text. Each <span data-fact="name"> in index.html gets the
// value with that name below, e.g. <span data-fact="crush_lo"></span> becomes "26%", the share of
// decisive under-800 games where the loser once had a 90%+ chance of winning.

// "a and b", or "a, b, and c"
function listText(items) {
  if (items.length < 3) return items.join(" and ");
  return items.slice(0, -1).join(", ") + ", and " + items[items.length - 1];
}

// The days the games were played on, as words: "the first day of each month from January to
// October 2026" when there are many, or "January 1 and February 1, 2026" when there are a few.
function dateText(dates) {
  const days = dates.map(s => new Date(s.replaceAll(".", "-") + "T12:00")); // "2026.01.01" -> a Date
  const month = day => day.toLocaleString("en-US", { month: "long" });
  const year = days[0].getFullYear();
  if (days.length > 3) {
    return `the first day of each month from ${month(days[0])} to ${month(days[days.length - 1])} ${year}`;
  }
  return listText(days.map(day => month(day) + " 1")) + ", " + year;
}

function fillFacts(data) {
  // one group's value in a block of the data, e.g. at(data.mate1, 600) is the under-800 share
  const at = (block, group) => block.rows.find(row => row.group === group).p;
  // "smallest to largest" count behind any group, for the source notes
  const countRange = rows => comma(d3.min(rows, row => row.n)) + " to " + comma(d3.max(rows, row => row.n));

  // Blunder pressure (close games only, moves 25 and later). Find the groups where moves made
  // with under 30 seconds left are clearly more often blunders than moves made with over 5
  // minutes left, meaning their 95% ranges don't overlap. A group with only a few rushed moves
  // has a wide range, so it never makes the list.
  const clockLabels = data.clock_labels;
  const fastLabel = clockLabels[0];                     // under 30s left
  const slowLabel = clockLabels[clockLabels.length - 1]; // over 5 min left
  const clearlyWorse = block => data.meta.groups.filter(group => {
    const a = block[fastLabel].rows.find(row => row.group === group);
    const b = block[slowLabel].rows.find(row => row.group === group);
    return a.p - b.p > a.moe + b.moe;
  });
  const lateWorse = clearlyWorse(data.pressure);

  // "Gave some back" is about the same in every group: the lowest and highest share
  const some = data.after.some.rows.map(row => row.p);

  // Each decisive game's lost-for-good move (data.one_move counts the games that had one) out of
  // all decisive games (data.swings.crushing counts those), so 1 minus that is the share that had none
  const noLostMove = data.one_move.rows.map((row, i) => 1 - row.n / data.swings.crushing.rows[i].n);

  // the share of the clock check's moves made with under 30 seconds left, in one group
  const fastShare = group => {
    const count = label => data.pressure[label].rows.find(row => row.group === group).n;
    return count(fastLabel) / d3.sum(data.clock_labels, count);
  };

  const facts = {
    // about the data
    n_games: comma(data.meta.n_matched),
    sf_games: comma(data.meta.sf_games),
    dates: dateText(data.meta.dates),
    sf_cell_max: comma(data.meta.sf_cell_max), // games per group in the engine sample
    sf_cell_min: comma(data.meta.sf_cell_min), // the smallest group (the same as the rest when they're equal)
    // games per group: "5,000" when every group is the same size, "about 5,400" otherwise
    sf_per: data.meta.sf_cell_min === data.meta.sf_cell_max ? comma(data.meta.sf_cell_max)
      : "about " + comma(Math.round(data.meta.sf_cell_max / 100) * 100),
    // 1. how often the loser had it won
    crush_lo: pct(at(data.swings.crushing, 600)),
    crush_hi: pct(at(data.swings.crushing, 2200)),
    wb_hi: pct(at(data.swings.winner_blundered, 2200)),
    // 2. right after a blunder (and how often a move is a blunder at all)
    bl_lo: pct(at(data.blunders, 600)),
    bl_hi: pct(at(data.blunders, 2200)),
    back_lo: pct(at(data.after.back, 600)),
    back_hi: pct(at(data.after.back, 2200)),
    bc_lo: pct(at(data.after_close, 600)),
    bc_hi: pct(at(data.after_close, 2200)),
    some_lo: pct(d3.min(some)),
    some_hi: pct(d3.max(some)),
    after_n: countRange(data.after.back.rows),
    // 3. how big a lead is safe
    q_lo: pct(at(data.leads["9"], 600)),
    lead_n9: countRange(data.leads["9"].rows),
    lead_n1: countRange(data.leads["1"].rows),
    p3_hi: pct(at(data.leads["3"], 2200)),
    rs_lo: pct(at(data.endings.resignation, 600)),
    rs_hi: pct(at(data.endings.resignation, 2200)),
    m1_lo: pct(at(data.mate1, 600)),
    m1_hi: pct(at(data.mate1, 2200)),
    m1_800: pct(at(data.mate1, 800)),
    // 4. how strong players lose: in one move, and the clock (the clock check is text only)
    // the decisive games with no lost-for-good move at all, the lowest and highest share by group
    none_lo: pct(d3.min(noLostMove)),
    none_hi: pct(d3.max(noLostMove)),
    om_lo: pct(at(data.one_move, 600)),
    om_hi: pct(at(data.one_move, 2200)),
    late_move: String(data.late_move),
    // how many of those late, close moves were made with under 30 seconds left
    tt_lo: pct(fastShare(600)),
    tt_hi: pct(fastShare(2200)),
    pr_fast: pct1(at(data.pressure[fastLabel], 2200)),
    pr_slow: pct1(at(data.pressure[slowLabel], 2200)),
    // "only the 1800 and 2200+ groups": the groups where moves with under 30 seconds left were
    // clearly more often blunders than moves with over 5 minutes left ("no group" if none)
    pr_worse: lateWorse.length === 0 ? "no group"
      : "only the " + listText(lateWorse.map(groupName)) + (lateWorse.length === 1 ? " group" : " groups"),
    // the looser check in About the data: counting every position, including the moment right
    // after the opponent's blunder
    lo_crush_lo: pct(at(data.loose.crushing, 600)),
    lo_crush_hi: pct(at(data.loose.crushing, 2200)),
  };

  document.querySelectorAll("[data-fact]").forEach(span => {
    span.textContent = facts[span.dataset.fact];
  });
  // with the numbers in, keep each paragraph from ending on a line with a word or two
  document.querySelectorAll(".page > p, .guided > p, .chart-sub, .note, .methods p, .reading-guide p")
    .forEach(block => keepLastWords(block));

  // The sentence at the end about the reader's own group. It stays hidden until they pick one.
  const youText = document.getElementById("you-text");
  if (youText) {
    youText.hidden = you === null;
    if (you !== null) {
      // groups are 200 points wide by the two players' average rating, so 1400 is 1400 to 1599
      const name = you === 600 ? "under 800" : you === 2200 ? "2200 and up" : `${you} to ${you + 199}`;
      youText.textContent =
        `In your group, games where the two players average ${name}, the loser once had a 90%+ chance in ${pct(at(data.swings.crushing, you))} of decisive games, ` +
        `${pct(at(data.after.back, you))} of blunders got a blunder right back, ` +
        `${pct(at(data.leads["9"], you))} of players who got a queen ahead still lost, ` +
        `and ${pct(at(data.mate1, you))} of first chances at a mate in one were missed.`;
      keepLastWords(youText);
    }
  }
}

// Keeps the last three words of a paragraph on one line, so it never ends on a line holding just
// "its line." or "later." (text-wrap: pretty in style.css does this in Safari, but Chrome's only
// stops a single word.) It swaps the last two spaces for no-break spaces, or just the last one if
// three words would make a chunk over 28 characters, too long to sit well on a phone. Spaces it
// already swapped count as swapped, so running it again changes nothing.
function keepLastWords(block, words = 3, maxChars = 28) {
  const texts = [];
  const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) texts.push(walker.currentNode);
  const gaps = []; // the last few spaces between words: [text node, index], from the end
  let chars = 0;
  let started = false; // false while still in the whitespace after the last word
  let afterSpace = false; // the character to the right was a space (a run of spaces is one gap)
  for (let t = texts.length - 1; t >= 0 && gaps.length < words - 1; t--) {
    const text = texts[t].data;
    for (let i = text.length - 1; i >= 0 && gaps.length < words - 1; i--) {
      const space = /\s/.test(text[i]);
      if (!space) started = true;
      else if (started && !afterSpace) gaps.push({ node: texts[t], i, chars });
      afterSpace = space;
      if (started) chars++;
    }
  }
  // drop the furthest gap if keeping it would bind too long a chunk
  while (gaps.length && gaps[gaps.length - 1].chars > maxChars) gaps.pop();
  gaps.forEach(({ node, i }) => {
    if (node.data[i] !== "\u00a0") node.data = node.data.slice(0, i) + "\u00a0" + node.data.slice(i + 1);
  });
}
