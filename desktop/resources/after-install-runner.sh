#!/bin/bash
# Runs after the .deb has been unpacked.
set -e
# one command for both: the kiosk program, and the engine's commands such as openavatar-runner doctor
rm -f /usr/bin/openavatar-runner
cat > /usr/bin/openavatar-runner <<'EOS'
#!/bin/sh
A="/opt/OpenAvatar Runner" R="/opt/OpenAvatar Runner/resources"
case "$1" in
  serve|run|open|models|storage|doctor|-h|--help|--version)
    export OPENAVATAR_APP=runner OPENAVATAR_UI="$R/ui" OPENAVATAR_BIN="$R/bin" PYTHONNOUSERSITE=1
    exec "$R/engine/python/bin/python3" -I -m openavatar "$@" ;;
esac
if [ -n "$DISPLAY" ]; then exec "$A/openavatar-runner" --ozone-platform=x11 "$@"; fi
exec "$A/openavatar-runner" "$@"
EOS
chmod 755 /usr/bin/openavatar-runner
chmod 4755 "/opt/OpenAvatar Runner/chrome-sandbox" || true
if [ -d /etc/apparmor.d ] && command -v apparmor_parser >/dev/null 2>&1; then
  cat > /etc/apparmor.d/openavatar-runner <<'EOS'
abi <abi/4.0>,
include <tunables/global>
profile openavatar-runner "/opt/OpenAvatar Runner/openavatar-runner" flags=(unconfined) {
  userns,
  include if exists <local/openavatar-runner>
}
EOS
  apparmor_parser --replace --write-cache --skip-read-cache /etc/apparmor.d/openavatar-runner 2>/dev/null || rm -f /etc/apparmor.d/openavatar-runner
fi
update-mime-database /usr/share/mime 2>/dev/null || true
update-desktop-database -q /usr/share/applications 2>/dev/null || true
