"""Diagnostic : liste les trains La Verpillière -> Part-Dieu entre 6h30 et 9h30 sur 10 jours."""
import importlib.util, os, csv, io, zipfile
from datetime import date, timedelta, datetime
spec = importlib.util.spec_from_file_location("d", os.path.join(os.path.dirname(__file__), "dashboard.py"))
d = importlib.util.module_from_spec(spec); spec.loader.exec_module(d)
if not os.path.exists(d.GTFS_CACHE):
    os.makedirs(os.path.dirname(d.GTFS_CACHE), exist_ok=True)
    open(d.GTFS_CACHE, "wb").write(d.http_get(d.GTFS_URL, binary=True, timeout=120))
z = zipfile.ZipFile(d.GTFS_CACHE)
print("Fichiers :", z.namelist())
def rows(n):
    with z.open(n) as fh:
        yield from csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig"))
stops = [r for r in rows("stops.txt") if "87723395" in r["stop_id"] or "87723197" in r["stop_id"]]
for s in stops: print("STOP", s["stop_id"], s.get("stop_name"))
dep, arr = {}, {}
for r in rows("stop_times.txt"):
    if "87723395" in r["stop_id"] and "06:30:00" <= r["departure_time"] <= "09:30:00":
        dep[r["trip_id"]] = (int(r["stop_sequence"]), r["departure_time"])
    elif "87723197" in r["stop_id"]:
        arr[r["trip_id"]] = (int(r["stop_sequence"]), r["arrival_time"])
trips = {t: (v[1], arr[t][1]) for t, v in dep.items() if t in arr and arr[t][0] > v[0]}
svc = {}
for r in rows("trips.txt"):
    if r["trip_id"] in trips: svc[r["trip_id"]] = (r["service_id"], r.get("trip_short_name"), r.get("trip_headsign"))
need = {v[0] for v in svc.values()}
days = {s: set() for s in need}
names = z.namelist()
if "calendar.txt" in names:
    for r in rows("calendar.txt"):
        if r["service_id"] in need: print("CAL", r)
for r in rows("calendar_dates.txt"):
    if r["service_id"] in need and r["exception_type"] == "1": days[r["service_id"]].add(r["date"])
today = date.today()
for t, (h1, h2) in sorted(trips.items(), key=lambda x: x[1]):
    sid, num, head = svc.get(t, ("?", "", ""))
    nxt = sorted(x for x in days.get(sid, ()) if x >= today.strftime("%Y%m%d"))[:8]
    print(f"{h1} -> {h2}  n°{num or head}  trip={t}  jours={nxt}")
