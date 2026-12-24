#!/bin/bash
# Your figures, shows and settings are never touched.
case "$1" in upgrade|1) exit 0;; esac
rm -f /usr/bin/openavatar-animator /etc/apparmor.d/openavatar-animator /etc/udev/rules.d/70-openavatar-animator.rules
udevadm control --reload-rules 2>/dev/null || true
update-mime-database /usr/share/mime 2>/dev/null || true
