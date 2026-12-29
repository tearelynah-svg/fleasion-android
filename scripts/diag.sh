#!/data/data/com.termux/files/usr/bin/bash
# Print Roblox package/data/cache locations. Keep Roblox running while this runs.
set -u

echo "=== package ==="
pm path com.roblox.client 2>/dev/null
su -c 'pm list packages -U | grep -i roblox'

echo "=== data dir ==="
su -c 'ls -la /data/data/com.roblox.client 2>&1 | head -40'

echo "=== sizes ==="
su -c 'du -sh /data/data/com.roblox.client/* 2>/dev/null | sort -h | tail -15'

echo "=== cache/db candidates ==="
su -c 'find /data/data/com.roblox.client /data/user/0/com.roblox.client /data/user_de/0/com.roblox.client -type f 2>/dev/null | grep -Ei "rbx|storage|\\.db|cache|asset" | head -60'
