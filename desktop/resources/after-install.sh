#!/bin/bash
# Runs after the .deb has been unpacked.
set -e
ln -sf "/opt/OpenAvatar Studio/openavatar-studio" /usr/bin/openavatar-studio
# the command-line tool: openavatar doctor, openavatar models, openavatar storage ...
cat > /usr/bin/openavatar <<'EOS'
#!/bin/sh
R="/opt/OpenAvatar Studio/resources"
export OPENAVATAR_UI="$R/ui" OPENAVATAR_PACKS="$R/packs" OPENAVATAR_BIN="$R/bin" PYTHONNOUSERSITE=1
exec "$R/engine/python/bin/python3" -I -m openavatar "$@"
EOS
chmod 755 /usr/bin/openavatar
chmod 4755 "/opt/OpenAvatar Studio/chrome-sandbox" || true
if [ -d /etc/apparmor.d ] && command -v apparmor_parser >/dev/null 2>&1; then
  cat > /etc/apparmor.d/openavatar-studio <<'EOS'
abi <abi/4.0>,
include <tunables/global>
profile openavatar-studio "/opt/OpenAvatar Studio/openavatar-studio" flags=(unconfined) {
  userns,
  include if exists <local/openavatar-studio>
}
EOS
  apparmor_parser --replace --write-cache --skip-read-cache /etc/apparmor.d/openavatar-studio 2>/dev/null || rm -f /etc/apparmor.d/openavatar-studio
fi
update-desktop-database -q /usr/share/applications 2>/dev/null || true
