// Small pieces every chart uses: number formats, names for the rating groups, the colors, the
// reader's own group, and the hover tooltip.

// Number formats. d3.format turns a number into text.
const pct = d3.format(".0%");   // 0.4356 -> "44%"
const pct1 = d3.format(".1%");  // 0.4356 -> "43.6%"
const comma = d3.format(",");   // 37130 -> "37,130"

const INK = "#121212"; // the near-black used for lines, dots, and labels

// The rating groups are stored as numbers: 600, 800, 1000, ... 2200. Group 600 holds everyone
// under 800 and group 2200 holds everyone 2200 and up, so those two get special names.
function groupName(group) {
  if (group === 600) return "Under 800";
  if (group === 2200) return "2200+";
  return String(group);
}

// A shorter name for tick labels on a phone.
function shortName(group) {
  if (group === 600) return "<800";
  return groupName(group);
}

// The colors every chart shares (Dec 1 rework). The two ends of the ladder always have the same
// colors, the reader's own group is black, and the groups in between are gray. Orange always
// means blunders. Every color used for text is at least 4.5 to 1 on white.
const LOW_COLOR = "#7b3fa0";   // under 800 (purple)
const HIGH_COLOR = "#1b7a5a";  // 2200+ (green)
const GRAY = "#c4c4c4";        // the groups in between, for lines and dots
const GRAY_TEXT = "#767676";   // the same groups, for text
const BLUNDER_COLOR = "#c4501f";

// What the reader picked in "My rating" (a group number, or null before they pick one). Every
// chart reads it, and main.js redraws them all when it changes.
let you = null;

// The color for a group's line, dot, or label
function groupColor(group, forText) {
  if (group === you) return INK;
  if (group === 600) return LOW_COLOR;
  if (group === 2200) return HIGH_COLOR;
  return forText ? GRAY_TEXT : GRAY;
}

// "Under 800", or "Under 800 (you)" for the reader's own group
function groupLabel(group) {
  return groupName(group) + (group === you ? " (you)" : "");
}

// The groups that get their color, labels, and ranges drawn: the two ends and the reader's own
function standsOut(group) {
  return group === 600 || group === 2200 || group === you;
}

// "95% range 37% to 40%" for a {p, moe}, never going below 0. format is pct or pct1.
function rangeText(d, format) {
  return `95% range ${format(Math.max(0, d.p - d.moe))} to ${format(d.p + d.moe)}`;
}

// The tooltip is one <div id="tip"> at the bottom of the page. showTip fills it in and moves it
// next to the mouse (or finger), and hideTip hides it again.
const tip = d3.select("#tip");

function showTip(event, html) {
  // Fill it in at the screen's left edge first, so its size is measured with the whole width of
  // the screen to fit in. (On a phone, a long line wraps instead of running off the screen.)
  tip.html(html).style("left", "0px").style("top", "0px").style("opacity", 1);
  const tipWidth = tip.node().offsetWidth;
  const tipHeight = tip.node().offsetHeight;
  const edge = 8; // the smallest gap to leave between the tooltip and the edge of the screen

  // below and to the right of the pointer, or to the left if it would run off the right side
  let left = event.clientX + 12;
  if (left + tipWidth > window.innerWidth - edge) left = event.clientX - tipWidth - 12;
  // on a phone it can be too wide for either side, so slide it back onto the screen
  left = Math.max(edge, Math.min(left, window.innerWidth - tipWidth - edge));
  // above the pointer if it would run off the bottom
  let top = event.clientY + 12;
  if (top + tipHeight > window.innerHeight - edge) top = event.clientY - tipHeight - 12;
  tip.style("left", left + "px").style("top", Math.max(edge, top) + "px");
}

function hideTip() {
  tip.style("opacity", 0);
}

// A mouse hides the tooltip by leaving the mark. A finger can't: the browser says the finger
// "left" as soon as it lifts, so on a phone the tooltip stays up until the next tap or scroll.
function hideTipForMouse(event) {
  if (event.pointerType === "mouse") hideTip();
}

addEventListener("scroll", hideTip);
// Any tap or click hides the tooltip first. This listener runs before the marks' own (the `true`
// makes it run on the way down to the mark), so a tap on another mark then shows that one's.
addEventListener("pointerdown", hideTip, true);

// Show a tooltip over each mark in a selection. html(d) returns the tooltip's text for a mark's
// data. pointermove covers a mouse, and pointerdown covers a tap on a phone.
function addTooltip(marks, html) {
  marks
    .on("pointermove pointerdown", (event, d) => showTip(event, html(d)))
    .on("pointerleave", hideTipForMouse);
}

// Color the rating-group names under a chart: the two ends in their colors and the reader's group
// in bold black. (.style, not .attr, since style.css sets every tick label's color and a stylesheet
// beats an attribute.)
function colorGroupTicks(axis, crowded = false) {
  axis.selectAll("text")
    .style("fill", group => groupColor(group, true))
    .style("font-weight", group => (standsOut(group) ? 700 : 400))
    // on a very narrow screen, nine names don't fit, so every other one is hidden (the two ends
    // and the reader's group always stay)
    .style("display", (group, i) => (crowded && i % 2 === 1 && !standsOut(group) ? "none" : null));
}
