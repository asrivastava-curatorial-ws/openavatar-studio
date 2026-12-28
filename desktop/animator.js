// The Animator: one window with its pages. While nobody looks at them they stay open in the background, because they make the sound of the shows and use the camera.
"use strict";
const { app, BrowserWindow, dialog, ipcMain, Menu, nativeImage, powerSaveBlocker, shell, Tray } = require("electron");
const fs = require("node:fs");
const path = require("node:path");
const { fileURLToPath } = require("node:url");
const { DEV, Engine, MAC, WIN, askAbout, begin, byItself, configDir, diary, menu, missingFolder, permit, startWithPc, steady } = require("./common");

const TITLE = "OpenAvatar Animator", SLUG = "openavatar-animator", began = Date.now();
const args = process.argv.slice(app.isPackaged ? 1 : 2), unattended = byItself();
begin(TITLE, "in.gov.ncsm.openavatar.animator");
const first = app.requestSingleInstanceLock();
if (!first) app.quit();

const note = diary(path.join(app.getPath("userData"), "windows.log"));
for (const what of ["uncaughtException", "unhandledRejection"]) process.on(what, (e) => note(`${what}: ${e?.stack || e}`)); // no box with a button that nobody presses

const engine = new Engine({ port: 8785, ui: "dist-animator", env: { OPENAVATAR_APP: "animator" } });
let win = null, tray = null, quitting = false, plan = { autostart: false, begin: false }, told = false;
const shown = new Map(); // displays of the avatar that were opened from here: window -> origin

// ------------------------------------------------------------------ engine
engine.onReady = async () => { await apply().catch(() => {}); load(); takeFiles(args.splice(0)); };
engine.onFail = async (e) => {
  if (quitting) return;
  note(`the engine did not start: ${e.message.split("\n").pop()}`);
  if (unattended) { setTimeout(() => { engine.falls = []; engine.start(); }, missingFolder(e) && Date.now() - began < 120000 ? 3000 : 20000); return; } // nobody is there to press a button
  if (!(await askAbout(e, { title: TITLE, config: configDir(SLUG, TITLE), folder: "OpenAvatar-Animator" })) || quitting) { app.quit(); return; }
  engine.falls = []; engine.start();
};
engine.onTell = (what) => { if (what === "apply") void apply().catch(() => {}); else if (what.startsWith("open ")) openDisplay(what.slice(5)); };
async function apply() { plan = await engine.ask("GET", "/api/animator/shell"); startWithPc(plan.autostart, SLUG, TITLE, ["--hidden"]); trayIcon(); }

// ------------------------------------------------------------------ windows
const web = { preload: path.join(__dirname, "animator-preload.js"), contextIsolation: true, nodeIntegration: false, sandbox: true, spellcheck: false, backgroundThrottling: false };
const page = (go) => `${engine.origin}/animator#key=${engine.token}${go ? `&go=${go}` : ""}`;
function load(go) { if (win && engine.ready && (go || !engine.ours(win.webContents.getURL()))) void win.loadURL(page(go)).catch(() => {}); }
function openWindow(show = true) {
  if (win) { if (show) { if (win.isMinimized()) win.restore(); win.show(); win.focus(); } return; }
  win = new BrowserWindow({ width: 1360, height: 900, minWidth: 380, minHeight: 560, backgroundColor: "#0d1117", show: false, title: TITLE, autoHideMenuBar: true, webPreferences: web });
  const w = win, c = w.webContents;
  c.on("will-navigate", (e, u) => { if (!engine.ours(u)) { e.preventDefault(); if (/^https:/.test(u)) void shell.openExternal(u); } });
  c.setWindowOpenHandler(({ url }) => { if (/^https?:/.test(url)) void shell.openExternal(url); return { action: "deny" }; });
  steady(c, () => { if (engine.ready) void w.loadURL(page()).catch(() => {}); }, note);
  w.on("close", (e) => { // the figure goes on working when it is meant to work unattended
    if (quitting || !(plan.autostart || plan.begin)) return; e.preventDefault(); w.hide();
    if (!told) { told = true; void dialog.showMessageBox({ type: "info", title: TITLE, message: "The Animator goes on in the background", detail: `The figure keeps working. Open the Animator again from the menu of programs, or with its symbol ${WIN ? "beside the clock" : "in the top bar"}. There you can also quit it.`, buttons: ["OK"] }); }
  });
  w.on("closed", () => { win = null; });
  if (show) w.once("ready-to-show", () => w.show());
  if (engine.ready) load(); else void w.loadFile(path.join(__dirname, "wait.html"));
}
/** The display of the avatar, for a figure that has no screen beside it. It runs in the Studio or the Runner; this is only a window for it. */
function openDisplay(url) {
  let u; try { u = new URL(url); } catch { return; }
  if (!u.pathname.startsWith("/stage/")) return;
  if (u.hostname !== "127.0.0.1") { void shell.openExternal(url); return; }
  for (const w of shown.keys()) if (new URL(w.webContents.getURL() || "about:blank").pathname === u.pathname) { w.show(); w.focus(); return; }
  const w = new BrowserWindow({ width: 900, height: 700, backgroundColor: "#000000", title: "OpenAvatar", autoHideMenuBar: true, webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true, spellcheck: false, backgroundThrottling: false } });
  shown.set(w, u.origin); w.on("closed", () => shown.delete(w)); const c = w.webContents;
  c.on("will-navigate", (e, to) => { if (new URL(to).origin !== u.origin) e.preventDefault(); }); c.setWindowOpenHandler(() => ({ action: "deny" })); steady(c, () => void w.loadURL(url).catch(() => {}), note);
  void w.loadURL(url).catch(() => {});
}

function trayIcon() {
  const want = plan.autostart || plan.begin; if (!want) { tray?.destroy(); tray = null; return; } if (tray) return;
  try {
    const symbol = nativeImage.createFromPath(path.join(__dirname, "tray.png")); tray = new Tray(MAC ? symbol.resize({ width: 18, height: 18 }) : symbol); tray.setToolTip(TITLE); tray.on("click", () => openWindow());
    tray.setContextMenu(Menu.buildFromTemplate([{ label: "Open the Animator", click: () => openWindow() }, { type: "separator" }, { label: "Emergency stop", click: () => void engine.ask("POST", "/api/motors/halt").catch(() => {}) }, { label: "Motors to rest", click: () => void engine.ask("POST", "/api/motors/stop").catch(() => {}) }, { type: "separator" }, { label: "Quit", click: () => app.quit() }]));
  } catch (e) { note(`no symbol in the top bar: ${e.message}`); }
}

// ------------------------------------------------------------------ files: figures and shows that were opened by a double click
function filesIn(list) { return list.map((a) => { try { return a.startsWith("file:") ? fileURLToPath(a) : a; } catch { return ""; } }).filter((a) => /\.(oaf|oas)$/i.test(a) && fs.existsSync(a)).map((a) => path.resolve(a)); }
function takeFiles(list) {
  void (async () => {
    for (const f of filesIn(list)) {
      const figure = /\.oaf$/i.test(f);
      try {
        const r = await fetch(`${engine.origin}/api/${figure ? "figures" : "shows"}/file`, { method: "POST", headers: { authorization: `Bearer ${engine.token}` }, body: fs.readFileSync(f), signal: AbortSignal.timeout(60000) }), d = await r.json();
        if (!r.ok) throw new Error(d.detail || `error ${r.status}`); openWindow(); load(figure ? "/figure" : `/shows/${d.id}`);
      } catch (e) { void dialog.showMessageBox({ type: "error", title: TITLE, message: `${path.basename(f)} could not be opened`, detail: e.message, buttons: ["OK"] }); }
    }
  })();
}
app.on("second-instance", (_e, argv) => { if (quitting) { app.relaunch(); return; } openWindow(); if (engine.ready) takeFiles(argv.slice(1)); else args.push(...argv.slice(1)); });
app.on("open-file", (e, f) => { e.preventDefault(); if (engine.ready) takeFiles([f]); else args.push(f); });

// ------------------------------------------------------------------ what the pages may ask for
const handle = (name, fn) => ipcMain.handle(name, (e, ...a) => { if (!engine.ours(e.senderFrame?.url || "") || new URL(e.senderFrame.url).pathname !== "/animator") throw new Error("Not allowed."); return fn(...a); });
handle("pick-folder", async (start) => { const r = await dialog.showOpenDialog(win, { title: "Choose a folder", defaultPath: typeof start === "string" && fs.existsSync(start) ? start : undefined, properties: ["openDirectory", "createDirectory"] }); return r.canceled ? null : r.filePaths[0]; });
handle("save-pdf", async (name) => {
  const file = `${path.basename(String(name)).replace(/[^\w\-., ]+/g, " ").trim().slice(0, 120) || "Wiring plan"}.pdf`, r = await dialog.showSaveDialog(win, { title: "Save", defaultPath: path.join(app.getPath("documents"), file), filters: [{ name: "PDF", extensions: ["pdf"] }], properties: ["createDirectory", "showOverwriteConfirmation"] });
  if (r.canceled || !r.filePath) return null;
  fs.writeFileSync(r.filePath, await win.webContents.printToPDF({ preferCSSPageSize: true, printBackground: true })); void shell.openPath(r.filePath); return r.filePath;
});

app.whenReady().then(() => {
  if (!first) return; // the window of the instance that is already running comes to the front
  Menu.setApplicationMenu(DEV ? Menu.getApplicationMenu() : Menu.buildFromTemplate(menu([{ label: "View", submenu: [{ role: "reload" }, { role: "resetZoom" }, { role: "zoomIn" }, { role: "zoomOut" }, { role: "togglefullscreen" }] }])));
  permit((u) => engine.ours(u) || [...shown.values()].some((o) => { try { return new URL(u).origin === o; } catch { return false; } }), (u) => engine.ours(u));
  powerSaveBlocker.start("prevent-app-suspension"); // a figure that is waiting for visitors must not fall asleep with its PC
  openWindow(!unattended); engine.start();
});
app.on("window-all-closed", () => app.quit());
app.on("activate", () => { if (app.isReady() && !quitting) openWindow(); });
app.on("before-quit", (e) => { quitting = true; engine.quit(e); for (const w of BrowserWindow.getAllWindows()) w.destroy(); });
