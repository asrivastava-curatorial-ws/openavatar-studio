// What pages may ask of the Runner: displays may call the set-up, the set-up may go away again and choose folders.
"use strict";
const { contextBridge, ipcRenderer } = require("electron");
const call = () => ipcRenderer.send("open-setup");
if (location.pathname === "/setup") contextBridge.exposeInMainWorld("openavatar", { closeSetup: () => ipcRenderer.send("close-setup"), pickFolder: (start) => ipcRenderer.invoke("pick-folder", start) });
else if (location.pathname.startsWith("/stage/")) {
  contextBridge.exposeInMainWorld("openavatar", { openSetup: call });
  if (location.protocol === "https:") { // a display that runs on another PC does not know about this one: a finger held in the top left corner
    let t = 0; const end = () => clearTimeout(t);
    addEventListener("pointerdown", (e) => { end(); if (e.clientX < 90 && e.clientY < 90) t = setTimeout(call, 4000); }, true);
    addEventListener("pointerup", end, true); addEventListener("pointercancel", end, true);
  }
}
