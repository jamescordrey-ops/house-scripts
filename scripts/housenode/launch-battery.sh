#!/usr/bin/env bash
exec /var/home/hermes/run-drive-battery.sh "$2" "$3" > /var/home/hermes/battery-$1.log 2>&1
