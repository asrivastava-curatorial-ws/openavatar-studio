// How the Runner is packed: like the Studio, but without its pages, characters and examples. Used by scripts/build.sh.
"use strict";
const studio = require("./studio.build.js");
const TITLE = "OpenAvatar Runner", SLUG = "openavatar-runner";

module.exports = {
  ...studio,
  appId: "in.gov.ncsm.openavatar.runner",
  productName: TITLE,
  extraMetadata: { name: SLUG, productName: TITLE, main: "runner.js", desktopName: `${SLUG}.desktop`, description: "Plays OpenAvatar projects on kiosks, holograms, 3D screens and headsets" },
  files: ["runner.js", "runner-preload.js", "common.js", "dark.html"],
  extraResources: [
    { from: "build/engine", to: "engine", filter: ["**/*", "!**/openavatar/data/examples{,/**}", "!**/openavatar/data/samples{,/**}"] },
    { from: "../ui/dist-runner", to: "ui" },
    { from: "build/bin", to: "bin" }, // for cloned voices
    { from: "build/packs/voices-zonos3", to: "packs/voices-zonos3" },
    { from: "../LICENSES", to: "LICENSES" },
    { from: "../LICENSE", to: "LICENSE-OpenAvatar-Runner.txt" },
  ],
  fileAssociations: [
    { ext: "oav", name: "OpenAvatar project", description: "OpenAvatar project", mimeType: "application/x-openavatar-project", role: "Viewer" },
    { ext: "oam", name: "OpenAvatar models", description: "OpenAvatar models", mimeType: "application/x-openavatar-models", role: "Viewer" },
  ],
  linux: {
    ...studio.linux, icon: "resources/icons-runner", executableName: SLUG, synopsis: "Kiosk player for OpenAvatar projects", artifactName: "OpenAvatar-Runner-${version}-${arch}.${ext}",
  },
  deb: {
    ...studio.deb, recommends: ["libvulkan1"],
    desktop: { entry: { Keywords: "kiosk;avatar;hologram;museum;", Actions: "Setup;" }, desktopActions: { Setup: { Name: "Set-up", Exec: `/usr/bin/${SLUG} --setup` } } },
    afterInstall: "resources/after-install-runner.sh", afterRemove: "resources/after-remove-runner.sh",
  },
  win: { ...studio.win, icon: "resources/win/runner.ico", extraFiles: [{ from: `resources/win/${SLUG}.cmd`, to: `${SLUG}.cmd` }] },
  nsis: { ...studio.nsis, artifactName: "OpenAvatar-Runner-${version}-setup.${ext}" },
  mac: { ...studio.mac, icon: "resources/mac/runner.icns", artifactName: "OpenAvatar-Runner-${version}-mac-${arch}.${ext}", extraResources: [{ from: `resources/mac/${SLUG}`, to: SLUG }] },
};
