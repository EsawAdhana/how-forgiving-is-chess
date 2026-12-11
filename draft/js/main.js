// Loads the data, fills in the numbers in the text, and draws every chart. Each chart's own file
// says how it's drawn; this file says where each one goes and keeps track of what the reader has
// picked.

let draftData = null; // data/draft.json: the numbers behind the text and charts
let ledeData = null;  // data/lede.json: the two lede games, move by move
let examplesData = null; // data/examples.json: the real games under v1 and v2

// What the reader has picked. Clicking changes one of these, then redraws that chart. (The
// reader's own rating group, `you`, lives in helpers.js, since every chart reads it.)
const picked = {
  after: "back",    // v1: the kind of reply at the bottom of the bars
  afterGroup: 2200, // v1: the group whose real blunder shows under the bars (2200+ to start, since
                    //     the lede already shows one from under 800)
  lead: ["q"],      // v2: the pieces the reader is up (a queen to start, the lead the chart's title
                    //     is about, which the reader can then change)
  leadGroup: 600,   // v2: the group whose real game shows under the lines
};
const gameStates = []; // v0: the move on each game's board, as {ply}
// v1 and v2: which of a bar's or dot's 3 real games is showing, and the move on its board
const exampleStates = { after: { shown: 0 }, lead: { shown: 0 } };

// v0: the two lede games side by side, one <div class="game"> for each
function drawGames() {
  const boxes = d3.select("#v0 .games")
    .selectAll(".game")
    .data(ledeData.games)
    .join("div")
    .attr("class", "game");
  boxes.each(function (game, i) {
    // inside .each, `this` is the game's <div>
    drawGameChart(d3.select(this), game, gameStates[i]);
  });
}

// v1: a button for each kind of reply, the bars, and a real blunder under them
function drawAfter() {
  const figure = d3.select("#v1");
  figure.select(".buttons")
    .selectAll("button")
    .data(AFTER_ORDER)
    .join("button")
    .attr("type", "button")
    // a square of the kind's color before its name, so the buttons double as the key (on a
    // phone, the names on the right of the bars don't fit)
    .html(kind => `<span class="swatch" style="background:${AFTER_COLORS[kind]}"></span>${AFTER_NAMES[kind]}`)
    .classed("on", kind => kind === picked.after) // underlines the picked one
    .attr("aria-pressed", kind => kind === picked.after)
    .on("click", (event, kind) => pickAfter(kind));
  drawAfterChart(figure.select(".chart:not(.example)"), draftData, picked.after, picked.afterGroup, pickAfter);
  if (examplesData) drawAfterExample(figure.select(".example"), examplesData, picked.afterGroup, picked.after, exampleStates.after, drawAfter);
}

// a kind button picks just the kind, and a click on a bar picks the kind and the group
function pickAfter(kind, group = picked.afterGroup) {
  picked.after = kind;
  picked.afterGroup = group;
  exampleStates.after.shown = 0;
  drawAfter();
}

// v2: the piece buttons, the sentence for the lead they add up to, the chart, and a real game
// under it
function drawLead() {
  const figure = d3.select("#v2");
  drawLeadPicker(figure.select(".lead-picker"), picked.lead, taken => {
    picked.lead = taken;
    exampleStates.lead.shown = 0;
    drawLead();
  });
  const lead = leadOf(picked.lead);
  figure.select(".lead-text").html(leadSentence(draftData, lead));
  drawLeadChart(figure.select(".chart:not(.example)"), draftData, lead, picked.leadGroup, group => {
    picked.leadGroup = group;
    exampleStates.lead.shown = 0;
    drawLead();
  });
  if (examplesData) drawLeadExample(figure.select(".example"), examplesData, picked.leadGroup, lead, exampleStates.lead, drawLead);
}

// The "My rating" menu near the top. Picking a rating sets `you` and redraws every chart with
// the reader's group in black, and the real games under v1 and v2 switch to the reader's group.
// The 600 and 2200 groups are called "Under 800" and "2200+" in the menu.
function drawRatingMenu() {
  const options = [{ value: "", text: "Pick your rating" }].concat(
    // each group is 200 points wide, by the two players' average rating
    draftData.meta.groups.map(group => ({
      value: String(group),
      text: group === 600 ? "Under 800" : group === 2200 ? "2200 and up" : `${group} to ${group + 199}`,
    })));
  const menu = d3.select(".you-pick");
  menu.selectAll("option")
    .data(options)
    .join("option")
    .attr("value", d => d.value)
    .text(d => d.text);
  menu.property("value", you === null ? "" : String(you))
    .on("change", function () {
      you = this.value === "" ? null : Number(this.value);
      if (you !== null) {
        picked.afterGroup = you;
        picked.leadGroup = you;
        exampleStates.after.shown = 0;
        exampleStates.lead.shown = 0;
      }
      fillFacts(draftData);
      drawAll();
    });
}

function drawAll() {
  if (!draftData) return; // the data hasn't loaded yet
  drawGames();
  drawAfter();
  drawLead();
}

// The standalone page (dist/index.html) has the data built in as window.EMBED. Otherwise, fetch
// the three JSON files. The page still works without the real games (examples.json), just with
// nothing under v1 and v2, but it needs the other two.
let loading;
if (window.EMBED) {
  loading = Promise.resolve(window.EMBED);
} else {
  loading = Promise.all([
    d3.json("data/draft.json"),
    d3.json("data/lede.json"),
    d3.json("data/examples.json").catch(() => null),
  ]).then(files => ({ draft: files[0], lede: files[1], examples: files[2] }));
}
loading.then(loaded => {
  draftData = loaded.draft;
  ledeData = loaded.lede;
  examplesData = loaded.examples;
  // each game starts on its key move: the blunder answered by a blunder, or the loser's one blunder
  ledeData.games.forEach(game => gameStates.push({ ply: keyPly(game) }));
  drawRatingMenu();
  fillFacts(draftData);
  drawAll();
}).catch(error => {
  // if the data didn't load (or opening index.html straight from disk blocked it), say so at the
  // top of the article instead of leaving blanks
  console.error(error);
  d3.select(".page").insert("p", ":first-child")
    .attr("class", "load-error")
    .text("The charts and numbers on this page couldn't load. Try reloading the page.");
});

// Redraw at the new width when the window is resized, once resizing pauses for 150ms. A phone's
// toolbar hiding while you scroll changes only the height, so that doesn't redraw anything.
let resizeTimer;
let lastWidth = innerWidth;
addEventListener("resize", () => {
  if (innerWidth === lastWidth) return;
  lastWidth = innerWidth;
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(drawAll, 150);
});
