// The Runner: puts the displays of a project on their monitors and keeps them there. Everything else is behind F10.
"use strict";
const { app, BrowserWindow, dialog, globalShortcut, ipcMain, Menu, net, screen, session, shell, WebContentsView } = require("electron");
const { createHash, X509Certificate } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { fileURLToPath } = require("node:url");
const { Engine, MAC, askAbout, begin, byItself, command, configDir, diary, forbidden, menu, missingFolder, permit, startWithPc, stayAwake, steady } = require("./common");

const TITLE = "OpenAvatar Runner", SLUG = "openavatar-runner", began = Date.now();
const args = process.argv.slice(app.isPackaged ? 1 : 2), unattended = byItself();
begin(TITLE, "in.gov.ncsm.openavatar.runner");
app.commandLine.appendSwitch("no-proxy-server"); // everything shown here comes from this PC or from one in the same building
const first = app.requestSingleInstanceLock();
if (!first) app.quit();
// On Wayland a program may not choose its monitor; through XWayland it may. The command openavatar-runner asks for that itself, this is for everybody else.
else if (process.platform === "linux" && process.env.WAYLAND_DISPLAY && process.env.DISPLAY && !process.argv.some((a) => a.startsWith("--ozone-platform"))) { app.relaunch({ execPath: process.env.APPIMAGE || process.execPath, args: [...process.argv.slice(1), "--ozone-platform=x11"] }); app.exit(0); }

const note = diary(path.join(app.getPath("userData"), "windows.log"));
for (const what of ["uncaughtException", "unhandledRejection"]) process.on(what, (e) => note(`${what}: ${e?.stack || e}`)); // no box with a button that nobody presses

const engine = new Engine({ port: 8775, packs: true, ui: "dist-runner", env: { OPENAVATAR_APP: "runner" } });
let running = false; // the screens belong to the visitors
let plan = { windows: [], kiosk: true, has_pin: true }, setup = null, quitting = false, begun = false, broken = "", box = null;
const open = new Map(); // place of a window -> { w, page, url, what }

// ------------------------------------------------------------------ what the engine tells
engine.onReady = async () => {
  broken = ""; box?.abort(); box = null;
  await apply();
  if (begun) { if (setup && !engine.ours(setup.webContents.getURL())) openSetup(); return; } // somebody has pressed F10 while the engine was away
  begun = true;
  if (takeFile(args)) return;
  if (args.includes("--setup") || !plan.windows.length) { running = false; closeDisplays(); openSetup(); return; }
  running = true; await apply();
  if (setup && open.size && !engine.ours(setup.webContents.getURL())) setup.close(); // it has only said that we are starting
};
engine.onFail = async (e) => {
  if (quitting) return;
  broken = e.message; note(`the engine did not start: ${e.message.split("\n").pop()}`);
  if (unattended || running) { const wait = missingFolder(e) && Date.now() - began < 120000 ? 3000 : 20000; setTimeout(() => { engine.falls = []; engine.start(); }, wait); return; } // nobody is there to press a button
  if (!(await askAbout(e, { title: TITLE, config: configDir(SLUG, TITLE), folder: "OpenAvatar-Runner" })) || quitting) { app.quit(); return; }
  engine.falls = []; engine.start();
};
engine.onTell = (what) => {
  if (what === "apply") void apply();
  else if (what === "start") { running = true; void apply().then(() => { setup?.close(); focusDisplay(); }); }
  else if (what === "identify") identify();
  else if (what === "quit") app.quit();
};

/** Asks which windows are wanted and changes only what differs. */
let applying = Promise.resolve(), last = "";
function apply() { applying = applying.then(applyNow, applyNow).catch((e) => note(`the displays could not be arranged: ${e.message}`)); return applying; }
async function applyNow() {
  if (!engine.ready || quitting) return;
  await tellMonitors();
  plan = await engine.ask("GET", "/api/runner/shell");
  startWithPc(plan.autostart, SLUG, TITLE, ["--hidden"]);
  if (!running) return;
  const want = new Map(place(plan).map((t) => [t.key, t]));
  const text = [...want.values()].map((t) => `${t.key} ${t.what.bounds.width}x${t.what.bounds.height}`).join(", "); if (text !== last) note(`displays: ${(last = text) || "none"}`);
  for (const [k, x] of open) if (!want.has(k) || JSON.stringify(want.get(k).what) !== JSON.stringify(x.what)) { open.delete(k); x.w.destroy(); }
  for (const [k, t] of want) { const x = open.get(k); if (!x) openDisplay(t); else if (x.url !== t.url) { x.url = t.url; load(x); } }
  remember();
  lock();
  if (!open.size && !setup) openSetup(); // a dark screen without a way out helps nobody
}
const monitors = () => { const main = screen.getPrimaryDisplay().id; return screen.getAllDisplays().map((d) => ({ id: d.id, label: d.label || "", ...d.bounds, primary: d.id === main })).sort((a, b) => a.x - b.x || a.y - b.y); };
const tellMonitors = () => engine.ask("PUT", "/api/runner/monitors", { monitors: monitors() });

/** Finds the monitor for every display. A monitor is known by its number; after a change of cables by its name and size. */
function place(p) {
  const all = monitors(), free = new Set(all), out = [], late = [];
  const put = (x, m) => {
    free.delete(m); const part = Array.isArray(x.area) ? { x: x.area[0] - m.x, y: x.area[1] - m.y, width: x.area[2], height: x.area[3] } : null;
    out.push({ key: `monitor ${m.id}`, url: x.url, what: { bounds: { x: m.x, y: m.y, width: m.width, height: m.height }, span: false, part, clear: !!x.transparent, kiosk: p.kiosk } });
  };
  const whole = p.windows.find((x) => x.area === "all");
  if (whole) { const x = Math.min(...all.map((m) => m.x)), y = Math.min(...all.map((m) => m.y)); return [{ key: "all", url: whole.url, what: { bounds: { x, y, width: Math.max(...all.map((m) => m.x + m.width)) - x, height: Math.max(...all.map((m) => m.y + m.height)) - y }, span: all.length > 1, part: null, clear: !!whole.transparent, kiosk: p.kiosk } }]; }
  for (const x of p.windows) { const m = x.monitor ? all.find((d) => free.has(d) && d.id === x.monitor.id) : all.find((d) => d.primary); if (m && free.has(m)) put(x, m); else late.push(x); }
  for (const x of late) { const m = [...free].filter((d) => x.monitor && d.label === x.monitor.label && d.width === x.monitor.width && d.height === x.monitor.height).sort((a, b) => Math.abs(a.x - x.monitor.x) - Math.abs(b.x - x.monitor.x))[0]; if (m) put(x, m); }
  if (!out.length && p.windows.length) put(p.windows[0], all.find((d) => d.primary)); // its monitor is gone: better there than nowhere
  return out;
}

// ------------------------------------------------------------------ displays
const web = { preload: path.join(__dirname, "runner-preload.js"), contextIsolation: true, nodeIntegration: false, sandbox: true, spellcheck: false, backgroundThrottling: false };
const DARK = `file://${path.join(__dirname, "dark.html")}`;
const full = (u) => (u.startsWith("/") ? engine.origin + u : u);
/** Loads a display. One that runs on another PC only when that PC answers: until then the monitor stays dark. */
async function load(x) {
  const c = x.page.webContents, url = full(x.url), over = () => c.isDestroyed() || full(x.url) !== url;
  if (/^https:/.test(url)) {
    try { await net.fetch(new URL("/api/health", url).href, { signal: AbortSignal.timeout(4000) }); } catch {
      if (over()) return;
      if (c.getURL() !== DARK) c.loadURL(DARK).catch(() => {});
      setTimeout(() => !over() && load(x), 4000); return;
    }
  }
  if (!over()) c.loadURL(url).catch(() => {}); // a failure is reported by did-fail-load as well
}

function openDisplay({ key, url, what }) {
  const { bounds: b, kiosk, span, part, clear } = what, k = kiosk ? 1 : Math.min(1, 1100 / b.width, 700 / b.height); // for a trial on the desk: smaller, with a frame
  const w = new BrowserWindow({
    ...(kiosk ? b : { x: b.x + 50, y: b.y + 50, width: Math.round(b.width * k), height: Math.round(b.height * k), useContentSize: true }), title: TITLE, show: false, frame: !kiosk, kiosk: kiosk && !span, fullscreen: kiosk && !span, skipTaskbar: kiosk,
    alwaysOnTop: kiosk && span, resizable: !(kiosk && span), hasShadow: !kiosk, autoHideMenuBar: true, transparent: clear && kiosk, backgroundColor: clear && kiosk ? "#00000000" : "#000000", webPreferences: web,
  });
  const x = { w, page: w, url, what };
  open.set(key, x); w.setMenu(null);
  if (part) { // a part of a monitor, for LED walls: the rest stays black
    x.page = new WebContentsView({ webPreferences: web }); x.page.setBackgroundColor("#000000"); w.contentView.addChildView(x.page); void w.loadURL(DARK);
    const fit = () => { const [cw, ch] = w.getContentSize(), sx = cw / b.width, sy = ch / b.height; x.page.setBounds({ x: Math.round(part.x * sx), y: Math.round(part.y * sy), width: Math.round(part.width * sx), height: Math.round(part.height * sy) }); };
    fit(); w.on("resize", fit);
  }
  const c = x.page.webContents;
  guard(c); steady(c, () => load(x), note); void load(x);
  for (const contents of new Set([c, w.webContents])) contents.on("before-input-event", (e, i) => { if (i.type === "keyDown" && i.key === "F10") { e.preventDefault(); openSetup(); } else if (kiosk && forbidden(i)) e.preventDefault(); });
  if (part) w.on("focus", () => setTimeout(() => !w.isDestroyed() && w.isFocused() && !c.isFocused() && c.focus(), 60)); // the keyboard belongs to the page inside; never at once, or two displays would fight for it
  w.on("close", (e) => { if (quitting || !kiosk) return; e.preventDefault(); });
  w.on("closed", () => { if (x.page !== w && !x.page.webContents?.isDestroyed()) x.page.webContents.close(); if (open.get(key) === x) open.delete(key); if (!quitting && !kiosk && !open.size && running) { running = false; lock(); openSetup(); } });
  w.once("ready-to-show", () => { if (w.isDestroyed()) return; if (setup || x !== open.values().next().value) w.showInactive(); else w.show(); // the first display has the keyboard
    setup?.moveTop();
    if (kiosk && span) for (const ms of [50, 500, 2000]) setTimeout(() => !w.isDestroyed() && w.setBounds(b), ms); // a window is born no larger than one monitor; once it is there, it may grow
  });
}
function closeDisplays() { for (const [k, x] of open) { open.delete(k); x.w.destroy(); } lock(); }
function focusDisplay() { const x = open.values().next().value; if (x) { x.w.show(); x.w.focus(); x.page.webContents.focus(); } }
/** While visitors are there, the screens stay on, and F10 works even if no window has the keyboard. */
function lock() {
  stayAwake(open.size > 0);
  const want = running && open.size > 0 && plan.kiosk;
  if (want && !globalShortcut.isRegistered("F10")) globalShortcut.register("F10", () => openSetup()); else if (!want && globalShortcut.isRegistered("F10")) globalShortcut.unregister("F10");
}

// at the next start the monitors turn dark at once, instead of showing the desktop until the engine is ready
const coverFile = () => path.join(app.getPath("userData"), "windows.json");
function remember() { try { fs.writeFileSync(coverFile(), JSON.stringify([...open].map(([key, x]) => ({ key, what: x.what })))); } catch { /* only a comfort */ } }
function cover() {
  let was = []; try { was = JSON.parse(fs.readFileSync(coverFile(), "utf8")); } catch { return; }
  const now = monitors(), there = (b) => now.some((m) => m.x === b.x && m.y === b.y && m.width === b.width && m.height === b.height);
  for (const x of was) if (x.what?.kiosk && !x.what.clear && (x.key === "all" || there(x.what.bounds))) openDisplay({ ...x, url: DARK });
}

/** Large numbers, so that one can see which monitor is which. */
function identify() {
  monitors().forEach((m, i) => {
    const s = 320, w = new BrowserWindow({ x: Math.round(m.x + (m.width - s) / 2), y: Math.round(m.y + (m.height - s) / 2), width: s, height: s, frame: false, focusable: false, skipTaskbar: true, alwaysOnTop: true, backgroundColor: "#0d1117", webPreferences: { sandbox: true, javascript: false } });
    void w.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(`<style>body{margin:0;height:100vh;display:grid;place-items:center;background:#0d1117;color:#58a6ff;font:700 200px "JetBrains Mono",monospace;border:6px solid #58a6ff;box-sizing:border-box}</style>${i + 1}`)}`);
    setTimeout(() => w.destroy(), 4000);
  });
}

// ------------------------------------------------------------------ set-up
async function openSetup(go = "") {
  if (!setup) waiting(); else front(); // at once: window managers give the keyboard only to a window that follows directly on the key
  if (!engine.ready) { if (broken && !box) void dialog.showMessageBox(setup, { signal: (box = new AbortController()).signal, type: "error", title: TITLE, message: "The engine does not start", detail: `${broken.replace(/ To choose another folder, run:.*$/s, "").slice(-900)}\n\nThe Runner keeps trying. To change folders, close it and start it with: ${command(SLUG)} --setup`, buttons: ["Close"] }).finally(() => { box = null; }).catch(() => {}); return; }
  try { plan = await engine.ask("GET", "/api/runner/shell"); } catch { plan.has_pin = true; } // has a PIN been set in the meantime?
  if (quitting || !setup) return;
  const url = `${engine.origin}/setup${plan.has_pin ? (go ? `#${go}` : "") : `#key=${engine.token}${go ? `&go=${encodeURIComponent(go)}` : ""}`}`;
  if (!engine.ours(setup.webContents.getURL())) void setup.loadURL(url).catch(() => {});
  else if (go) void setup.webContents.executeJavaScript(`location.hash = ${JSON.stringify(go)}`);
}
function front() { setup.show(); setup.moveTop(); setup.focus(); }
function waiting() {
  frame(); void setup.loadFile(path.join(__dirname, "dark.html"), { hash: "starting" }).catch(() => {}); front();
  for (const ms of [250, 1000]) setTimeout(() => setup && !setup.isFocused() && front(), ms);
}
function frame() {
  const at = [...open.values()].find((x) => x.w.isFocused()), a = (at ? screen.getDisplayMatching(at.w.getBounds()) : screen.getPrimaryDisplay()).workArea, width = Math.min(1240, a.width), height = Math.min(880, a.height);
  setup = new BrowserWindow({ x: Math.round(a.x + (a.width - width) / 2), y: Math.round(a.y + (a.height - height) / 2), width, height, minWidth: 360, minHeight: 480, show: false, title: TITLE, backgroundColor: "#0d1117", autoHideMenuBar: true, alwaysOnTop: running && plan.kiosk, webPreferences: web });
  setup.setMenu(null); guard(setup.webContents); steady(setup.webContents, () => setup?.webContents.reload(), note);
  setup.on("closed", () => {
    setup = null; if (quitting) return;
    void session.defaultSession.clearStorageData({ storages: ["cookies"] }); // the next one has to enter the PIN again
    if (running && open.size) focusDisplay(); else if (!open.size) app.quit();
  });
}
/** A project or models file that was opened with a double click. */
function takeFile(list) {
  const f = list.map((a) => { try { return a.startsWith("file://") ? fileURLToPath(a) : a; } catch { return a; } }).find((a) => /\.oa[vm]$/i.test(a) && fs.existsSync(a)); if (!f) return false;
  openSetup(`/project/open/${encodeURIComponent(path.resolve(f))}/${Date.now()}`); return true;
}

// ------------------------------------------------------------------ what pages may do
const links = () => plan.windows.filter((x) => x.key); // displays that run on another PC
const origin = (u) => { try { return new URL(u).origin; } catch { return ""; } };
const ours = (u) => engine.ours(u) || links().some((x) => origin(x.url) === origin(u));
function guard(c) {
  c.on("will-navigate", (e, u) => { if (!ours(u) || (c !== setup?.webContents && !new URL(u).pathname.startsWith("/stage/"))) e.preventDefault(); });
  c.setWindowOpenHandler(({ url }) => { if (/^https:/.test(url) || (engine.ours(url) && new URL(url).pathname === "/licenses.txt")) void shell.openExternal(url); return { action: "deny" }; });
}
/** Another PC made its certificate itself. It counts if it holds exactly the key that we were given when the two were paired. */
function pinned(request, ok) {
  const x = links().find((l) => new URL(l.url).hostname === request.hostname);
  if (!x) { ok(-3); return; } // an ordinary site: the usual check
  try { ok(createHash("sha256").update(new X509Certificate(request.certificate.data).publicKey.export({ type: "spki", format: "der" })).digest("hex") === x.key ? 0 : -2); } catch { ok(-2); }
}
const from = (e, where) => engine.ours(e.senderFrame?.url || "") && new URL(e.senderFrame.url).pathname === where;
ipcMain.on("open-setup", (e) => { if ([...open.values()].some((x) => x.page.webContents === e.sender)) openSetup(); });
ipcMain.on("close-setup", (e) => { if (from(e, "/setup") && open.size) setup?.close(); });
ipcMain.handle("pick-folder", async (e, start) => {
  if (!from(e, "/setup")) throw new Error("Not allowed.");
  const r = await dialog.showOpenDialog(setup, { title: "Choose a folder", defaultPath: typeof start === "string" && fs.existsSync(start) ? start : undefined, properties: ["openDirectory", "createDirectory"] }); return r.canceled ? null : r.filePaths[0];
});

app.on("second-instance", (_e, argv) => { if (quitting) app.relaunch(); else if (takeFile(argv.slice(1))) return; else if (argv.includes("--setup") || !running) openSetup(); else focusDisplay(); });
app.on("open-file", (e, f) => { e.preventDefault(); if (engine.ready) takeFile([f]); else args.push(f); });
app.whenReady().then(() => {
  if (!first) return;
  Menu.setApplicationMenu(MAC ? Menu.buildFromTemplate(menu([])) : null);
  permit(ours); session.defaultSession.setCertificateVerifyProc(pinned);
  if (!args.some((a) => a === "--setup" || /\.oa[vm]$/i.test(a))) { running = true; cover(); running = open.size > 0; lock(); }
  if (!open.size && !unattended) waiting(); // says that we are starting
  engine.start();
  let t = 0; const changed = () => { clearTimeout(t); t = setTimeout(() => void apply(), 1200); }; // a projector that was switched on late, or a cable
  for (const what of ["display-added", "display-removed", "display-metrics-changed"]) screen.on(what, changed);
});
app.on("activate", () => { if (!app.isReady() || quitting) return; if (running) focusDisplay(); else void openSetup(); }); // the Dock of a Mac
app.on("window-all-closed", () => {}); // the program decides itself when it ends
app.on("before-quit", (e) => { quitting = true; engine.quit(e); globalShortcut.unregisterAll(); for (const w of BrowserWindow.getAllWindows()) w.destroy(); });
