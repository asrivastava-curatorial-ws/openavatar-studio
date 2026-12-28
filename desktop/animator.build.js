// How the Animator is packed: its own pages, and the engine without speech and language models. Used by scripts/build.sh.
"use strict";
const studio = require("./studio.build.js");
const TITLE = "OpenAvatar Animator", SLUG = "openavatar-animator";
const unused = ["onnxruntime*", "sherpa_onnx*", "pypdfium2*", "PIL", "pillow*", "zstandard*", "segno*", "google", "protobuf*", "flatbuffers*", "openavatar/data/{examples,samples}", "openavatar/data/*.{onnx,gz}"];
const without = ["python/lib/python3.12/site-packages", "python/Lib/site-packages"].flatMap((s) => unused.map((n) => `!${s}/${n}{,/**}`)); // the second one is Windows

module.exports = {
  ...studio,
  appId: "in.gov.ncsm.openavatar.animator",
  productName: TITLE,
  extraMetadata: { name: SLUG, productName: TITLE, main: "animator.js", desktopName: `${SLUG}.desktop`, description: "Moves a physical figure as an OpenAvatar moves: motors, lights and shows" },
  files: ["animator.js", "animator-preload.js", "common.js", "wait.html", "tray.png"],
  extraResources: [
    { from: "build/engine", to: "engine", filter: ["**/*", ...without] },
    { from: "../ui/dist-animator", to: "ui" },
    { from: "../LICENSES", to: "LICENSES" },
    { from: "../LICENSE", to: "LICENSE-OpenAvatar-Animator.txt" },
  ],
  fileAssociations: [
    { ext: "oaf", name: "OpenAvatar figure", description: "OpenAvatar figure", mimeType: "application/x-openavatar-figure", role: "Editor" },
    { ext: "oas", name: "OpenAvatar show", description: "OpenAvatar show", mimeType: "application/x-openavatar-show", role: "Editor" },
  ],
  linux: {
    ...studio.linux, icon: "resources/icons-animator", executableName: SLUG, synopsis: "Animatronic figures that move as an OpenAvatar moves", artifactName: "OpenAvatar-Animator-${version}-${arch}.${ext}",
  },
  deb: {
    ...studio.deb, depends: studio.deb.depends.filter((d) => d !== "libgomp1"), recommends: ["libvulkan1"],
    desktop: { entry: { Keywords: "animatronics;servo;arduino;avatar;robot;museum;" } },
    afterInstall: "resources/after-install-animator.sh", afterRemove: "resources/after-remove-animator.sh",
  },
  win: { ...studio.win, icon: "resources/win/animator.ico", extraFiles: [{ from: `resources/win/${SLUG}.cmd`, to: `${SLUG}.cmd` }] },
  nsis: { ...studio.nsis, artifactName: "OpenAvatar-Animator-${version}-setup.${ext}" },
  mac: { ...studio.mac, icon: "resources/mac/animator.icns", artifactName: "OpenAvatar-Animator-${version}-mac-${arch}.${ext}", extraResources: [{ from: `resources/mac/${SLUG}`, to: SLUG }] },
};
