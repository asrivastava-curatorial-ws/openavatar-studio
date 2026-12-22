#!/bin/bash
# Your models and projects folders are never touched.
case "$1" in upgrade|1) exit 0;; esac
rm -f /usr/bin/openavatar-studio /usr/bin/openavatar /etc/apparmor.d/openavatar-studio
