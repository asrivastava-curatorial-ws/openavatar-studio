// The Studio: starts the engine, shows the pages for curators, and tries displays in kiosk mode.
"use strict";
const { app, BrowserWindow, dialog, ipcMain, Menu, screen, shell } = require("electron");
const fs = require("node:fs");
const path = require("node:path");
const { DEV, Engine, askAbout, begin, byItself, configDir, forbidden, menu, missingFolder, permit, startWithPc, stayAwake, steady } = require("./common");

const TITLE = "OpenAvatar Studio", SLUG = "openavatar-studio", began = Date.now(), unattended = byItself();
let begun = false, studio = null, quitting = false;
const displays = new Map(); // window -> { url, screen, kiosk }
const engine = new Engine({ port: 8765, packs: true });

begin(TITLE, "in.gov.ncsm.openavatar");
const first = app.requestSingleInstanceLock();
if (!first) app.quit();
app.on("second-instance", () => { if (quitting) app.relaunch(); else if (studio) { if (studio.isMinimized()) studio.restore(); studio.focus(); } else if (engine.port) openStudio(); });

// ------------------------------------------------------------------ engine
engine.onReady = up; engine.onFail = fail;
function reload() { if (studio && !engine.ours(studio.webContents.getURL())) studio.loadURL(`${engine.origin}/studio#key=${engine.token}`); }
async function fail(e) {
  if (quitting) return;
  if (missingFolder(e) && unattended && Date.now() - began < 120000) { setTimeout(() => engine.start(), 3000); return; } // at start-up, drives may be mounted a little later
  if (!(await askAbout(e, { title: TITLE, config: configDir(SLUG, TITLE), folder: "OpenAvatar-Studio" })) || quitting) { app.quit(); return; }
  engine.falls = []; engine.start();
}
/** The engine is up. The first time, open the displays that belong to the start, or the Studio. */
function up() {
  reload();
  if (begun) return;
  begun = true;
  for (const x of startup().stages) openStage(engine.origin + x.url, x.screen, true);
  if (!displays.size) openStudio();
}

// ------------------------------------------------------------------ windows
const ours = (u) => engine.ours(u);
const web = { preload: path.join(__dirname, "preload.js"), contextIsolation: true, nodeIntegration: false, sandbox: true, spellcheck: false, backgroundThrottling: false };

function guard(w) {
  w.webContents.on("will-navigate", (e, u) => { if (!ours(u)) { e.preventDefault(); if (/^https:/.test(u)) shell.openExternal(u); } });
  w.webContents.setWindowOpenHandler(({ url }) => { if (ours(url) && new URL(url).pathname.startsWith("/stage/")) openStage(url, null, false); else if (ours(url) || /^https:/.test(url)) shell.openExternal(url); return { action: "deny" }; });
}
function openStudio() {
  if (studio) { studio.show(); studio.focus(); return; }
  studio = new BrowserWindow({ width: 1360, height: 900, minWidth: 760, minHeight: 560, backgroundColor: "#0d1117", show: false, title: TITLE, autoHideMenuBar: true, webPreferences: web });
  guard(studio);
  studio.once("ready-to-show", () => studio?.show());
  studio.on("closed", () => { studio = null; });
  if (engine.ready) reload(); else studio.loadFile(path.join(__dirname, "wait.html"));
}
function openStage(url, id, kiosk) {
  const key = new URL(url).pathname;
  for (const [w, d] of displays) if (new URL(d.url).pathname === key) { if (d.kiosk === kiosk) { w.loadURL(url); w.focus(); return; } w.destroy(); }
  const s = screen.getAllDisplays().find((x) => x.id === id) || screen.getPrimaryDisplay(), b = s.bounds;
  const w = new BrowserWindow({ x: b.x + (kiosk ? 0 : 60), y: b.y + (kiosk ? 0 : 40), width: kiosk ? b.width : Math.min(1200, b.width - 120), height: kiosk ? b.height : Math.min(800, b.height - 120), backgroundColor: "#000000", autoHideMenuBar: true, title: "OpenAvatar", kiosk, fullscreen: kiosk, frame: !kiosk, webPreferences: web });
  displays.set(w, { url, screen: id, kiosk }); guard(w); w.loadURL(url);
  if (kiosk) {
    w.setMenu(null); w.on("close", (e) => { if (!quitting) e.preventDefault(); });
    w.webContents.on("before-input-event", (e, i) => { if (i.type === "keyDown" && i.control && i.shift && i.key.toLowerCase() === "q") { e.preventDefault(); w.destroy(); if (!studio) openStudio(); } else if (forbidden(i)) e.preventDefault(); });
  }
  steady(w.webContents, () => w.loadURL(url));
  w.on("closed", () => { displays.delete(w); stayAwake(displays.size > 0); });
  stayAwake(true);
}

// ------------------------------------------------------------------ start with the PC
const startupFile = () => path.join(app.getPath("userData"), "startup.json");
const startup = () => { try { const d = JSON.parse(fs.readFileSync(startupFile(), "utf8")); return { autostart: !!d.autostart, stages: Array.isArray(d.stages) ? d.stages.filter((s) => /^\/stage\/\w+#t=[\w-]+$/.test(s.url)) : [] }; } catch { return { autostart: false, stages: [] }; } };
function setStartup(d) {
  const clean = { autostart: !!d.autostart, stages: (d.stages || []).filter((s) => /^\/stage\/\w+#t=[\w-]+$/.test(s.url)).map((s) => ({ url: s.url, screen: Number.isInteger(s.screen) ? s.screen : null })) };
  fs.writeFileSync(startupFile(), JSON.stringify(clean, null, 1), { mode: 0o600 });
  startWithPc(clean.autostart, SLUG, TITLE, ["--hidden"]);
}

// ------------------------------------------------------------------ what the pages may ask for
const fromUs = (e) => ours(e.senderFrame?.url || "") && new URL(e.senderFrame.url).pathname === "/studio";
const handle = (name, fn) => ipcMain.handle(name, (e, ...a) => { if (!fromUs(e)) throw new Error("Not allowed."); return fn(...a); });
handle("pick-folder", async (start) => { const r = await dialog.showOpenDialog(studio, { title: "Choose a folder", defaultPath: typeof start === "string" && fs.existsSync(start) ? start : undefined, properties: ["openDirectory", "createDirectory"] }); return r.canceled ? null : r.filePaths[0]; });
let lastFolder = "";
handle("save-as", async (name, what, ending) => { // where a project or models file for the Runner should go
  if (!/^[a-z]{2,5}$/.test(ending)) throw new Error("Unknown kind of file.");
  const file = path.basename(String(name)).slice(0, 120), r = await dialog.showSaveDialog(studio, { title: "Save", defaultPath: path.join(lastFolder || app.getPath("documents"), file), filters: [{ name: String(what).slice(0, 80), extensions: [ending] }], properties: ["createDirectory", "showOverwriteConfirmation"] });
  if (r.canceled || !r.filePath) return null;
  lastFolder = path.dirname(r.filePath); return r.filePath.toLowerCase().endsWith(`.${ending}`) ? r.filePath : `${r.filePath}.${ending}`;
});
handle("screens", () => { const p = screen.getPrimaryDisplay().id; return screen.getAllDisplays().map((d, i) => ({ id: d.id, primary: d.id === p, label: `${d.label || `Monitor ${i + 1}`}, ${d.size.width}×${d.size.height}${d.id === p ? " (main)" : ""}` })); });
handle("open-stage", (url, id, kiosk) => { if (!ours(url) || !new URL(url).pathname.startsWith("/stage/")) throw new Error("Not a display."); openStage(url, id, !!kiosk); });
handle("startup", startup);
handle("set-startup", setStartup);
handle("external", (u) => { if (/^https:/.test(u)) shell.openExternal(u); });

app.whenReady().then(() => {
  if (!first) return; // the window of the instance that is already running comes to the front
  Menu.setApplicationMenu(DEV ? Menu.getApplicationMenu() : Menu.buildFromTemplate(menu([{ label: "View", submenu: [{ role: "reload" }, { role: "resetZoom" }, { role: "zoomIn" }, { role: "zoomOut" }, { role: "togglefullscreen" }] }])));
  permit(ours);
  if (!(unattended && startup().stages.length > 0)) openStudio();
  engine.start();
  screen.on("display-added", () => { for (const [w, d] of displays) if (d.kiosk && d.screen !== null) { const t = screen.getAllDisplays().find((x) => x.id === d.screen); if (t) { w.setKiosk(false); w.setBounds(t.bounds); w.setKiosk(true); } } }); // a projector that was switched on late
});
app.on("window-all-closed", () => app.quit());
app.on("activate", () => { if (app.isReady() && !quitting) openStudio(); });
app.on("before-quit", (e) => { quitting = true; engine.quit(e); for (const w of BrowserWindow.getAllWindows()) w.destroy(); });
