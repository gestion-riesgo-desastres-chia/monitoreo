"""Lee las páginas PÚBLICAS del SAT de Chía y genera datos_sat.js para el tablero.
Se ejecuta en GitHub Actions cada 15 minutos. No usa claves ni datos protegidos."""
import json, re, datetime as dt, os, html, math, csv, io
from urllib.request import Request, urlopen
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

B = "https://gestionderiesgosrioschia.com.co/"
TZ = ZoneInfo("America/Bogota")
UA = {"User-Agent": "Mozilla/5.0 (MonitoreoMeteorologicoChia; +https://gestion-riesgo-desastres-chia.github.io/monitoreo/)"}

def get(url):
    with urlopen(Request(url, headers=UA), timeout=40) as r:
        return r.read().decode("utf-8", "replace")

def txt(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def firms(now):
    """Focos de calor NASA FIRMS (últimas 48 h, para ver el avance) a menos de 60 km de Chía."""
    lat0, lon0 = 4.8617, -74.0583
    srcs = [("VIIRS S-NPP", "https://firms.modaps.eosdis.nasa.gov/data/active_fire/suomi-npp-viirs-c2/csv/SUOMI_VIIRS_C2_South_America_48h.csv"),
            ("VIIRS NOAA-20", "https://firms.modaps.eosdis.nasa.gov/data/active_fire/noaa-20-viirs-c2/csv/J1_VIIRS_C2_South_America_48h.csv"),
            ("VIIRS NOAA-21", "https://firms.modaps.eosdis.nasa.gov/data/active_fire/noaa-21-viirs-c2/csv/J2_VIIRS_C2_South_America_48h.csv"),
            ("MODIS", "https://firms.modaps.eosdis.nasa.gov/data/active_fire/modis-c6.1/csv/MODIS_C6_1_South_America_48h.csv")]
    out, ok = [], 0
    for name, url in srcs:
        try:
            rows = csv.DictReader(io.StringIO(get(url)))
            ok += 1
            for r in rows:
                la, lo = float(r["latitude"]), float(r["longitude"])
                if abs(la - lat0) > 0.6 or abs(lo - lon0) > 0.6: continue
                d = 2 * 6371 * math.asin(math.sqrt(math.sin(math.radians(la - lat0) / 2) ** 2 + math.cos(math.radians(lat0)) * math.cos(math.radians(la)) * math.sin(math.radians(lo - lon0) / 2) ** 2))
                if d > 60: continue
                t = r["acq_time"].zfill(4)
                out.append([round(la, 4), round(lo, 4), round(d, 1), name, r.get("confidence", ""), float(r.get("frp") or 0), f"{r['acq_date']}T{t[:2]}:{t[2:]}:00Z"])
        except Exception as e:
            print("firms", name, e)
    out.sort(key=lambda x: x[2])
    return {"t": now.strftime("%Y-%m-%d %H:%M:%S"), "ok": ok, "l": out} if ok else None

OVP = ["https://maps.mail.ru/osm/tools/overpass/api/interpreter", "https://overpass-api.de/api/interpreter",
       "https://overpass.private.coffee/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
Q_RIOS = '[out:json][timeout:25];(way["waterway"="river"]["name"~"Fr[ií]o|Bogot",i](4.80,-74.13,4.96,-73.99);node["place"]["name"~"Cairo|Ibar[oó]",i](4.80,-74.13,4.96,-73.99);way["place"]["name"~"Cairo|Ibar[oó]",i](4.80,-74.13,4.96,-73.99););out geom;'
Q_BASE = '[out:json][timeout:60];(node["place"~"^(neighbourhood|suburb|quarter|hamlet|village|isolated_dwelling|locality)$"](4.81,-74.13,4.94,-73.98);way["place"~"^(neighbourhood|suburb|quarter)$"](4.81,-74.13,4.94,-73.98);way["highway"~"^(trunk|primary|secondary)$"](4.81,-74.13,4.94,-73.98););out center geom;'

def overpass(q):
    from urllib.parse import urlencode
    for u in OVP:
        try:
            req = Request(u, data=urlencode({"data": q}).encode(), headers=UA)
            with urlopen(req, timeout=120) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            print("overpass", u, e)
    return None

def osm_static():
    """Capas de OpenStreetMap (ríos, barrios, vías) guardadas una vez por semana en osm.json."""
    if os.path.exists("osm.json") and (dt.datetime.now().timestamp() - os.path.getmtime("osm.json")) < 6 * 86400:
        try:
            if json.load(open("osm.json", encoding="utf-8")).get("base"): return
        except Exception: pass
    r, b = overpass(Q_RIOS), overpass(Q_BASE)
    if r and b:
        json.dump({"t": dt.datetime.now(TZ).strftime("%Y-%m-%d %H:%M"), "rios": r.get("elements", []), "base": b.get("elements", [])},
                  open("osm.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        print("osm ok")

WX_PTS = [("Centro", 4.862, -74.058), ("Norte", 4.900, -74.055), ("Sur", 4.835, -74.050),
          ("Oriente (cerros)", 4.870, -74.022), ("Occidente (cerros)", 4.875, -74.092)]

def wx():
    """Temperatura y viento actuales (Open-Meteo) en 5 puntos de Chía, consultados desde el servidor
    para que el tablero tenga datos aunque una conexión agote su cuota diaria."""
    lat = ",".join(str(p[1]) for p in WX_PTS); lon = ",".join(str(p[2]) for p in WX_PTS)
    u = ("https://api.open-meteo.com/v1/forecast?latitude=" + lat + "&longitude=" + lon +
         "&timezone=America/Bogota&current=temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m,wind_gusts_10m")
    j = json.loads(get(u))
    if isinstance(j, dict): j = [j]
    pts = []
    for p, o in zip(WX_PTS, j):
        c = o.get("current", {})
        pts.append([p[0], p[1], p[2], o.get("elevation"), c.get("temperature_2m"), c.get("relative_humidity_2m"),
                    c.get("wind_speed_10m"), c.get("wind_direction_10m"), c.get("wind_gusts_10m")])
    return {"t": j[0]["current"]["time"], "p": pts}

def metno():
    """Respaldo del modelo: MET Norway (Instituto Meteorológico de Noruega), hora actual en el centro de Chía."""
    j = json.loads(get("https://api.met.no/weatherapi/locationforecast/2.0/compact?lat=4.862&lon=-74.058"))
    now = dt.datetime.now(dt.timezone.utc)
    ts = [x for x in j["properties"]["timeseries"] if dt.datetime.fromisoformat(x["time"].replace("Z", "+00:00")) <= now]
    x = (ts or j["properties"]["timeseries"])[-1] if ts else j["properties"]["timeseries"][0]
    d = x["data"]["instant"]["details"]
    t = dt.datetime.fromisoformat(x["time"].replace("Z", "+00:00")).astimezone(TZ).strftime("%Y-%m-%dT%H:%M")
    return {"t": t, "src": "metno", "p": [["Centro", 4.862, -74.058, j["geometry"]["coordinates"][2], d.get("air_temperature"),
             d.get("relative_humidity"), round(d.get("wind_speed", 0) * 3.6, 1), d.get("wind_from_direction"), None]]}

def metar():
    """Observación oficial del aeropuerto de Guaymaral (SKGY, límite sur de Chía); si no hay, El Dorado (SKBO)."""
    raw = get("https://aviationweather.gov/api/data/metar?ids=SKGY,SKBO&format=json&hours=3")
    rows = json.loads(raw)
    for icao, nombre in (("SKGY", "Aeropuerto Guaymaral (Aerocivil)"), ("SKBO", "Aeropuerto El Dorado (Aerocivil)")):
        r = [x for x in rows if x.get("icaoId") == icao and x.get("temp") is not None]
        if not r: continue
        r.sort(key=lambda x: x.get("obsTime", 0)); x = r[-1]
        T, Td = x.get("temp"), x.get("dewp")
        hr = round(100 * math.exp(17.625 * Td / (243.04 + Td)) / math.exp(17.625 * T / (243.04 + T))) if Td is not None else None
        kt = lambda v: None if v is None or isinstance(v, str) else round(v * 1.852)
        wd = x.get("wdir"); wd = None if isinstance(wd, str) else wd
        t = dt.datetime.fromtimestamp(x["obsTime"], dt.timezone.utc).astimezone(TZ).strftime("%Y-%m-%dT%H:%M")
        return {"st": icao, "n": nombre, "t": t, "T": T, "HR": hr, "wd": wd, "ws": kt(x.get("wspd")), "g": kt(x.get("wgst")), "raw": x.get("rawOb", "")}
    return None

def omd():
    """Serie diaria (36 días atrás + 3 de pronóstico) y condición actual para el boletín diario,
    consultada desde el servidor para que el boletín no dependa de la cuota de la oficina."""
    u = ("https://api.open-meteo.com/v1/forecast?latitude=4.8617&longitude=-74.0583&timezone=America/Bogota"
         "&current=temperature_2m,relative_humidity_2m,wind_speed_10m,wind_gusts_10m,cloud_cover"
         "&daily=precipitation_sum,temperature_2m_max,temperature_2m_min,relative_humidity_2m_min,wind_gusts_10m_max,et0_fao_evapotranspiration,precipitation_probability_max"
         "&past_days=36&forecast_days=3")
    j = json.loads(get(u)); D = j["daily"]; c = j["current"]; hoy = c["time"][:10]
    r1 = lambda v: None if v is None else round(v, 1)
    obs, fc = [], []
    for i, t in enumerate(D["time"]):
        if t < hoy:
            obs.append([t, r1(D["precipitation_sum"][i]), r1(D["temperature_2m_max"][i]), r1(D["temperature_2m_min"][i]),
                        D["relative_humidity_2m_min"][i], None if D["wind_gusts_10m_max"][i] is None else round(D["wind_gusts_10m_max"][i]),
                        r1(D["et0_fao_evapotranspiration"][i])])
        else:
            fc.append([t, r1(D["temperature_2m_max"][i]), r1(D["temperature_2m_min"][i]), D["relative_humidity_2m_min"][i],
                       r1(D["precipitation_sum"][i]), D["precipitation_probability_max"][i],
                       None if D["wind_gusts_10m_max"][i] is None else round(D["wind_gusts_10m_max"][i])])
    return {"fecha": hoy, "corte": c["time"][11:16] + " HLC", "elev": j.get("elevation"),
            "actual": {"t": c["temperature_2m"], "hr": c["relative_humidity_2m"], "v": c["wind_speed_10m"], "raf": c["wind_gusts_10m"], "nub": c["cloud_cover"]},
            "obs": obs[-35:], "fc": fc[:3]}

def om_cache(now):
    """Copia de las mismas consultas de Open-Meteo que hace el tablero (lluvia, índice de incendio y calidad
    del aire). El tablero la usa si Open-Meteo no responde desde la conexión de quien lo mira."""
    from urllib.parse import urlencode
    lat = ",".join(["4.8617", "4.9167", "4.9186", "5.0256"]); lon = ",".join(["-74.0583", "-74.0939", "-74.0275", "-73.995"])
    U = {
      "om": "https://api.open-meteo.com/v1/forecast?" + urlencode({"latitude": lat, "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,precipitation,rain,weather_code,cloud_cover,wind_speed_10m",
            "minutely_15": "precipitation", "past_minutely_15": "8", "forecast_minutely_15": "8",
            "hourly": "precipitation,precipitation_probability", "past_days": "3", "forecast_days": "2", "timezone": "America/Bogota"}),
      "fire": "https://api.open-meteo.com/v1/forecast?" + urlencode({"latitude": "4.8617", "longitude": "-74.0583",
            "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,wind_gusts_10m,wind_direction_10m",
            "hourly": "vapour_pressure_deficit,soil_moisture_0_to_1cm",
            "daily": "precipitation_sum,temperature_2m_max,relative_humidity_2m_min,wind_speed_10m_max,et0_fao_evapotranspiration,uv_index_max",
            "past_days": "31", "forecast_days": "7", "timezone": "America/Bogota"}),
      "aq": "https://air-quality-api.open-meteo.com/v1/air-quality?" + urlencode({"latitude": "4.8617", "longitude": "-74.0583",
            "current": "pm2_5,pm10,us_aqi", "timezone": "America/Bogota"}),
    }
    out = {"t": now.strftime("%Y-%m-%dT%H:%M:%S-05:00")}
    for k, u in U.items():
        try: out[k] = json.loads(get(u))
        except Exception as e: print("om_cache", k, e)
    if len(out) > 1:
        open("om_cache.json", "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, separators=(",", ":")))

def main():
    now = dt.datetime.now(TZ)
    home = get(B + "camarasrios/?_=" + str(int(now.timestamp())))
    P = []
    m = re.search(r"const P = (\[[\s\S]*?\]);", home)
    if m:
        try: P = json.loads(m.group(1))
        except Exception: P = []
    est = []
    for card in re.findall(r'<article class="card">([\s\S]*?)</article>', home):
        v = re.search(r'<a class="ver" href="([^"]+)"', card)
        if not v: continue
        cid = v.group(1).strip("/")
        name = txt((re.search(r"<h3>([\s\S]*?)</h3>", card) or [None, ""])[1])
        tag = re.search(r'<span class="tag">([^<]+)</span>', card)
        img = re.search(r'<img src="([^"]+)"', card)
        niv = re.search(r'class="cl-n">([^<]+)<', card)
        ce = re.search(r'class="cl-e cl-(\w+)">([^<]+)<', card)
        q = re.search(r'class="cl-q"[^>]*>[\s\S]*?<b>([^<]+)</b>', card)
        h = re.search(r'class="cl-h">([^<]+)<', card)
        foto = img.group(1) if img and "fotos/nodo" in img.group(1) else None
        fh = None
        if foto:
            mm = re.search(r"(\d{8})/(\d{6})", foto)
            if mm:
                d, t = mm.groups(); fh = f"{d[:4]}-{d[4:6]}-{d[6:]} {t[:2]}:{t[2:4]}:{t[4:]}"
        cm = None
        if niv:
            x = re.search(r"([\d.,]+)\s*m", niv.group(1))
            if x: cm = round(float(x.group(1).replace(",", ".")) * 100)
        lect, dist = None, None
        if h:
            hh = re.search(r"Lectura (\d{1,2}:\d{2})", h.group(1)); dd = re.search(r"distancia (\d+)", h.group(1))
            if hh and fh: lect = fh[:11] + hh.group(1) + ":00"
            if dd: dist = int(dd.group(1))
        est.append([cid, name, txt(tag.group(1)) if tag else "", True, cm is not None, cm, dist, lect,
                    ce.group(1) if ce else "sin", txt(ce.group(2)) if ce else "", foto.split("camarasrios/")[-1] if foto else None,
                    fh, None, None, txt(q.group(1)) if q else ""])
    for p in P:
        if p.get("off") and p.get("url"):
            est.append([p["url"].strip("/"), p.get("n"), p.get("rio"), False, False, None, None, None, "sin", "", None, None, None, None, ""])
    env = []
    for blk in re.findall(r'<span class="env-k">([\s\S]*?)</span>([\s\S]*?)(?=<span class="env-k">|</section>)', home):
        v = re.search(r'class="env-v">([\s\S]*?)</span>', blk[1]); g = re.search(r'class="env-tag">([\s\S]*?)</span>', blk[1]); s = re.search(r'class="sismo-sub">([\s\S]*?)</span>', blk[1])
        env.append([txt(blk[0]), txt(v.group(1)) if v else "", txt(g.group(1)) if g else "", txt(s.group(1)) if s else ""])
    nodos = {}
    y = now - dt.timedelta(days=1)
    for nid in ["darien", "peralta", "colombia", "emserchia"]:
        last, rows = None, []
        try:
            t = get(B + "regleta" + nid + ".php")
            fm = re.search(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", t); vm = re.search(r"<td>\s*(-?[\d.]+)\s*</td>", t)
            if fm and vm: last = [fm.group(1), float(vm.group(1))]
            c = get(B + f"cuadro{nid}.php?fecha_inicio={y:%Y-%m-%d}&hora_inicio=00:00&fecha_fin={now:%Y-%m-%d}&hora_fin=23:59")
            for a, b in re.findall(r"<td[^>]*>\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2}(?::\d{2})?)\s*</td>\s*<td[^>]*>\s*(-?[\d.,]+)\s*</td>", c):
                rows.append([a[5:16], round(float(b.replace(",", ".")))])
        except Exception as e:
            print("nodo", nid, e)
        rows.sort()
        if len(rows) > 60:
            k = -(-len(rows) // 60); rows = [r for i, r in enumerate(rows) if i % k == 0 or i == len(rows) - 1]
        nodos[nid] = {"l": last, "r": rows}
    # historial propio de niveles (7 días), a partir de las lecturas públicas
    hist = {}
    if os.path.exists("datos_sat.js"):
        try:
            old = json.loads(open("datos_sat.js", encoding="utf-8").read().split("window.SAT_DATA=", 1)[1].rstrip().rstrip(";"))
            hist = old.get("h", {})
        except Exception: hist = {}
    lim = (now - dt.timedelta(days=7)).strftime("%Y-%m-%d %H:%M")
    for e in est:
        if e[5] is not None and e[7]:
            arr = hist.setdefault(e[0], [])
            if not arr or arr[-1][0] != e[7][:16]: arr.append([e[7][:16], e[5]])
            hist[e[0]] = [x for x in arr if x[0] >= lim]
    if not est:
        raise SystemExit("La página del SAT no devolvió tarjetas: no se actualiza.")
    data = {"g": now.strftime("%Y-%m-%d %H:%M:%S"), "e": est, "env": env, "n": nodos, "h": hist, "pub": 1}
    f = firms(now)
    if f: data["f"] = f
    try: data["wx"] = wx()
    except Exception as e:
        print("wx", e)
        try: data["wx"] = metno()
        except Exception as e2: print("metno", e2)
    try: data["omd"] = omd()
    except Exception as e: print("omd", e)
    try: om_cache(now)
    except Exception as e: print("omd", e)
    try:
        o = metar()
        if o: data["obs"] = o
    except Exception as e: print("metar", e)
    open("datos_sat.js", "w", encoding="utf-8").write(
        "/* Datos públicos del SAT Chía para MONITOREO METEOROLÓGICO CHÍA. Se actualiza solo cada 15 minutos. */\nwindow.SAT_DATA=" +
        json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print("ok", len(est), "estaciones,", len(env), "sensores")

if __name__ == "__main__":
    try: osm_static()
    except Exception as e: print("osm", e)
    main()
