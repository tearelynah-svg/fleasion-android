#!/data/data/com.termux/files/usr/bin/bash
# Start the Fleasion Android transparent TLS splice proxy.
# Before running: VPN OFF, game accelerator ON, Roblox closed.
set -u

if ! su -c 'test -x /data/local/tmp/splice_probe'; then
  echo "missing /data/local/tmp/splice_probe; run scripts/build.sh first"
  exit 1
fi
if ! su -c 'test -f /data/local/tmp/fl_cfg.json || test -f /data/local/tmp/fl_rules.txt'; then
  echo "warning: neither /data/local/tmp/fl_cfg.json nor /data/local/tmp/fl_rules.txt found (no rules will load)"
fi

echo "1/4 clear system http proxy"
su -c 'settings put global http_proxy :0'

echo "2/4 find Roblox UID"
RUID=$(su -c 'pm list packages -U | grep -m1 "com.roblox.client"' | sed 's/.*uid://; s/[^0-9]//g')
if [ -z "$RUID" ]; then
  echo "cannot find com.roblox.client UID"
  exit 1
fi
echo "    Roblox UID = $RUID"

echo "3/4 install ip rule + iptables"
su -c "iptables -t nat -D OUTPUT -m owner --uid-owner $RUID -p tcp --dport 443 -j REDIRECT --to-ports 8899" 2>/dev/null
su -c 'ip rule del priority 10000' 2>/dev/null
TUN=$(su -c 'ip link' | grep -o 'tun[0-9][0-9]*' | head -n1)
if [ -z "$TUN" ]; then
  echo "no tun interface found: turn on the game accelerator (VPN off) first"
  exit 1
fi
echo "    tunnel interface = $TUN"
if ! su -c "ip rule add uidrange 0-0 lookup $TUN priority 10000"; then
  echo "ip rule add failed (table $TUN)"
  exit 1
fi
if ! su -c "iptables -t nat -A OUTPUT -m owner --uid-owner $RUID -p tcp --dport 443 -j REDIRECT --to-ports 8899"; then
  echo "iptables add failed"
  exit 1
fi
su -c 'ip rule | head -3'
echo "    rules installed"

echo "4/4 start proxy (Ctrl+C to stop; afterwards run scripts/stop.sh)"
su -c '/data/local/tmp/splice_probe --transparent'
