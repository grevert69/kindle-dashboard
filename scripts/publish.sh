#!/usr/bin/env bash
# Génère l'image puis la publie sur la branche "image" (un seul commit, écrasé à chaque fois).
set -euo pipefail
python src/dashboard.py
rm -rf /tmp/pub && mkdir -p /tmp/pub && cp out/dash.png out/status.json /tmp/pub/
cd /tmp/pub
git init -q
git checkout -q -b image
git add dash.png status.json
git -c user.name="dashboard-bot" -c user.email="bot@users.noreply.github.com" commit -q -m "dashboard $(TZ=Europe/Paris date '+%Y-%m-%d %H:%M')"
git push -q --force "https://x-access-token:${GITHUB_TOKEN}@github.com/${GITHUB_REPOSITORY}.git" image
echo "Publié $(TZ=Europe/Paris date '+%H:%M')"
