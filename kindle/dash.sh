#!/bin/sh
# Boucle du dashboard Kindle : télécharge l'image, l'affiche, met la Kindle en veille
# profonde jusqu'à la prochaine mise à jour. Appui sur le bouton marche/arrêt pendant
# la veille = sortie du dashboard et retour à la Kindle normale.

DIR=/mnt/us/dashboard
URL="https://raw.githubusercontent.com/grevert69/kindle-dashboard/image/dash.png"
IMG="$DIR/dash.png"
TMP="$DIR/dash.tmp.png"
LOG="$DIR/logs/dash.log"
PIDF="$DIR/dash.pid"
export TZ='CET-1CEST,M3.5.0,M10.5.0/3'
RTC=/sys/class/rtc/rtc0/wakealarm
DECALAGE=90          # on se réveille 90 s après l'heure de génération sur GitHub
MAX_SLEEP=3600

mkdir -p "$DIR/logs"
echo $$ > "$PIDF"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }

rotate_log() {
  if [ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 200000 ]; then mv "$LOG" "$LOG.1"; fi
}

# secondes jusqu'au prochain créneau (heure locale)
next_wakeup() {
  set -- $(date '+%H %M %S %u')
  h=${1#0}; m=${2#0}; s=${3#0}; dow=$4
  [ -z "$h" ] && h=0; [ -z "$m" ] && m=0; [ -z "$s" ] && s=0
  now=$((h * 3600 + m * 60 + s))
  if [ "$dow" -le 5 ] && [ $now -ge $((6 * 3600 + 40 * 60)) ] && [ $now -lt $((8 * 3600 + 30 * 60)) ]; then
    step=300                                  # semaine 6h40-8h30 : toutes les 5 min
  elif [ $now -ge $((23 * 3600)) ] || [ $now -lt $((6 * 3600)) ]; then
    # nuit : prochain réveil à 6h00
    if [ $now -ge $((23 * 3600)) ]; then echo $((86400 - now + 6 * 3600 + DECALAGE)); else echo $((6 * 3600 - now + DECALAGE)); fi
    return
  else
    step=900                                  # journée : toutes les 15 min
  fi
  slot=$(( (now / step + 1) * step ))
  wait=$((slot - now + DECALAGE))
  # en semaine, ne pas rater le début de la fenêtre de 6h40
  w=$((6 * 3600 + 40 * 60 + DECALAGE - now))
  [ "$dow" -le 5 ] && [ $w -gt 60 ] && [ $w -lt $wait ] && wait=$w
  [ $wait -gt $MAX_SLEEP ] && wait=$MAX_SLEEP
  echo $wait
}

wait_wifi() {
  i=0
  while [ $i -lt 40 ]; do
    [ "$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)" = "CONNECTED" ] && return 0
    [ $i -eq 5 ] && lipc-set-prop com.lab126.wifid enable 1 2>/dev/null
    sleep 1; i=$((i + 1))
  done
  return 1
}

refresh() {
  if ! wait_wifi; then log "Wi-Fi non connecté"; return 1; fi
  rm -f "$TMP"
  code=$(curl -sS -L --max-time 40 -o "$TMP" -w "%{http_code}" "$URL?t=$(date +%s)" 2>>"$LOG")
  if [ "$code" = "200" ] && [ -s "$TMP" ]; then
    mv "$TMP" "$IMG"
    eips -f -g "$IMG" >/dev/null 2>&1
    log "Image affichée (batterie $(gasgauge-info -c 2>/dev/null))"
    return 0
  fi
  log "Téléchargement échoué (http=$code)"
  return 1
}

quit() {
  log "Arrêt du dashboard, retour à la Kindle normale"
  lipc-set-prop com.lab126.powerd preventScreenSaver 0 2>/dev/null
  rm -f "$PIDF"
  start lab126_gui >/dev/null 2>&1 || start framework >/dev/null 2>&1
  exit 0
}
trap quit TERM INT

# ---- démarrage ----
rotate_log
log "Démarrage du dashboard"
lipc-set-prop com.lab126.powerd preventScreenSaver 1 2>/dev/null
sleep 3
stop lab126_gui >/dev/null 2>&1
stop webreader >/dev/null 2>&1
sleep 2
[ -f "$IMG" ] && eips -f -g "$IMG" >/dev/null 2>&1
eips 2 1 "Dashboard : connexion..." >/dev/null 2>&1

while :; do
  rotate_log
  refresh
  n=$(next_wakeup)
  log "Prochaine mise à jour dans ${n}s"
  sleep 5
  t0=$(date +%s)
  echo 0 > "$RTC" 2>/dev/null
  if echo "+$n" > "$RTC" 2>/dev/null && echo mem > /sys/power/state 2>/dev/null; then :; fi
  t1=$(date +%s); el=$((t1 - t0))
  if [ $el -lt 3 ]; then
    # la veille profonde n'a pas fonctionné : attente simple
    log "Veille profonde indisponible, attente simple"
    sleep "$n"
  elif [ $el -lt $((n - 30)) ]; then
    # réveil avant l'heure : appui sur le bouton marche/arrêt
    quit
  fi
done
