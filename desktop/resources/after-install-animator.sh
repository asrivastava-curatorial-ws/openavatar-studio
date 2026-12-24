#!/bin/bash
# Runs after the .deb has been unpacked.
set -e
# one command for both: the program, and the engine's commands such as openavatar-animator boards
rm -f /usr/bin/openavatar-animator
cat > /usr/bin/openavatar-animator <<'EOS'
#!/bin/sh
A="/opt/OpenAvatar Animator" R="/opt/OpenAvatar Animator/resources"
case "$1" in
  serve|boards|install|add|storage|-h|--help|--version)
    export OPENAVATAR_APP=animator OPENAVATAR_UI="$R/ui" PYTHONNOUSERSITE=1
    exec "$R/engine/python/bin/python3" -I -m openavatar "$@" ;;
esac
exec "$A/openavatar-animator" "$@"
EOS
chmod 755 /usr/bin/openavatar-animator
sed -i 's|^Exec="/opt/OpenAvatar Animator/openavatar-animator".*%U|Exec=/usr/bin/openavatar-animator %F|' /usr/share/applications/openavatar-animator.desktop || true
chmod 4755 "/opt/OpenAvatar Animator/chrome-sandbox" || true
if [ -d /etc/apparmor.d ] && command -v apparmor_parser >/dev/null 2>&1; then
  cat > /etc/apparmor.d/openavatar-animator <<'EOS'
abi <abi/4.0>,
include <tunables/global>
profile openavatar-animator "/opt/OpenAvatar Animator/openavatar-animator" flags=(unconfined) {
  userns,
  include if exists <local/openavatar-animator>
}
EOS
  apparmor_parser --replace --write-cache --skip-read-cache /etc/apparmor.d/openavatar-animator 2>/dev/null || rm -f /etc/apparmor.d/openavatar-animator
fi
# whoever sits at this PC may use motor boards at once, and the modem service leaves them alone
mkdir -p /etc/udev/rules.d
{
  echo '# Motor boards for OpenAvatar Animator: Arduino, CH340/CH343, FTDI, CP210x, Raspberry Pi Pico, ESP32, Pololu, Adafruit, SparkFun, Teensy'
  for v in 2341 2a03 1a86 0403 10c4 2e8a 303a 1ffb 239a 1b4f 16c0; do
    echo "SUBSYSTEM==\"tty\", ATTRS{idVendor}==\"$v\", TAG+=\"uaccess\", ENV{ID_MM_DEVICE_IGNORE}=\"1\", ENV{ID_MM_PORT_IGNORE}=\"1\""
  done
} > /etc/udev/rules.d/70-openavatar-animator.rules
udevadm control --reload-rules 2>/dev/null || true
udevadm trigger --subsystem-match=tty 2>/dev/null || true
update-mime-database /usr/share/mime 2>/dev/null || true
update-desktop-database -q /usr/share/applications 2>/dev/null || true
