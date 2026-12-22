// The few things the Studio page may ask the desktop app to do. Displays get nothing.
"use strict";
const { contextBridge, ipcRenderer } = require("electron");
if (location.pathname === "/studio") {
  const ask = (n) => (...a) => ipcRenderer.invoke(n, ...a);
  contextBridge.exposeInMainWorld("openavatar", { pickFolder: ask("pick-folder"), screens: ask("screens"), openStage: ask("open-stage"), startup: ask("startup"), setStartup: ask("set-startup"), saveAs: ask("save-as"), openExternal: ask("external") });
}
