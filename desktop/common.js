// What both programs need, the Studio and the Runner: the engine with its own Python, safe pages, and a screen that stays on.
"use strict";
const { app, dialog, powerSaveBlocker, session, shell, systemPreferences } = require("electron");
const { spawn } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");

const DEV = !app.isPackaged, WIN = process.platform === "win32", MAC = process.platform === "darwin";
const RES = DEV ? path.join(__dirname, "build") : process.resourcesPath;
const RESTART = 75; // the engine asks to be started again

function begin(name, id) {
  app.setName(name);
  if (WIN) app.setAppUserModelId(id); // the same as in the Start menu, so that the taskbar shows one icon
  app.commandLine.appendSwitch("autoplay-policy", "no-user-gesture-required"); // a kiosk must be able to greet visitors
  app.commandLine.appendSwitch("ignore-gpu-blocklist");
  app.commandLine.appendSwitch("disable-component-update"); // works offline: nothing is fetched behind the curator's back
  app.commandLine.appendSwitch("disable-background-networking");
}

/** Does somebody answer there? Windows and macOS would let us take the port of a program that listens at all addresses. */
const taken = (port) => new Promise((ok) => { const s = net.connect({ port, host: "127.0.0.1" }), end = (yes) => { s.destroy(); ok(yes); }; s.setTimeout(300, () => end(false)); s.once("connect", () => end(true)); s.once("error", () => end(false)); });
const freePort = async (want) => (want && (await taken(want)) ? freePort(0) : new Promise((ok) => { const s = net.createServer(); s.once("error", () => (want ? ok(freePort(0)) : ok(0))); s.listen(want, "127.0.0.1", () => { const p = s.address().port; s.close(() => ok(p)); }); }));

/** Our engine as a child of this program. When it stops, it is started again; the pages reconnect by themselves. */
class Engine {
  constructor({ port, env = {}, packs = false, ui = "dist" }) {
    this.want = port; this.port = 0; this.env = env; this.packs = packs; this.ui = ui; this.token = crypto.randomBytes(32).toString("base64url");
    this.ready = false; this.process = null; this.lines = []; this.falls = []; this.ending = this.leaving = false;
    this.onReady = () => {}; this.onFail = () => {}; this.onTell = () => {};
  }
  get origin() { return `http://127.0.0.1:${this.port}`; }
  ours(u) { try { return new URL(u).origin === this.origin; } catch { return false; } }
  start() { void this.run().then(() => this.onReady(), (e) => this.ending || this.onFail(e)); }
  async run() {
    this.port = this.port || (await freePort(this.want));
    const dev = process.env.OPENAVATAR_PYTHON, py = dev || path.join(RES, "engine", "python", WIN ? "python.exe" : "bin/python3"), at = (name, there) => (DEV && !fs.existsSync(path.join(RES, name)) ? path.join(__dirname, "..", there) : path.join(RES, name));
    const env = { ...process.env, OPENAVATAR_SUPERVISED: "1", OPENAVATAR_TOKEN: this.token, OPENAVATAR_UI: at("ui", `ui/${this.ui}`), OPENAVATAR_BIN: at("bin", "bin"), PYTHONUNBUFFERED: "1", ...(this.packs ? { OPENAVATAR_PACKS: at("packs", "packs") } : {}), ...this.env };
    env.OPENAVATAR_PARENT = String(process.pid); // the engine ends with us, even if we crash
    if (MAC) env.PATH = `/opt/homebrew/bin:/usr/local/bin:${env.PATH || "/usr/bin:/bin"}`; // programs started from the Dock do not know these
    if (WIN) { for (const k of Object.keys(env)) if (/^path$/i.test(k)) delete env[k]; env.PATH = `${path.dirname(process.execPath)};${process.env.PATH || ""}`; } // a PC without a driver for its graphics card has no Vulkan; here is one that says so politely
    for (const k of ["PYTHONHOME", "PYTHONPATH", "LD_LIBRARY_PATH", "APPDIR_LIBRARY_PATH"]) delete env[k]; // the bundled Python must not see the system's
    if (!dev) env.PYTHONNOUSERSITE = "1";
    return new Promise((ok, no) => {
      const p = (this.process = spawn(py, [...(dev ? [] : ["-I", "-B"]), "-X", "utf8", "-m", "openavatar", "serve", "--port", String(this.port), "--port-fixed"], { env, stdio: ["ignore", "pipe", "pipe"], windowsHide: true })); let up = false;
      const read = (d) => { for (const l of String(d).split("\n")) if (l.trim()) { this.lines = [...this.lines.slice(-30), l]; if (l.startsWith("READY")) { up = this.ready = true; ok(); } else if (l.startsWith("SHELL ")) this.onTell(l.slice(6).trim()); } };
      p.stdout.on("data", read); p.stderr.on("data", read);
      p.on("error", (e) => no(new Error(`The engine could not be started: ${e.message}`)));
      p.on("exit", (code) => {
        this.process = null; this.ready = false;
        if (this.ending) return;
        if (code === RESTART) { if (up) this.start(); else this.run().then(ok, no); return; }
        if (!up) { no(new Error(this.lines.slice(-6).join("\n") || `The engine stopped with code ${code}.`)); return; }
        this.falls = [...this.falls.filter((t) => Date.now() - t < 120000), Date.now()];
        if (this.falls.length >= 5) { this.onFail(new Error(`The engine keeps stopping.\n\n${this.lines.slice(-6).join("\n")}`)); return; }
        setTimeout(() => this.start(), 700 * this.falls.length);
      });
    });
  }
  /** Asks the engine something in the name of the owner of this PC. */
  async ask(method, route, data) {
    const r = await fetch(this.origin + route, { method, headers: { authorization: `Bearer ${this.token}`, ...(data ? { "content-type": "application/json" } : {}) }, body: data ? JSON.stringify(data) : undefined, signal: AbortSignal.timeout(15000) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `The engine answered with ${r.status}.`);
    return r.json();
  }
  /** On quitting: let it close its files and its helpers first. */
  quit(event) {
    this.ending = true; const p = this.process; if (!p) return;
    event.preventDefault(); if (this.leaving) return;
    this.leaving = true; const end = () => (WIN ? spawn("taskkill", ["/pid", String(p.pid), "/t", "/f"], { windowsHide: true, stdio: "ignore" }).on("error", () => p.kill()) : p.kill("SIGKILL")), t = setTimeout(end, 9000);
    p.once("exit", () => { clearTimeout(t); app.quit(); });
    if (WIN) void this.ask("POST", "/api/quit").catch(end); else p.kill("SIGTERM"); // Windows has no friendly signal
  }
}

// ------------------------------------------------------------------ folders, and what to do when one is missing
const configDir = (slug, title) => (WIN || MAC ? path.join((WIN && process.env.APPDATA) || app.getPath("appData"), title) : path.join(process.env.XDG_CONFIG_HOME || path.join(app.getPath("home"), ".config"), slug));
function logDir(config) { try { const d = path.join(JSON.parse(fs.readFileSync(path.join(config, "storage.json"), "utf8")).projects, "logs"); if (fs.existsSync(d)) return d; } catch { /* not chosen yet */ } return config; }
function remember(config, which, folder) { const f = path.join(config, "storage.json"); let d = {}; try { d = JSON.parse(fs.readFileSync(f, "utf8")); } catch { /* new */ } d[which] = folder; d.used = { ...(d.used || {}), [which]: false }; fs.mkdirSync(folder, { recursive: true }); fs.mkdirSync(config, { recursive: true }); fs.writeFileSync(f, JSON.stringify(d, null, 1)); }
const missingFolder = (e) => /drive connected|cannot be found/.test(e.message);
/** Tells what went wrong and offers a way out. Returns false if the program should close. */
async function askAbout(e, { title, config, folder }) {
  const missing = missingFolder(e);
  const { response: n } = await dialog.showMessageBox({ type: "error", title, message: missing ? "A folder is missing" : "The engine did not start", detail: e.message.replace(/ To choose another folder, run:.*$/s, "").slice(-1200), buttons: missing ? ["Try again", "Choose another folder", "Quit"] : ["Try again", "Open log folder", "Quit"], defaultId: 0, cancelId: 2 });
  if (n === 2) return false;
  if (n === 1 && missing) { const which = /The models folder/.test(e.message) ? "models" : "projects", r = await dialog.showOpenDialog({ title: `Choose the ${which} folder`, properties: ["openDirectory", "createDirectory"] }); if (!r.canceled) remember(config, which, path.join(r.filePaths[0], folder, which)); }
  else if (n === 1) void shell.openPath(logDir(config));
  return true;
}

// ------------------------------------------------------------------ pages
/** Pages get a microphone and nothing else, and only if `ours` says that they are ours. A camera only those of the Animator, `sees`. */
function permit(ours, sees = () => false) {
  const s = session.defaultSession, may = new Set(["media", "fullscreen", "clipboard-sanitized-write", "clipboard-read", "pointerLock"]);
  s.setSpellCheckerEnabled(false); s.setSpellCheckerLanguages([]); // it would fetch dictionaries from the internet
  s.setPermissionRequestHandler((wc, what, ok, d) => {
    const kinds = d.mediaTypes || [], yes = may.has(what) && ours(d.requestingUrl || wc.getURL()) && (what !== "media" || !kinds.includes("video") || sees(d.requestingUrl || wc.getURL()));
    if (!yes || !MAC || what !== "media") { ok(yes); return; }
    void Promise.all(kinds.map((k) => systemPreferences.askForMediaAccess(k === "video" ? "camera" : "microphone"))).then((all) => ok(all.every(Boolean)), () => ok(false)); // macOS asks the person at the PC, once
  });
  s.setPermissionCheckHandler((_wc, what, from) => (may.has(what) || what === "speaker-selection") && ours(from));
}
/** A display that has crashed or frozen, or could not be loaded, comes back by itself. */
function steady(contents, again, note = () => {}) {
  const soon = (ms) => setTimeout(() => !contents.isDestroyed() && again(), ms);
  contents.on("render-process-gone", (_e, d) => { if (d.reason === "clean-exit") return; note(`a page has stopped (${d.reason}, code ${d.exitCode}) and is opened again`); soon(1500); });
  contents.on("unresponsive", () => { note("a page does not answer any more and is opened again"); contents.forcefullyCrashRenderer(); });
  contents.on("did-fail-load", (_e, code, text, _u, main) => { if (main && code !== -3) { note(`a page could not be loaded: ${text || code}`); soon(2000); } });
}
/** A small diary beside the engine's log: what happened to windows and monitors. */
function diary(file) {
  return (text) => { try { if (fs.existsSync(file) && fs.statSync(file).size > 500_000) fs.renameSync(file, `${file}.old`); fs.appendFileSync(file, `${new Date().toLocaleString("sv")} ${text}\n`); } catch { /* no reason to stop */ } };
}
/** Keys with which a visitor could leave or change the display. */
const forbidden = (i) => { const k = i.key.toLowerCase(); return ((i.control || (MAC && i.meta)) && ["r", "w", "n", "t", "p", "q", "o", "s", "u", "f", "h", "j", "+", "-", "0"].includes(k)) || ["f1", "f3", "f5", "f6", "f7", "f11", "f12", "contextmenu"].includes(k) || (i.alt && ["f4", "arrowleft", "arrowright", "home"].includes(k)); };

let blocker = null;
function stayAwake(on) { if (on && blocker === null) blocker = powerSaveBlocker.start("prevent-display-sleep"); else if (!on && blocker !== null) { powerSaveBlocker.stop(blocker); blocker = null; } }

/** Started by the system, with nobody at the PC. */
function byItself() { if (!MAC) return process.argv.includes("--hidden"); try { return app.getLoginItemSettings().wasOpenedAtLogin; } catch { return false; } }
/** How the command-line tool of this program is called here. */
const command = (slug) => (WIN ? `"${path.join(path.dirname(process.execPath), `${slug}.cmd`)}"` : MAC ? `"${path.join(RES, slug)}"` : slug);
/** macOS takes the first menu for the program's own, and knows copy and paste only from a menu. */
const menu = (rest) => [...(MAC ? [{ role: "appMenu" }] : []), { role: "editMenu" }, ...rest];

/** Starting together with the PC. */
function startWithPc(on, slug, title, args) {
  if (process.platform !== "linux") { app.setLoginItemSettings({ openAtLogin: on, args }); return; }
  const f = path.join(process.env.XDG_CONFIG_HOME || path.join(app.getPath("home"), ".config"), "autostart", `${slug}.desktop`);
  if (!on) { fs.rmSync(f, { force: true }); return; }
  const ours = `/usr/bin/${slug}`, exe = process.env.APPIMAGE || (!DEV && fs.existsSync(ours) ? ours : process.execPath);
  const text = `[Desktop Entry]\nType=Application\nName=${title}\nExec="${exe}" ${args.join(" ")}\nX-GNOME-Autostart-enabled=true\nX-GNOME-Autostart-Delay=5\n`;
  try { if (fs.readFileSync(f, "utf8") === text) return; } catch { /* not there yet */ }
  fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, text);
}

module.exports = { DEV, MAC, WIN, Engine, askAbout, begin, byItself, command, configDir, diary, forbidden, menu, missingFolder, permit, startWithPc, stayAwake, steady };
