// Runs inside Penpot's plugin sandbox. It opens the panel; what the panel does goes to the
// local doctor service it is served from. One button works on the drawing itself: Recalculate.
let fileName = "";
try {
  fileName = (penpot.currentFile && penpot.currentFile.name) || "";
} catch (err) {
  fileName = ""; // an older plugin API without currentFile: the service falls back to its default file
}

// Penpot's server stores what a script writes, but only an open editor lays things out: after
// an API write a list keeps its old height until something touches it. Setting a layout to the
// value it already has is such a touch, and it changes no value, no token and no override.
// (Hiding and showing works for one frame; for many at once the lists collapse to their padding.)
// scripts/penpot-recalc.py runs this very function in a headless editor, so keep it self-contained.
/* recalculate:begin */
async function recalculate(ctx, onlySelected, tell) {
  const seen = (shape) => (shape.children || []).filter((c) => !c.hidden);
  const fits = (shape) => [shape.flex.horizontalSizing, shape.flex.verticalSizing].map((v) => v === "auto" || v === "fit-content");
  // A frame that fits its content while all of its content fills the frame: nobody says how
  // big it is. It keeps its stored size until it is laid out, then it falls to its padding.
  const hollow = (shape) => {
    const kids = seen(shape).filter((c) => c.layoutChild && !c.layoutChild.absolute);
    const [wide, high] = fits(shape);
    return kids.length > 0 && ((wide && kids.every((c) => c.layoutChild.horizontalSizing === "fill"))
      || (high && kids.every((c) => c.layoutChild.verticalSizing === "fill")));
  };
  const levels = []; // the layouts that fit their content, by depth: their sizes are the ones that go stale
  const skipped = [];
  const roots = onlySelected && ctx.selection.length ? ctx.selection : ctx.currentPage.root.children;
  for (const root of roots) {
    const found = [];
    const traps = [];
    const walk = (shape, depth) => {
      if (shape.hidden) return;
      if (shape.type === "board" && shape.flex) {
        if (hollow(shape)) traps.push(shape.name);
        if (fits(shape).includes(true)) found.push([depth, shape]);
      }
      for (const child of shape.children || []) walk(child, depth + 1);
    };
    walk(root, 0);
    if (traps.length) skipped.push({ name: root.name, traps });
    else found.forEach(([depth, shape]) => (levels[depth] = levels[depth] || []).push(shape));
  }
  const all = levels.reduce((n, level) => n + (level ? level.length : 0), 0);
  let done = 0;
  for (const level of levels.reverse()) { // inner ones first, and each level laid out before the next
    if (!level) continue;
    for (const shape of level) shape.flex.alignItems = shape.flex.alignItems;
    done += level.length;
    if (tell) tell(done, all);
    await new Promise((r) => setTimeout(r, 800));
  }
  return { count: done, skipped };
}
/* recalculate:end */

penpot.ui.open(
  "mora02 doctor",
  `index.html?theme=${encodeURIComponent(penpot.theme || "dark")}&file=${encodeURIComponent(fileName)}`,
  { width: 380, height: 640 }
);
penpot.on("themechange", (theme) => {
  penpot.ui.sendMessage({ type: "theme", theme });
});
// Only what is selected: on a whole page of screens Penpot also re-reads frames whose stored
// size is no longer what their settings say, and those would change along with the broken one.
penpot.ui.onMessage(async (message) => {
  if (!message || message.type !== "recalculate") return;
  const answer = (rest) => penpot.ui.sendMessage({ type: "recalculated", ...rest });
  try {
    const chosen = [...penpot.selection];
    if (!chosen.length) return answer({ error: "Nothing is selected. Click the broken list, or its whole board, then press Recalculate again." });
    const sizes = () => {
      const all = new Map();
      const walk = (s) => { all.set(s.id, [s.name, Math.round(s.width), Math.round(s.height)]); (s.children || []).forEach(walk); };
      chosen.forEach(walk);
      return all;
    };
    const before = sizes();
    const result = await recalculate(penpot, true, (done, all) => penpot.ui.sendMessage({ type: "recalculating", done, all }));
    // a board that stays empty is drawn anew when it is hidden and shown; only whole boards, one by one
    for (const shape of chosen.filter((s) => s.type === "board" && penpot.currentPage.root.children.some((b) => b.id === s.id))) {
      shape.hidden = true;
      await new Promise((r) => setTimeout(r, 400));
      shape.hidden = false;
    }
    await new Promise((r) => setTimeout(r, 1000));
    const after = sizes();
    const changed = [...before].filter(([id, b]) => after.has(id) && (b[1] !== after.get(id)[1] || b[2] !== after.get(id)[2]))
      .map(([id, b]) => `${b[0]}: ${b[1]} x ${b[2]} -> ${after.get(id)[1]} x ${after.get(id)[2]}`);
    answer({ ...result, changed });
  } catch (err) {
    answer({ error: String((err && err.message) || err) });
  }
});
