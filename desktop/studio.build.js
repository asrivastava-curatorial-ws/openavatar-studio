// How the Studio is packed for Linux, Windows and macOS. The Runner and the Animator start from these settings. Used by scripts/build.sh.
"use strict";
const signed = Boolean(process.env.CSC_LINK || process.env.CSC_NAME); // with a certificate from Apple; without one the app gets a signature that only says that it is complete
const rights = require("node:path").join(__dirname, "resources/mac/rights.plist");

module.exports = {
  appId: "in.gov.ncsm.openavatar",
  productName: "OpenAvatar Studio",
  copyright: "Copyright © 2026 Abhisht Srivastava and contributors",
  directories: { output: "../release", buildResources: "resources" },
  files: ["main.js", "common.js", "preload.js", "wait.html"],
  asar: true,
  compression: "normal",
  electronLanguages: ["en", "en-US", "hi", "kn"],
  extraResources: [
    { from: "build/engine", to: "engine" },
    { from: "../ui/dist", to: "ui" },
    { from: "build/packs", to: "packs" },
    { from: "build/bin", to: "bin" },
    { from: "../LICENSES", to: "LICENSES" },
    { from: "../LICENSE", to: "LICENSE-OpenAvatar-Studio.txt" },
  ],
  publish: [{ provider: "github", owner: "asrivastava-curatorial-ws", repo: "openavatar-studio" }],

  linux: {
    target: ["deb", "AppImage"], category: "Education", icon: "resources/icons", executableName: "openavatar-studio", syncDesktopName: true,
    maintainer: "Abhisht Srivastava <a.srivastava@ncsm.gov.in>", synopsis: "Talking avatars for museums", artifactName: "OpenAvatar-Studio-${version}-${arch}.${ext}",
  },
  deb: {
    depends: ["libgtk-3-0", "libnotify4", "libnss3", "libxss1", "libxtst6", "xdg-utils", "libatspi2.0-0", "libuuid1", "libsecret-1-0", "libgomp1", "libasound2 | libasound2t64"],
    recommends: ["libvulkan1", "tesseract-ocr", "tesseract-ocr-hin", "tesseract-ocr-kan", "tesseract-ocr-asm"],
    fpm: ["--deb-compression-level", "9"], afterInstall: "resources/after-install.sh", afterRemove: "resources/after-remove.sh",
  },

  win: { target: [{ target: "nsis", arch: ["x64"] }], icon: "resources/win/studio.ico", extraFiles: [{ from: "resources/win/openavatar.cmd", to: "openavatar.cmd" }] },
  nsis: {
    oneClick: false, perMachine: true, allowToChangeInstallationDirectory: true, // for everybody who uses the PC, so also for the account of a kiosk
    include: "resources/win/installer.nsh", artifactName: "OpenAvatar-Studio-${version}-setup.${ext}",
  },

  mac: {
    target: ["dmg"], category: "public.app-category.education", icon: "resources/mac/studio.icns", minimumSystemVersion: "14.0", artifactName: "OpenAvatar-Studio-${version}-mac-${arch}.${ext}",
    extraResources: [{ from: "resources/mac/openavatar", to: "openavatar" }],
    hardenedRuntime: true, gatekeeperAssess: false, entitlements: rights, entitlementsInherit: rights,
    ...(signed ? {} : { identity: "-", timestamp: "none" }),
    // only programs and their libraries carry a signature of their own; the seal of the app covers the rest
    signIgnore: ["/Resources/(ui|packs|LICENSES)/", "/Resources/engine/.*\\.(pyc|py|txt|gz|bin|onnx|npy|npz|png|webp|jpg|ttf|ttc|otf|json|hex|uf2|exe|wav|ogg|mp3|pdf|zip|whl|dat|dic|zstd|glb|docx|pptx|xlsx|odt)$"],
    extendInfo: {
      NSMicrophoneUsageDescription: "OpenAvatar listens to the questions that visitors ask.",
      NSCameraUsageDescription: "OpenAvatar Animator can copy your movements with the camera. Pictures stay on this Mac.",
      NSLocalNetworkUsageDescription: "OpenAvatar talks with its other programs, with kiosks and with motor boards in your network.",
    },
  },
  dmg: { sign: false },
};
