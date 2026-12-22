// The desktop app: starts the engine, shows the Studio, and runs displays in kiosk mode.
"use strict";
const { app, BrowserWindow, dialog, ipcMain, Menu, powerSaveBlocker, screen, session, shell } = require("electron");
const { spawn } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");

const DEV = !app.isPackaged, WIN = process.platform === "win32";
const RES = DEV ? path.join(__dirname, "build") : process.resourcesPath;
const TOKEN = crypto.randomBytes(32).toString("base64url");
const RESTART = 75;
const began = Date.now(), unattended = process.argv.includes("--hidden");
let begun = false, engine = null, port = 0, studio = null, quitting = false, falls = [], blocker = null, lastLines = [];
const displays = new Map(); // window -> { url, screen, kiosk }

app.setName("OpenAvatar Studio");
app.commandLine.appendSwitch("autoplay-policy", "no-user-gesture-required"); // a kiosk must be able to greet visitors
app.commandLine.appendSwitch("ignore-gpu-blocklist");
app.commandLine.appendSwitch("disable-component-update"); // works offline: nothing is fetched behind the curator's back
app.commandLine.appendSwitch("disable-background-networking");
const first = app.requestSingleInstanceLock();
if (!first) app.quit();
app.on("second-instance", () => { if (studio) { if (studio.isMinimized()) studio.restore(); studio.focus(); } else if (port) openStudio(); });

// ------------------------------------------------------------------ engine
const freePort = (want) => new Promise((ok) => { const s = net.createServer(); s.once("error", () => (want ? ok(freePort(0)) : ok(0))); s.listen(want, "127.0.0.1", () => { const p = s.address().port; s.close(() => ok(p)); }); });

async function startEngine() {
  port = port || (await freePort(8765));
  const dev = process.env.OPENAVATAR_PYTHON, py = dev || path.join(RES, "engine", "python", WIN ? "python.exe" : "bin/python3");
  const env = { ...process.env, OPENAVATAR_SUPERVISED: "1", OPENAVATAR_TOKEN: TOKEN, OPENAVATAR_UI: DEV && !fs.existsSync(path.join(RES, "ui")) ? path.join(__dirname, "../ui/dist") : path.join(RES, "ui"), OPENAVATAR_PACKS: DEV && !fs.existsSync(path.join(RES, "packs")) ? path.join(__dirname, "../packs") : path.join(RES, "packs"), OPENAVATAR_BIN: DEV && !fs.existsSync(path.join(RES, "bin")) ? path.join(__dirname, "../bin") : path.join(RES, "bin"), PYTHONUNBUFFERED: "1" };
  for (const k of ["PYTHONHOME", "PYTHONPATH", "LD_LIBRARY_PATH", "APPDIR_LIBRARY_PATH"]) delete env[k]; // the bundled Python must not see the system's
  if (!dev) env.PYTHONNOUSERSITE = "1";
  return new Promise((ok, no) => {
    const p = (engine = spawn(py, [...(dev ? [] : ["-I"]), "-m", "openavatar", "serve", "--port", String(port), "--port-fixed"], { env, stdio: ["ignore", "pipe", "pipe"], windowsHide: true }));
    let ready = false;
    const read = (d) => { for (const l of String(d).split("\n")) if (l.trim()) { lastLines = [...lastLines.slice(-30), l]; if (l.startsWith("READY")) { ready = true; ok(); } } };
    p.stdout.on("data", read); p.stderr.on("data", read);
    p.on("error", (e) => no(new Error(`The engine could not be started: ${e.message}`)));
    p.on("exit", (code) => {
      engine = null;
      if (quitting) return;
      if (code === RESTART) { void startEngine().then(reload, fail); if (!ready) ok(); return; }
      if (!ready) { no(new Error(lastLines.slice(-6).join("\n") || `The engine stopped with code ${code}.`)); return; }
      falls = [...falls.filter((t) => Date.now() - t < 120000), Date.now()];
      if (falls.length >= 5) { fail(new Error(`The engine keeps stopping.\n\n${lastLines.slice(-6).join("\n")}`)); return; }
      setTimeout(() => startEngine().then(reload, fail), 700 * falls.length); // displays reconnect by themselves
    });
  });
}
function reload() { if (studio && !studio.webContents.getURL().startsWith(origin())) studio.loadURL(`${origin()}/studio#key=${TOKEN}`); }
async function fail(e) {
  if (quitting) return;
  const missing = /drive connected|cannot be found/.test(e.message), again = () => { void startEngine().then(up, fail); };
  if (missing && unattended && Date.now() - began < 120000) { setTimeout(again, 3000); return; } // at start-up, drives may be mounted a little later
  const { response: n } = await dialog.showMessageBox({ type: "error", title: "OpenAvatar Studio", message: missing ? "A folder is missing" : "The engine did not start", detail: e.message.replace(/ To choose another folder, run:.*$/s, "").slice(-1200), buttons: missing ? ["Try again", "Choose another folder", "Quit"] : ["Try again", "Open log folder", "Quit"], defaultId: 0, cancelId: 2 });
  if (n === 2 || quitting) { app.quit(); return; }
  if (n === 1 && missing) { const which = /The models folder/.test(e.message) ? "models" : "projects", r = await dialog.showOpenDialog({ title: `Choose the ${which} folder`, properties: ["openDirectory", "createDirectory"] }); if (!r.canceled) remember(which, path.join(r.filePaths[0], "OpenAvatar-Studio", which)); }
  else if (n === 1) shell.openPath(logDir());
  falls = []; again();
}
/** The engine is up. The first time, open the displays that belong to the start, or the Studio. */
function up() {
  reload();
  if (begun) return;
  begun = true;
  for (const x of startup().stages) openStage(origin() + x.url, x.screen, true);
  if (!displays.size) openStudio();
}
const configDir = () => (WIN ? path.join(process.env.APPDATA || app.getPath("appData"), "OpenAvatar Studio") : path.join(process.env.XDG_CONFIG_HOME || path.join(app.getPath("home"), ".config"), "openavatar-studio"));
function logDir() { try { const d = path.join(JSON.parse(fs.readFileSync(path.join(configDir(), "storage.json"), "utf8")).projects, "logs"); if (fs.existsSync(d)) return d; } catch { /* not chosen yet */ } return configDir(); }
function remember(which, folder) { const f = path.join(configDir(), "storage.json"); let d = {}; try { d = JSON.parse(fs.readFileSync(f, "utf8")); } catch { /* new */ } d[which] = folder; d.used = { ...(d.used || {}), [which]: false }; fs.mkdirSync(folder, { recursive: true }); fs.writeFileSync(f, JSON.stringify(d, null, 1)); }

// ------------------------------------------------------------------ windows
const origin = () => `http://127.0.0.1:${port}`;
const ours = (u) => { try { return new URL(u).origin === origin(); } catch { return false; } };
const web = { preload: path.join(__dirname, "preload.js"), contextIsolation: true, nodeIntegration: false, sandbox: true, spellcheck: false, backgroundThrottling: false };

function guard(w) {
  w.webContents.on("will-navigate", (e, u) => { if (!ours(u)) { e.preventDefault(); if (/^https:/.test(u)) shell.openExternal(u); } });
  w.webContents.setWindowOpenHandler(({ url }) => { if (ours(url) && new URL(url).pathname.startsWith("/stage/")) openStage(url, null, false); else if (ours(url) || /^https:/.test(url)) shell.openExternal(url); return { action: "deny" }; });
}
function openStudio() {
  if (studio) { studio.show(); studio.focus(); return; }
  studio = new BrowserWindow({ width: 1360, height: 900, minWidth: 760, minHeight: 560, backgroundColor: "#0d1117", show: false, title: "OpenAvatar Studio", autoHideMenuBar: true, webPreferences: web });
  guard(studio);
  studio.once("ready-to-show", () => studio?.show());
  studio.on("closed", () => { studio = null; });
  studio.loadURL(port && engine ? `${origin()}/studio#key=${TOKEN}` : `file://${path.join(__dirname, "wait.html")}`);
}
function openStage(url, id, kiosk) {
  const key = new URL(url).pathname;
  for (const [w, d] of displays) if (new URL(d.url).pathname === key) { if (d.kiosk === kiosk) { w.loadURL(url); w.focus(); return; } w.destroy(); }
  const s = screen.getAllDisplays().find((x) => x.id === id) || screen.getPrimaryDisplay(), b = s.bounds;
  const w = new BrowserWindow({ x: b.x + (kiosk ? 0 : 60), y: b.y + (kiosk ? 0 : 40), width: kiosk ? b.width : Math.min(1200, b.width - 120), height: kiosk ? b.height : Math.min(800, b.height - 120), backgroundColor: "#000000", autoHideMenuBar: true, title: "OpenAvatar", kiosk, fullscreen: kiosk, frame: !kiosk, webPreferences: web });
  displays.set(w, { url, screen: id, kiosk }); guard(w); w.loadURL(url);
  if (kiosk) { w.setMenu(null); w.webContents.on("before-input-event", (e, i) => { const k = i.key.toLowerCase(); if (i.type === "keyDown" && i.control && i.shift && k === "q") { e.preventDefault(); w.destroy(); if (!studio) openStudio(); } else if ((i.control && ["r", "w", "n", "t", "p", "+", "-", "0"].includes(k)) || k === "f5" || k === "f11" || (i.alt && k === "f4")) e.preventDefault(); }); w.on("close", (e) => { if (!quitting) e.preventDefault(); }); }
  // a display that has crashed or frozen comes back by itself
  w.webContents.on("render-process-gone", () => setTimeout(() => !w.isDestroyed() && w.loadURL(url), 1500));
  w.on("unresponsive", () => { w.webContents.forcefullyCrashRenderer(); });
  w.webContents.on("did-fail-load", (_e, code) => { if (code !== -3) setTimeout(() => !w.isDestroyed() && w.loadURL(url), 2000); });
  w.on("closed", () => { displays.delete(w); awake(); });
  awake();
}
function awake() { if (displays.size && blocker === null) blocker = powerSaveBlocker.start("prevent-display-sleep"); else if (!displays.size && blocker !== null) { powerSaveBlocker.stop(blocker); blocker = null; } }

// ------------------------------------------------------------------ start with the PC
const startupFile = () => path.join(app.getPath("userData"), "startup.json");
const startup = () => { try { const d = JSON.parse(fs.readFileSync(startupFile(), "utf8")); return { autostart: !!d.autostart, stages: Array.isArray(d.stages) ? d.stages.filter((s) => /^\/stage\/\w+#t=[\w-]+$/.test(s.url)) : [] }; } catch { return { autostart: false, stages: [] }; } };
function setStartup(d) {
  const clean = { autostart: !!d.autostart, stages: (d.stages || []).filter((s) => /^\/stage\/\w+#t=[\w-]+$/.test(s.url)).map((s) => ({ url: s.url, screen: Number.isInteger(s.screen) ? s.screen : null })) };
  fs.writeFileSync(startupFile(), JSON.stringify(clean, null, 1), { mode: 0o600 });
  if (process.platform === "linux") {
    const f = path.join(process.env.XDG_CONFIG_HOME || path.join(app.getPath("home"), ".config"), "autostart", "openavatar-studio.desktop");
    if (clean.autostart) { fs.mkdirSync(path.dirname(f), { recursive: true }); const exe = process.env.APPIMAGE || process.execPath; fs.writeFileSync(f, `[Desktop Entry]\nType=Application\nName=OpenAvatar Studio\nExec="${exe}" --hidden\nX-GNOME-Autostart-enabled=true\nX-GNOME-Autostart-Delay=5\n`); } else fs.rmSync(f, { force: true });
  } else app.setLoginItemSettings({ openAtLogin: clean.autostart, args: ["--hidden"] });
}

// ------------------------------------------------------------------ what the pages may ask for
const fromUs = (e) => ours(e.senderFrame?.url || "") && new URL(e.senderFrame.url).pathname === "/studio";
const handle = (name, fn) => ipcMain.handle(name, (e, ...a) => { if (!fromUs(e)) throw new Error("Not allowed."); return fn(...a); });
handle("pick-folder", async (start) => { const r = await dialog.showOpenDialog(studio, { title: "Choose a folder", defaultPath: typeof start === "string" && fs.existsSync(start) ? start : undefined, properties: ["openDirectory", "createDirectory"] }); return r.canceled ? null : r.filePaths[0]; });
handle("screens", () => { const p = screen.getPrimaryDisplay().id; return screen.getAllDisplays().map((d, i) => ({ id: d.id, primary: d.id === p, label: `${d.label || `Monitor ${i + 1}`}, ${d.size.width}×${d.size.height}${d.id === p ? " (main)" : ""}` })); });
handle("open-stage", (url, id, kiosk) => { if (!ours(url) || !new URL(url).pathname.startsWith("/stage/")) throw new Error("Not a display."); openStage(url, id, !!kiosk); });
handle("startup", startup);
handle("set-startup", setStartup);
handle("external", (u) => { if (/^https:/.test(u)) shell.openExternal(u); });

app.whenReady().then(async () => {
  if (!first) return; // the window of the instance that is already running comes to the front
  Menu.setApplicationMenu(DEV ? Menu.getApplicationMenu() : Menu.buildFromTemplate([{ role: "editMenu" }, { label: "View", submenu: [{ role: "reload" }, { role: "resetZoom" }, { role: "zoomIn" }, { role: "zoomOut" }, { role: "togglefullscreen" }] }]));
  session.defaultSession.setSpellCheckerEnabled(false); // it would fetch dictionaries from the internet
  session.defaultSession.setSpellCheckerLanguages([]);
  const may = new Set(["media", "fullscreen", "clipboard-sanitized-write", "clipboard-read", "pointerLock"]);
  session.defaultSession.setPermissionRequestHandler((wc, what, ok, d) => ok(may.has(what) && ours(d.requestingUrl || wc.getURL()) && (what !== "media" || !(d.mediaTypes || []).includes("video"))));
  session.defaultSession.setPermissionCheckHandler((_wc, what, from) => (may.has(what) || what === "speaker-selection") && (ours(from) || from === `${origin()}/`));
  const s = startup(), hidden = process.argv.includes("--hidden") && s.stages.length > 0;
  if (!hidden) openStudio();
  void startEngine().then(up, fail);
  screen.on("display-added", () => { for (const [w, d] of displays) if (d.kiosk && d.screen !== null) { const t = screen.getAllDisplays().find((x) => x.id === d.screen); if (t) { w.setKiosk(false); w.setBounds(t.bounds); w.setKiosk(true); } } }); // a projector that was switched on late
});
app.on("window-all-closed", () => app.quit());
app.on("activate", openStudio);
app.on("before-quit", (e) => {
  quitting = true;
  if (!engine) return;
  e.preventDefault(); const p = engine, t = setTimeout(() => p.kill("SIGKILL"), 9000);
  p.once("exit", () => { clearTimeout(t); app.quit(); }); p.kill("SIGTERM"); engine = null; setTimeout(() => {}, 0);
  for (const w of BrowserWindow.getAllWindows()) w.destroy();
});
