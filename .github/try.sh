#!/usr/bin/env bash
# Installs the packages that this Linux PC or Mac has just made, as a person would, and tries them: commands, engines, and the whole programs with their windows.
# Used by .github/workflows/release.yml; pictures and logs end up in tried/. Windows has try.ps1.
set -euo pipefail
cd "$(dirname "$0")/.."
T=${RUNNER_TEMP:-/tmp}/openavatar-try
rm -rf "$T" tried && mkdir -p "$T" tried
say() { printf '\n==> %s\n' "$*"; }

say "Install"
if [[ $(uname -s) == Darwin ]]; then
  for f in release/OpenAvatar-*.dmg; do
    at=$(hdiutil attach -nobrowse -readonly "$f" | sed -n 's|.*\(/Volumes/.*\)|\1|p' | head -1)
    for a in "$at"/OpenAvatar*.app; do ditto "$a" "/Applications/$(basename "$a")"; done
    hdiutil detach "$at" > /dev/null || hdiutil detach -force "$at" > /dev/null || true
  done
  for a in Studio Runner Animator; do codesign --verify --deep --strict "/Applications/OpenAvatar $a.app" && echo "OpenAvatar $a: the seal is whole"; done
  program() { echo "/Applications/OpenAvatar $1.app/Contents/MacOS/OpenAvatar $1"; }
  command_of() { echo "/Applications/OpenAvatar $1.app/Contents/Resources/$2"; }
  picture() { screencapture -x "tried/$1.png" || true; }
else
  sudo apt-get update -q && sudo apt-get install -y -q xvfb imagemagick ./release/*.deb
  program() { echo "/usr/bin/openavatar-$(tr '[:upper:]' '[:lower:]' <<< "$1")"; }
  command_of() { echo "/usr/bin/$2"; }
  picture() { import -window root "tried/$1.png" 2> /dev/null || true; }
  if [[ ! ${DISPLAY:-} ]]; then export DISPLAY=:99; Xvfb :99 -screen 0 1440x900x24 > /dev/null 2>&1 & sleep 2; fi
fi

say "Commands"
studio=$(command_of Studio openavatar) runner=$(command_of Runner openavatar-runner) animator=$(command_of Animator openavatar-animator)
"$studio" storage --models "$T/models" --projects "$T/projects"
"$studio" models list
"$studio" project new Hall
"$studio" project save Hall "$T/hall.oav"
"$runner" storage --models "$T/models" --projects "$T/runner"
"$runner" open "$T/hall.oav"
"$animator" storage --projects "$T/figures"
"$animator" boards

logs() { find "$T" -name engine.log -exec sh -c 'echo "--- $1"; tail -n 40 "$1"' _ {} \; ; }
try() { # name and port of a program: it must start, show its engine, stay, and leave nothing behind
  say "OpenAvatar $1"
  "$(program "$1")" > "tried/$1.log" 2>&1 &
  local pid=$! ok=
  for _ in $(seq 90); do curl -fsS "http://127.0.0.1:$2/api/health" 2> /dev/null && ok=1 && break; sleep 1; done
  sleep 10; picture "$1"
  [[ $ok ]] && kill -0 $pid || { echo "OpenAvatar $1 did not start:"; tail -n 40 "tried/$1.log"; logs; return 1; }
  kill -TERM $pid
  for _ in $(seq 25); do pgrep -f "OpenAvatar $1.*/engine/python/" > /dev/null || { echo " started and closed"; return 0; }; sleep 1; done
  echo "The engine of OpenAvatar $1 stayed behind."; logs; return 1
}
try Studio 8765
try Runner 8775
try Animator 8785
say "All three work"
