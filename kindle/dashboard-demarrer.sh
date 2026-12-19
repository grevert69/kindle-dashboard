#!/bin/sh
# Name: Dashboard - demarrer
# Author: Claude
# DontUseFBInk

# Pour revenir à la Kindle normale : appuyer une fois sur le bouton marche/arrêt
# pendant que le dashboard est affiché (ou maintenir le bouton 40 s pour redémarrer).
if [ -f /mnt/us/dashboard/dash.pid ] && kill -0 "$(cat /mnt/us/dashboard/dash.pid)" 2>/dev/null; then
  exit 0
fi
cd /
nohup /bin/sh /mnt/us/dashboard/dash.sh >/dev/null 2>&1 &
exit 0
