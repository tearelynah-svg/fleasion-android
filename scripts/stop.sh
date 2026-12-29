#!/data/data/com.termux/files/usr/bin/bash
# Remove the ip rule, iptables redirect and system proxy set by start.sh.
set -u

RUID=$(su -c 'pm list packages -U | grep -m1 "com.roblox.client"' | sed 's/.*uid://; s/[^0-9]//g')
su -c "iptables -t nat -D OUTPUT -m owner --uid-owner $RUID -p tcp --dport 443 -j REDIRECT --to-ports 8899" 2>/dev/null
su -c 'ip rule del priority 10000' 2>/dev/null
su -c 'settings put global http_proxy :0' 2>/dev/null
echo "cleaned: iptables rule, ip rule priority 10000, system http_proxy :0"
