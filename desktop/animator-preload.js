// The few things the pages of the Animator may ask the desktop program to do. The avatar's display gets nothing.
"use strict";
const { contextBridge, ipcRenderer } = require("electron");
if (location.pathname === "/animator") contextBridge.exposeInMainWorld("openavatar", { pickFolder: (start) => ipcRenderer.invoke("pick-folder", start), savePdf: (name) => ipcRenderer.invoke("save-pdf", name) });
