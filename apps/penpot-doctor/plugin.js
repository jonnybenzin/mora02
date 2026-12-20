// Runs inside Penpot's plugin sandbox. It only opens the panel: everything the panel
// does goes to the local doctor service it is served from, not through the Penpot API.
let fileName = "";
try {
  fileName = (penpot.currentFile && penpot.currentFile.name) || "";
} catch (err) {
  fileName = ""; // an older plugin API without currentFile: the service falls back to its default file
}
penpot.ui.open(
  "mora02 doctor",
  `index.html?theme=${encodeURIComponent(penpot.theme || "dark")}&file=${encodeURIComponent(fileName)}`,
  { width: 380, height: 600 }
);
penpot.on("themechange", (theme) => {
  penpot.ui.sendMessage({ type: "theme", theme });
});
