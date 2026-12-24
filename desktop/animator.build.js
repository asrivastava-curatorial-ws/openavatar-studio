// How the Animator is packed: its own pages, and the engine without speech and language models. Used by scripts/build.sh.
"use strict";
const studio = require("./package.json").build;
const TITLE = "OpenAvatar Animator", SLUG = "openavatar-animator", S = "python/lib/python3.12/site-packages", D = `${S}/openavatar/data`;
const unused = ["onnxruntime*", "sherpa_onnx*", "pypdfium2*", "PIL", "pillow*", "zstandard*", "segno*", "google", "protobuf*", "flatbuffers*"].map((n) => `!${S}/${n}{,/**}`);

module.exports = {
  ...studio,
  appId: "in.gov.ncsm.openavatar.animator",
  productName: TITLE,
  extraMetadata: { name: SLUG, productName: TITLE, main: "animator.js", desktopName: `${SLUG}.desktop`, description: "Moves a physical figure as an OpenAvatar moves: motors, lights and shows" },
  files: ["animator.js", "animator-preload.js", "common.js", "wait.html", "tray.png"],
  extraResources: [
    { from: "build/engine", to: "engine", filter: ["**/*", ...unused, `!${D}/{examples,samples}{,/**}`, `!${D}/*.{onnx,gz}`] },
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
  win: { ...studio.win, icon: "resources/icons-animator/512x512.png" },
  nsis: { ...studio.nsis, artifactName: "OpenAvatar-Animator-${version}-setup.${ext}" },
};
