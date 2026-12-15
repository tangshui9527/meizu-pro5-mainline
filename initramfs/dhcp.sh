#!/bin/sh
IP=/usr/sbin/ip
interface=${interface:-wlan0}
case "$1" in
bound|renew)
mask=${subnet:-255.255.255.0}
oldifs=$IFS
IFS=.
set -- $mask
IFS=$oldifs
prefix=0
for octet do
	case $octet in
	255) prefix=$((prefix + 8)) ;;
	254) prefix=$((prefix + 7)) ;;
	252) prefix=$((prefix + 6)) ;;
	248) prefix=$((prefix + 5)) ;;
	240) prefix=$((prefix + 4)) ;;
	224) prefix=$((prefix + 3)) ;;
	192) prefix=$((prefix + 2)) ;;
	128) prefix=$((prefix + 1)) ;;
	0) ;;
	*) exit 1 ;;
	esac
done
"$IP" -4 addr replace "$ip/$prefix" dev "$interface" || exit 1
for gateway in $router; do
	"$IP" -4 route replace default via "$gateway" dev "$interface" && break
done
: > /etc/resolv.conf
for d in $dns; do
	echo "nameserver $d" >> /etc/resolv.conf
done
[ -n "$domain" ] && echo "search $domain" >> /etc/resolv.conf
;;
deconfig)
"$IP" -4 addr flush dev "$interface" scope global
"$IP" -4 route del default dev "$interface" 2>/dev/null
rm -f /etc/resolv.conf
;;
esac
exit 0
