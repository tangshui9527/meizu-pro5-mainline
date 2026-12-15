#!/bin/sh
# Run on the phone, after Ubuntu has become the real root. Each action is
# separate so command aliases and Wi-Fi service repair can be verified alone.
set -eu

case ${1:-} in
	aliases|helper|keepalive) ACTION=$1 ;;
	*) echo "usage: $0 aliases|helper|keepalive" >&2; exit 2 ;;
esac
[ "$(id -u)" = 0 ] || { echo "root required" >&2; exit 1; }
[ -d /run/systemd/system ] || { echo "Ubuntu systemd root required" >&2; exit 1; }
[ -x /usr/bin/systemctl ] || { echo "systemctl missing" >&2; exit 1; }

if [ "$ACTION" = helper ]; then
	[ -x /dev/pro5-reboot ] || { echo "/dev/pro5-reboot missing" >&2; exit 1; }
	path=/usr/local/sbin/pro5-reboot
	if [ -e "$path" ] || [ -L "$path" ]; then
		[ -L "$path" ] && [ "$(readlink "$path")" = /dev/pro5-reboot ] || {
			echo "refusing to replace $path" >&2; exit 1;
		}
	else
		mkdir -p /usr/local/sbin
		ln -s /dev/pro5-reboot "$path"
	fi
	printf '%s -> %s\n' "$path" "$(readlink "$path")"
	exit 0
fi

if [ "$ACTION" = aliases ]; then
	# Preflight every path before creating any links; never replace a file.
	for name in reboot shutdown poweroff halt; do
		path=/usr/sbin/$name
		if [ -e "$path" ] || [ -L "$path" ]; then
			[ -L "$path" ] && [ "$(readlink -f "$path")" = /usr/bin/systemctl ] || {
				echo "refusing to replace $path" >&2; exit 1;
			}
		fi
	done
	for name in reboot shutdown poweroff halt; do
		path=/usr/sbin/$name
		[ -L "$path" ] || ln -s /usr/bin/systemctl "$path"
		printf '%s -> %s\n' "$path" "$(readlink "$path")"
	done
	exit 0
fi

UNIT=/etc/systemd/system/pro5-keepalive.service
[ -f "$UNIT" ] || { echo "$UNIT missing" >&2; exit 1; }
[ "$(findmnt -no SOURCE -T /data)" = /dev/sda44 ] || {
	echo "userdata not mounted at /data" >&2; exit 1;
}
if ! grep -Fq '2>\&1' "$UNIT"; then
	systemd-analyze verify "$UNIT"
	echo "no malformed redirection present"
	exit 0
fi
mkdir -p /data/pro5/lifecycle-backups
BACKUP=$(mktemp -d /data/pro5/lifecycle-backups/keepalive.XXXXXXXX)
cp -p "$UNIT" "$BACKUP/pro5-keepalive.service"
CANDIDATE=$(mktemp /etc/systemd/system/pro5-keepalive.XXXXXX.service)
trap 'rm -f "$CANDIDATE"' EXIT HUP INT TERM
sed 's/2>\\[&]1/2>\&1/g' "$UNIT" > "$CANDIDATE"
systemd-analyze verify "$CANDIDATE"
chmod 644 "$CANDIDATE"
mv "$CANDIDATE" "$UNIT"
systemctl daemon-reload
systemctl restart pro5-keepalive.service
systemctl is-active pro5-keepalive.service
# The malformed shell redirection created an empty file; preserve it.
if [ -f '/&1' ] && [ ! -s '/&1' ]; then
	mv '/&1' "$BACKUP/stray-ampersand-1"
fi
echo "backup: $BACKUP"
sha256sum "$UNIT"
