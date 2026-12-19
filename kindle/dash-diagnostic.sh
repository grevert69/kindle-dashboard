#!/bin/sh
# Name: Dashboard - diagnostic
# Author: Claude

LOG=/mnt/us/dashboard/diag.log
mkdir -p /mnt/us/dashboard
{
echo "=== Diagnostic $(date) ==="
uname -a
cat /etc/prettyversion.txt 2>/dev/null
grep -m1 -i -E "hardware|model name" /proc/cpuinfo
echo "--- outils"
for b in curl wget eips fbink rtcwake lipc-set-prop lipc-get-prop initctl start stop gasgauge-info powerd_test; do printf "%s: " "$b"; command -v $b || echo "absent"; done
curl --version 2>&1 | head -2
echo "--- rtc"
ls /sys/class/rtc/ 2>&1
ls /sys/class/rtc/rtc0/ 2>&1 | tr '\n' ' '; echo
ls -d /sys/devices/platform/*rtc* 2>&1
cat /sys/power/state 2>&1
echo "--- services"
initctl list 2>/dev/null | grep -i -E "gui|framework|lab126|webreader|powerd|blanket" | head -20
echo "--- batterie"
gasgauge-info -c 2>&1; lipc-get-prop com.lab126.powerd battLevel 2>&1
echo "--- wifi"
lipc-get-prop com.lab126.wifid cmState 2>&1
ping -c 1 -W 3 1.1.1.1 2>&1 | tail -2
echo "--- telechargement https"
URL="https://raw.githubusercontent.com/grevert69/kindle-dashboard/image/dash.png?t=$(date +%s)"
curl -sS -L -o /mnt/us/dashboard/test.png -w "curl http=%{http_code} taille=%{size_download}\n" "$URL" 2>&1
ls -l /mnt/us/dashboard/test.png 2>&1
wget -q -O /mnt/us/dashboard/test-wget.png "$URL" 2>&1; echo "wget code=$?"; ls -l /mnt/us/dashboard/test-wget.png 2>&1
echo "--- heure"
date; TZ='CET-1CEST,M3.5.0,M10.5.0/3' date
echo "=== fin ==="
} > "$LOG" 2>&1
cat "$LOG"
echo
echo "Diagnostic termine. Rebranchez la Kindle au PC."
