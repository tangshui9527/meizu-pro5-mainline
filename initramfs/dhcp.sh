#!/bin/sh
case "$1" in
bound|renew)
ifconfig wlan0 $ip netmask ${subnet:-255.255.255.0}
[ -n "$router" ] && route add default gw $router dev wlan0 2>/dev/null
: > /etc/resolv.conf
for d in ${dns:-192.168.31.1}; do
	echo "nameserver $d" >> /etc/resolv.conf
done
[ -n "$domain" ] && echo "search $domain" >> /etc/resolv.conf
;;
deconfig)
ifconfig wlan0 0.0.0.0
rm -f /etc/resolv.conf
;;
esac
