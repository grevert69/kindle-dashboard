#!/usr/bin/env python3
"""Génère l'image du dashboard Kindle (600x800, niveaux de gris).

Sources :
  - Météo : Open-Meteo (gratuit, sans clé) pour Vénérieu (38460)
  - Trains : données ouvertes SNCF (GTFS TER + temps réel GTFS-RT), sans clé
  - Repas & courses : Google Doc relais alimenté par le Planificateur de recettes

Chaque bloc est indépendant : si une source tombe, le bloc affiche
« indisponible » et le reste du dashboard est quand même généré.

Mode test : DASH_SAMPLE=1 utilise sample/ au lieu d'Internet,
DASH_NOW="2026-12-21 07:30" force l'heure.
"""
import csv
import io
import json
import os
import sys
import zipfile
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

TZ = ZoneInfo("Europe/Paris")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")
SAMPLE = os.environ.get("DASH_SAMPLE") == "1"

# ---------- Réglages ----------
LIEU = "Vénérieu"
LAT, LON = 45.6597, 5.2836
GARE_DEP = ("87723395", "La Verpillière")
GARE_ARR = ("87723197", "Lyon Part-Dieu")
TRAINS = ["07:56", "08:26"]
DOC_ID = os.environ.get("REPAS_DOC_ID") or "1SmbcNYi2JjnNFWjHQPmt2qwW_mb0F2LO_ap73-r7uUM"
GTFS_URL = "https://eu.ftp.opendatasoft.com/sncf/plandata/Export_OpenData_SNCF_GTFS_NewTripId.zip"
GTFS_RT_URL = "https://proxy.transport.data.gouv.fr/resource/sncf-gtfs-rt-trip-updates"
GTFS_CACHE = os.environ.get("GTFS_CACHE", os.path.join(ROOT, "cache", "sncf-gtfs.zip"))
W, H = 600, 800

JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
JOURS3 = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def now():
    forced = os.environ.get("DASH_NOW")
    if forced:
        return datetime.strptime(forced, "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    return datetime.now(TZ)


def http_get(url, binary=False, timeout=30):
    import requests
    r = requests.get(url, timeout=timeout, headers={"User-Agent": "kindle-dashboard/1.0"})
    r.raise_for_status()
    return r.content if binary else r.text


# ---------- Météo ----------
WMO = {
    0: ("☀", "Soleil"), 1: ("☀", "Plutôt beau"), 2: ("☀☁", "Éclaircies"), 3: ("☁", "Couvert"),
    45: ("≡", "Brouillard"), 48: ("≡", "Brouillard givrant"),
    51: ("☂", "Bruine"), 53: ("☂", "Bruine"), 55: ("☂", "Bruine forte"),
    56: ("☂", "Bruine verglaçante"), 57: ("☂", "Bruine verglaçante"),
    61: ("☂", "Pluie faible"), 63: ("☂", "Pluie"), 65: ("☂", "Forte pluie"),
    66: ("☂", "Pluie verglaçante"), 67: ("☂", "Pluie verglaçante"),
    71: ("❄", "Neige faible"), 73: ("❄", "Neige"), 75: ("❄", "Forte neige"), 77: ("❄", "Grésil"),
    80: ("☂", "Averses"), 81: ("☂", "Averses"), 82: ("☂", "Fortes averses"),
    85: ("❄", "Averses de neige"), 86: ("❄", "Averses de neige"),
    95: ("⚡", "Orages"), 96: ("⚡", "Orages, grêle"), 99: ("⚡", "Orages, grêle"),
}


def get_meteo():
    if SAMPLE:
        today = now().date()
        return {
            "now": {"t": 3.4, "code": 3},
            "days": [
                {"date": today + timedelta(days=i), "code": c, "tmin": a, "tmax": b, "pluie": p}
                for i, (c, a, b, p) in enumerate([(3, -1, 6, 20), (61, 2, 8, 80), (2, 0, 7, 10), (71, -3, 2, 60)])
            ],
        }
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={LAT}&longitude={LON}"
        "&current=temperature_2m,weather_code"
        "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
        "&timezone=Europe%2FParis&forecast_days=4"
    )
    d = json.loads(http_get(url))
    dl = d["daily"]
    days = []
    for i, ds in enumerate(dl["time"]):
        days.append({
            "date": date.fromisoformat(ds),
            "code": dl["weather_code"][i],
            "tmin": dl["temperature_2m_min"][i],
            "tmax": dl["temperature_2m_max"][i],
            "pluie": dl["precipitation_probability_max"][i],
        })
    return {"now": {"t": d["current"]["temperature_2m"], "code": d["current"]["weather_code"]}, "days": days}


# ---------- Trains ----------
def load_gtfs():
    """Retourne les trains directs La Verpillière -> Part-Dieu aux horaires voulus,
    avec les jours où ils circulent."""
    if not os.path.exists(GTFS_CACHE):
        os.makedirs(os.path.dirname(GTFS_CACHE), exist_ok=True)
        with open(GTFS_CACHE, "wb") as f:
            f.write(http_get(GTFS_URL, binary=True, timeout=120))
    z = zipfile.ZipFile(GTFS_CACHE)

    def rows(name):
        with z.open(name) as fh:
            yield from csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig"))

    wanted = {t + ":00" for t in TRAINS}
    dep, arr = {}, {}
    for r in rows("stop_times.txt"):
        sid = r["stop_id"]
        if GARE_DEP[0] in sid and r["departure_time"] in wanted:
            dep[r["trip_id"]] = (int(r["stop_sequence"]), r["departure_time"][:5])
        elif GARE_ARR[0] in sid:
            arr[r["trip_id"]] = (int(r["stop_sequence"]), r["arrival_time"][:5])
    trips = {tid: {"dep": d[1], "arr": arr[tid][1]} for tid, d in dep.items() if tid in arr and arr[tid][0] > d[0]}
    if not trips:
        return {}
    services = {}
    for r in rows("trips.txt"):
        if r["trip_id"] in trips:
            t = trips[r["trip_id"]]
            t["service"] = r["service_id"]
            t["num"] = r.get("trip_short_name") or r.get("trip_headsign") or ""
            services.setdefault(r["service_id"], set())
    names = set(z.namelist())
    if "calendar.txt" in names:
        for r in rows("calendar.txt"):
            sid = r["service_id"]
            if sid not in services:
                continue
            d0 = datetime.strptime(r["start_date"], "%Y%m%d").date()
            d1 = datetime.strptime(r["end_date"], "%Y%m%d").date()
            wd = [r[k] == "1" for k in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")]
            d = d0
            while d <= d1:
                if wd[d.weekday()]:
                    services[sid].add(d)
                d += timedelta(days=1)
    if "calendar_dates.txt" in names:
        for r in rows("calendar_dates.txt"):
            sid = r["service_id"]
            if sid not in services:
                continue
            d = datetime.strptime(r["date"], "%Y%m%d").date()
            if r["exception_type"] == "1":
                services[sid].add(d)
            else:
                services[sid].discard(d)
    for t in trips.values():
        t["days"] = services.get(t.get("service"), set())
        if not t["num"]:
            t["num"] = ""
    return trips


def get_rt():
    from google.transit import gtfs_realtime_pb2
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(http_get(GTFS_RT_URL, binary=True))
    return feed


def train_status(feed, trip_id, num, day, sched_hhmm):
    """Retourne (retard_min, supprimé) ou None si pas d'info temps réel."""
    from google.transit import gtfs_realtime_pb2
    TU = gtfs_realtime_pb2.TripDescriptor
    SK = gtfs_realtime_pb2.TripUpdate.StopTimeUpdate
    sched = datetime.combine(day, datetime.strptime(sched_hhmm, "%H:%M").time()).replace(tzinfo=TZ)
    for ent in feed.entity:
        if not ent.HasField("trip_update"):
            continue
        tu = ent.trip_update
        rt_id = tu.trip.trip_id
        same = rt_id == trip_id or (num and num in rt_id and day.strftime("%Y%m%d") in rt_id.replace("-", ""))
        stop = None
        for st in tu.stop_time_update:
            if GARE_DEP[0] in st.stop_id:
                stop = st
                break
        if not same and stop is not None and stop.HasField("departure") and stop.departure.time:
            real = datetime.fromtimestamp(stop.departure.time, TZ)
            planned = real - timedelta(seconds=stop.departure.delay)
            same = abs((planned - sched).total_seconds()) < 60
        if not same:
            continue
        if tu.trip.schedule_relationship == TU.CANCELED:
            return (0, True)
        if stop is None:
            return (0, False)
        if stop.schedule_relationship == SK.SKIPPED:
            return (0, True)
        ev = stop.departure if stop.HasField("departure") else stop.arrival
        delay = ev.delay
        if not delay and ev.time:
            delay = int((datetime.fromtimestamp(ev.time, TZ) - sched).total_seconds())
        return (max(0, round(delay / 60)), False)
    return None


GTFS_SA_URL = "https://proxy.transport.data.gouv.fr/resource/sncf-gtfs-rt-service-alerts"


def get_alerts():
    from google.transit import gtfs_realtime_pb2
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(http_get(GTFS_SA_URL, binary=True))
    return feed


def _txt(ts):
    for tr in ts.translation:
        if tr.language in ("fr", "", "FR"):
            return tr.text
    return ts.translation[0].text if ts.translation else ""


def train_alert(feed, trip_id, num, day, dep_hhmm):
    """Cherche une alerte SNCF (grève, travaux, suppression annoncée…) visant ce train ce jour-là.
    Retourne ("supprime"|"perturbe", texte) ou None."""
    if feed is None:
        return None
    from google.transit import gtfs_realtime_pb2
    A = gtfs_realtime_pb2.Alert
    t = int(datetime.combine(day, datetime.strptime(dep_hhmm, "%H:%M").time()).replace(tzinfo=TZ).timestamp())
    ds = day.strftime("%Y%m%d")
    for ent in feed.entity:
        if not ent.HasField("alert"):
            continue
        al = ent.alert
        hit = False
        for ie in al.informed_entity:
            tid = ie.trip.trip_id if ie.HasField("trip") else ""
            if tid and (tid == trip_id or (num and num in tid and (ds in tid.replace("-", "") or not any(ch.isdigit() for ch in tid.split(num)[-1])))):
                hit = True
                break
        if not hit:
            continue
        if al.active_period and not any((p.start or 0) <= t <= (p.end or 2**62) for p in al.active_period):
            continue
        effect = "supprime" if al.effect == A.NO_SERVICE else "perturbe"
        return (effect, _txt(al.header_text) or _txt(al.description_text))
    return None


def get_trains(t_now):
    if SAMPLE:
        d = t_now.date() if t_now.weekday() < 5 and t_now.strftime("%H:%M") < "08:30" else next_weekday(t_now.date())
        tomorrow = d != t_now.date()
        return {"date": d, "items": [
            {"dep": "07:56", "arr": "08:24", "num": "886715", "rt": None if tomorrow else (0, False), "alert": None, "prevu": True},
            {"dep": "08:26", "arr": "08:54", "num": "886719", "rt": None if tomorrow else (7, False),
             "alert": ("supprime", "Mouvement social : train supprimé") if tomorrow else None, "prevu": True},
        ]}
    trips = load_gtfs()
    if not trips:
        return {"date": None, "items": []}
    # Prochain jour de semaine où l'un des trains n'est pas encore parti
    # (aujourd'hui jusqu'à 5 min après le dernier départ, sinon le jour ouvré suivant).
    lim = (t_now - timedelta(minutes=5)).strftime("%H:%M")
    d = t_now.date()
    if d.weekday() >= 5 or max(TRAINS) <= lim:
        d = next_weekday(d)
    wanted = [h for h in TRAINS if d != t_now.date() or h > lim]
    feed = alerts = None
    try:
        feed = get_rt()
    except Exception as e:  # noqa: BLE001
        print("GTFS-RT horaires indisponible :", e, file=sys.stderr)
    try:
        alerts = get_alerts()
    except Exception as e:  # noqa: BLE001
        print("GTFS-RT alertes indisponible :", e, file=sys.stderr)
    items = []
    for h in wanted:
        cands = [(k, v) for k, v in trips.items() if v["dep"] == h]
        run = [(k, v) for k, v in cands if d in v["days"]]
        ref = run[0] if run else (cands[0] if cands else None)
        if ref is None:
            items.append({"dep": h, "arr": "", "num": "", "rt": None, "alert": None, "prevu": False})
            continue
        tid, t = ref
        rt = train_status(feed, tid, t["num"], d, h) if feed is not None else None
        al = train_alert(alerts, tid, t["num"], d, h)
        items.append({"dep": h, "arr": t["arr"], "num": t["num"], "rt": rt, "alert": al, "prevu": bool(run)})
    return {"date": d, "items": items}


def train_label(it, is_today):
    """Texte d'état et s'il faut l'afficher en inversé (alerte)."""
    rt, al = it.get("rt"), it.get("alert")
    if not it.get("prevu", True):
        return "pas prévu ce jour", True
    if (rt and rt[1]) or (al and al[0] == "supprime"):
        return "SUPPRIMÉ", True
    if rt and rt[0] > 0:
        return f"+{rt[0]} min", True
    if al:
        return "perturbé", True
    if rt is not None:
        return "à l'heure", False
    return ("pas encore d'info" if is_today else "prévu"), False


def next_weekday(d):
    d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


# ---------- Repas & courses ----------
def get_repas():
    if SAMPLE:
        txt = open(os.path.join(ROOT, "sample", "repas.txt"), encoding="utf-8").read()
    else:
        txt = http_get(f"https://docs.google.com/document/d/{DOC_ID}/export?format=txt")
    txt = txt.lstrip("\ufeff").strip()
    return json.loads(txt)


# ---------- Dessin ----------
FONT_DIRS = ["/usr/share/fonts/truetype/dejavu", os.path.join(ROOT, "fonts")]


def font(size, bold=False, cond=False):
    name = "DejaVuSans" + ("Condensed" if cond else "") + ("-Bold" if bold else "") + ".ttf"
    for d in FONT_DIRS:
        p = os.path.join(d, name)
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def fmt_date(d, long=True):
    return f"{(JOURS if long else JOURS3)[d.weekday()]} {d.day} {MOIS[d.month - 1]}"


class Canvas:
    def __init__(self):
        self.img = Image.new("L", (W, H), 255)
        self.d = ImageDraw.Draw(self.img)
        self.y = 0
        self.m = 24

    def text(self, xy, s, f, fill=0, anchor="la"):
        self.d.text(xy, s, font=f, fill=fill, anchor=anchor)

    def fit(self, s, f, maxw):
        if self.d.textlength(s, font=f) <= maxw:
            return s
        while s and self.d.textlength(s + "…", font=f) > maxw:
            s = s[:-1]
        return s.rstrip() + "…"

    def title(self, s):
        f = font(17, bold=True)
        self.text((self.m, self.y), s.upper(), f)
        tw = self.d.textlength(s.upper(), font=f)
        self.d.line((self.m + tw + 10, self.y + 10, W - self.m, self.y + 10), fill=0, width=2)
        self.y += 30

    def gap(self, h=14):
        self.y += h


def draw_header(c, t_now):
    c.y = 18
    c.text((c.m, c.y), fmt_date(t_now.date()), font(30, bold=True))
    c.text((W - c.m, c.y + 4), t_now.strftime("%H:%M"), font(26), anchor="ra")
    c.y += 44
    c.d.line((c.m, c.y, W - c.m, c.y), fill=0, width=3)
    c.gap(14)


def draw_meteo(c, meteo, big=False):
    c.title(f"Météo · {LIEU}")
    if meteo is None:
        c.text((c.m, c.y), "Météo indisponible", font(20))
        c.gap(34)
        return
    days = meteo["days"][:4]
    colw = (W - 2 * c.m) / len(days)
    top = c.y
    for i, dd in enumerate(days):
        x = c.m + colw * i + colw / 2
        ico, lab = WMO.get(dd["code"], ("?", ""))
        name = "Auj." if i == 0 else JOURS3[dd["date"].weekday()] + " " + str(dd["date"].day)
        c.text((x, top), name, font(18, bold=True), anchor="ma")
        fi = font(46 if big else 40)
        if ico == "☀☁":
            c.text((x - 10, top + 20), "☀", font(30 if big else 26), anchor="ma")
            c.text((x + 6, top + 30), "☁", fi, anchor="ma")
        else:
            c.text((x, top + 24), ico, fi, anchor="ma")
        c.text((x, top + (80 if big else 72)), f"{round(dd['tmin'])}° / {round(dd['tmax'])}°", font(20, bold=True), anchor="ma")
        c.text((x, top + (104 if big else 96)), c.fit(lab, font(15, cond=True), colw - 6), font(15, cond=True), anchor="ma")
        if dd.get("pluie") is not None:
            c.text((x, top + (122 if big else 114)), f"pluie {dd['pluie']} %", font(14, cond=True), fill=60, anchor="ma")
        if i:
            c.d.line((c.m + colw * i, top + 4, c.m + colw * i, top + 130), fill=170, width=1)
    c.y = top + 142


def draw_trains(c, trains, t_now, big=False, compact=False):
    c.title(f"Trains · {GARE_DEP[1]} → Part-Dieu")
    if trains is None:
        c.text((c.m, c.y), "Horaires SNCF indisponibles", font(20))
        c.gap(34)
        return
    if not trains["items"]:
        c.text((c.m, c.y), "Aucun train trouvé cette semaine", font(20))
        c.gap(34)
        return
    d = trains["date"]
    if compact:
        parts = []
        when = ("Auj. " if d == t_now.date() else fmt_date(d, long=False) + " ")
        f, fb = font(20), font(20, bold=True)
        x = c.m
        c.text((x, c.y), when, f)
        x0 = x = x + c.d.textlength(when, font=f) + 6
        for it in trains["items"]:
            lab, inv = train_label(it, d == t_now.date())
            fl = font(17, bold=inv)
            tw = c.d.textlength(lab, font=fl)
            need = c.d.textlength(it["dep"], font=fb) + 8 + tw + 10
            if x > x0 and x + need > W - c.m:
                c.gap(30)
                x = x0
            c.text((x, c.y), it["dep"], fb)
            x += c.d.textlength(it["dep"], font=fb) + 8
            if inv:
                c.d.rounded_rectangle((x - 3, c.y, x + tw + 5, c.y + 24), radius=4, fill=0)
                c.text((x + 1, c.y + 2), lab, fl, fill=255)
            else:
                c.text((x, c.y + 2), lab, fl, fill=70)
            x += tw + 24
        c.gap(30)
        for it in trains["items"]:
            if it.get("alert") and it["alert"][1]:
                c.text((c.m, c.y), c.fit("⚠ " + it["dep"] + " : " + it["alert"][1], font(15), W - 2 * c.m), font(15))
                c.gap(22)
        c.gap(4)
        return
    if d != t_now.date():
        c.text((c.m, c.y), "Prochains départs : " + fmt_date(d), font(17), fill=60)
        c.gap(26)
    fh = font(40 if big else 32, bold=True)
    rowh = 64 if big else 52
    for it in trains["items"]:
        y = c.y
        c.text((c.m, y), it["dep"], fh)
        c.text((c.m + (130 if big else 106), y + (6 if big else 4)), f"→ {it['arr']}", font(22 if big else 20))
        if it["num"]:
            c.text((c.m + (130 if big else 106), y + (34 if big else 28)), f"TER {it['num']}", font(14), fill=80)
        x = W - c.m
        status, inv = train_label(it, d == t_now.date())
        fs = font(26 if big else 22, bold=True)
        tw = c.d.textlength(status, font=fs)
        if inv:
            c.d.rounded_rectangle((x - tw - 20, y + 2, x, y + (44 if big else 36)), radius=6, fill=0)
            c.text((x - 10, y + (8 if big else 6)), status, fs, fill=255, anchor="ra")
        else:
            c.text((x, y + (8 if big else 6)), status, fs if status != "pas encore d'info" and status != "prévu" else font(18), anchor="ra")
        c.y += rowh
        if it.get("alert") and it["alert"][1]:
            c.y -= 6
            c.text((c.m, c.y), c.fit("⚠ " + it["alert"][1], font(15), W - 2 * c.m), font(15))
            c.y += 24
    c.gap(4)


def _day(repas, d):
    for x in repas.get("days", []):
        if x.get("date") == d.isoformat():
            return x
    return None


def draw_repas(c, repas, t_now, rows=3):
    c.title("Repas")
    if repas is None:
        c.text((c.m, c.y), "Menus indisponibles", font(20))
        c.gap(34)
        return
    today = t_now.date()
    slots = []
    for k in range(0, 4):
        d = today + timedelta(days=k)
        x = _day(repas, d) or {}
        for m, lab in (("midi", "Midi"), ("soir", "Soir")):
            if k == 0 and m == "midi" and t_now.hour >= 14:
                continue
            v = x.get(m)
            if v:
                slots.append((d, lab, v))
    slots = slots[:rows]
    if not slots:
        c.text((c.m, c.y), "Rien de prévu dans le planificateur", font(20))
        c.gap(34)
        return
    fday, fname = font(16, bold=True), font(21)
    for d, lab, v in slots:
        when = ("Aujourd'hui" if d == today else "Demain" if d == today + timedelta(days=1) else JOURS[d.weekday()]) + " " + lab.lower()
        c.text((c.m, c.y + 4), when, fday, fill=60)
        name = ("♻ " if v.get("reste") else "") + v.get("nom", "")
        c.text((c.m + 190, c.y), c.fit(name, fname, W - 2 * c.m - 190), fname)
        c.y += 34
    c.gap(6)


def draw_semaine(c, repas, t_now, rowh=34):
    """Tableau des repas de la semaine : une ligne par jour, colonnes midi / soir."""
    today = t_now.date()
    lundi = today - timedelta(days=today.weekday())
    if today.weekday() == 6 and t_now.hour >= 14:
        lundi += timedelta(days=7)  # dimanche après-midi : on montre la semaine qui arrive
    c.title(f"Repas · semaine du {lundi.day} {MOIS[lundi.month - 1]}")
    if repas is None:
        c.text((c.m, c.y), "Menus indisponibles", font(20))
        c.gap(34)
        return
    x0, x1, x2, x3 = c.m, c.m + 80, c.m + 80 + (W - 2 * c.m - 80) / 2, W - c.m
    fh, fd, fn = font(14, bold=True), font(16, bold=True), font(15, cond=True)
    c.text(((x1 + x2) / 2, c.y), "MIDI", fh, fill=80, anchor="ma")
    c.text(((x2 + x3) / 2, c.y), "SOIR", fh, fill=80, anchor="ma")
    c.y += 20
    for k in range(7):
        d = lundi + timedelta(days=k)
        y = c.y
        x = _day(repas, d) or {}
        if d == today:
            c.d.rectangle((x0, y, x3, y + rowh - 2), fill=225)
            c.d.rectangle((x0, y, x1 - 6, y + rowh - 2), fill=0)
            c.text((x0 + 6, y + rowh / 2 - 1), JOURS3[d.weekday()] + " " + str(d.day), fd, fill=255, anchor="lm")
        else:
            c.text((x0 + 6, y + rowh / 2 - 1), JOURS3[d.weekday()] + " " + str(d.day), fd, anchor="lm")
        for m, xa, xb in (("midi", x1, x2), ("soir", x2, x3)):
            v = x.get(m)
            if v:
                name = ("♻ " if v.get("reste") else "") + v.get("nom", "")
                past = d < today or (d == today and m == "midi" and t_now.hour >= 14)
                c.text((xa + 4, y + rowh / 2 - 1), c.fit(name, fn, xb - xa - 10), fn, fill=120 if past else 0, anchor="lm")
            else:
                c.text((xa + 4, y + rowh / 2 - 1), "—", fn, fill=170, anchor="lm")
        c.d.line((x0, y + rowh - 1, x3, y + rowh - 1), fill=200, width=1)
        c.y += rowh
    c.d.line((x2 - 3, c.y - rowh * 7, x2 - 3, c.y - 1), fill=200, width=1)
    c.gap(10)


def draw_courses(c, repas, t_now, max_lines):
    c.title("Courses de la semaine")
    if repas is None:
        c.text((c.m, c.y), "Liste indisponible", font(20))
        c.gap(34)
        return
    today = t_now.date().isoformat()
    week = None
    for w in repas.get("courses", []):
        if w.get("du", "") <= today <= w.get("au", ""):
            week = w
            break
    if week is None and repas.get("courses"):
        week = repas["courses"][0]
    arts = (week or {}).get("articles", [])
    if not arts:
        c.text((c.m, c.y), "✓ Tout est acheté", font(22, bold=True))
        c.gap(34)
        return
    cols = 2
    colw = (W - 2 * c.m) / cols
    per_col = max(1, max_lines)
    shown = arts[: per_col * cols]
    f, fq = font(18), font(15, cond=True)
    top = c.y
    for i, a in enumerate(shown):
        col, row = divmod(i, per_col)
        x = c.m + col * colw
        y = top + row * 27
        c.d.rectangle((x, y + 4, x + 13, y + 17), outline=0, width=2)
        label = c.fit(a.get("n", ""), f, colw - 30)
        c.text((x + 22, y), label, f)
        q = a.get("q")
        if q:
            lw = c.d.textlength(label, font=f)
            if lw + c.d.textlength(q, font=fq) + 40 < colw:
                c.text((x + 30 + lw, y + 3), q, fq, fill=90)
    nrows = min(per_col, len(shown))
    c.y = top + nrows * 27
    if len(arts) > len(shown):
        c.text((c.m, c.y + 2), f"+ {len(arts) - len(shown)} autre(s) article(s) dans le planificateur", font(15), fill=80)
        c.y += 24


def draw_footer(c, t_now, errors):
    y = H - 26
    c.d.line((c.m, y - 6, W - c.m, y - 6), fill=150, width=1)
    s = f"Mis à jour {t_now.strftime('%H:%M')}"
    if errors:
        s += " · indisponible : " + ", ".join(errors)
    c.text((c.m, y), s, font(13), fill=90)


def build():
    t_now = now()
    errors = []

    def safe(name, fn):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            print(f"[{name}] {e}", file=sys.stderr)
            errors.append(name)
            return None

    meteo = safe("météo", get_meteo)
    trains = safe("trains", lambda: get_trains(t_now))
    repas = safe("repas", get_repas)

    c = Canvas()
    draw_header(c, t_now)
    matin = t_now.weekday() < 5 and 5 <= t_now.hour < 9
    if matin:
        # Page du matin : les trains d'abord, en grand
        draw_trains(c, trains, t_now, big=True)
        c.gap(6)
        draw_meteo(c, meteo)
        c.gap(2)
        draw_semaine(c, repas, t_now, rowh=38)
    else:
        draw_meteo(c, meteo)
        c.gap(2)
        draw_semaine(c, repas, t_now, rowh=33)
        draw_trains(c, trains, t_now, compact=True)
        rest = (H - 40) - c.y - 30
        if rest >= 27:
            draw_courses(c, repas, t_now, max_lines=max(1, rest // 27))
    draw_footer(c, t_now, errors)

    os.makedirs(OUT, exist_ok=True)
    c.img.save(os.path.join(OUT, "dash.png"))
    with open(os.path.join(OUT, "status.json"), "w", encoding="utf-8") as f:
        json.dump({"updated": t_now.isoformat(), "errors": errors, "matin": matin}, f, ensure_ascii=False)
    print("OK", t_now.isoformat(), "erreurs:", errors or "aucune")


if __name__ == "__main__":
    build()
