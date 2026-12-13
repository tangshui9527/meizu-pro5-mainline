#!/bin/sh
# Log every fastboot appearance with a timestamp, until killed.
LOG=out/fastboot-watch.log
: > "$LOG"
prev=none
while :; do
	if f=$(perl -e 'alarm 2; exec @ARGV' fastboot devices 2>/dev/null) && [ -n "$f" ]; then
		[ "$prev" = none ] && echo "$(date '+%H:%M:%S') FASTBOOT APPEARED $f" >> "$LOG"
		prev=yes
	else
		[ "$prev" = yes ] && echo "$(date '+%H:%M:%S') fastboot gone" >> "$LOG"
		prev=none
	fi
	sleep 1
done
