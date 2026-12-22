#!/bin/bash
# Your projects, models and settings are never touched.
case "$1" in upgrade|1) exit 0;; esac
rm -f /usr/bin/openavatar-runner /etc/apparmor.d/openavatar-runner
update-mime-database /usr/share/mime 2>/dev/null || true
