#!/bin/sh
# Point one macOS interface at the Pro 5 ECM gadget and make sure the traffic
# takes that cable and not the utun1024 tunnel that owns the default routes.
#
# Usage (needs root): sudo sh tools/mac-ecm-up.sh [IFACE]
# IFACE defaults to the first en* whose MAC is the gadget's host address.
set -eu

WANT=02:4d:45:49:5a:56
IF=${1:-}

if [ -z "$IF" ]; then
	for i in $(ifconfig -l | tr ' ' '\n' | grep '^en'); do
		if ifconfig "$i" 2>/dev/null | grep -qi "ether $WANT"; then IF=$i; break; fi
	done
fi
[ -n "$IF" ] || { echo "no interface with MAC $WANT is present" >&2; exit 1; }

ifconfig "$IF" 172.16.44.2 netmask 255.255.255.0 up
route -n delete -net 172.16.44.0/24 >/dev/null 2>&1 || true
route -n add -net 172.16.44.0/24 -interface "$IF"

echo "interface $IF"
route get 172.16.44.1 | sed -n 's/^  interface: /  route via /p'
ping -c 2 -W 2 172.16.44.1
