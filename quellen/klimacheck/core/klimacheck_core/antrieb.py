"""Atmosphärischer Antrieb wie ENVI-met "Simple Forcing" für PALM-meteo `synthetic`.

Projektentscheidung 2026-11-11 (docs/palm/sparsamer-aufbau-100m.md, Abschnitt 8):
Tagesgang von T und rH linear zwischen einstellbarem Minimum und Maximum,
Wind konstant in 10 m, wolkenlos. Daraus entstehen stündliche Randprofile:

* Θ: höhenkonstant bis z_i (Mischungsschicht), darüber das feste Morgenprofil
  Θ0 + γ z. Θ0 ist der Wert zur Uhrzeit von Tmin; z_i folgt aus der
  Parcel-Methode (Holzworth 1964): z_i = (Θ_m − Θ0) / γ.
* q (Mischungsverhältnis): höhenkonstant aus rH(t), T(t) und dem Bodendruck,
  Sättigungsdampfdruck nach der Magnus-Formel mit den Konstanten aus PALM
  (basic_constants_and_equations_mod.f90, magnus_0d).
* u, v: logarithmisches Profil durch den Wert in 10 m, darüber ab z_log_max
  konstant; meteorologische Windrichtung (90° = Wind aus Osten).

Benannte Vereinfachungen: T in 2 m gilt als Θ der Mischungsschicht; Θ = T bei
p = p0 = 1000 hPa am Boden; Boden-Startwerte sind Platzhalter (der
Oberflächen-Vorlauf von PALM stellt sie ein).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np

from .meldungen import Meldung

T0 = 273.15                    # degc_to_k in PALM
RD_D_RV = 287.0 / 461.51       # r_d / r_v in PALM


ANTRIEB_FELDER = ("t_min", "h_t_min", "t_max", "h_t_max", "rh_min", "h_rh_min", "rh_max", "h_rh_max",
                  "wind_10m", "richtung", "z0")


@dataclass
class SimpleForcing:
    """Einstellbare Eingaben; Vorgabe = heißer Tag (Projektleiter, 2026-11-11)."""
    t_min: float = 21.0        # °C
    h_t_min: int = 5           # Uhrzeit (h)
    t_max: float = 35.0        # °C
    h_t_max: int = 16
    rh_min: float = 43.0       # %
    h_rh_min: int = 16
    rh_max: float = 75.0       # %
    h_rh_max: int = 4
    wind_10m: float = 2.0      # m/s
    richtung: float = 180.0    # Grad, meteorologisch (Herkunft); Süd, Mitte von Südost–Südwest (Festlegung 11.11.2026)
    z0: float = 0.1            # m
    gamma: float = 0.0033      # K/m, Θ-Gradient der Normatmosphäre (g/c_p − 6,5 K/km)
    p_boden: float = 100000.0  # Pa
    z_log_max: float = 200.0   # m, darüber Wind konstant
    hoehen: list = field(default_factory=lambda: (
        list(np.arange(0.0, 300.0, 5.0)) + list(np.arange(300.0, 3001.0, 100.0))))


def linearer_tagesgang(v_min: float, h_min: int, v_max: float, h_max: int) -> np.ndarray:
    """24 Stundenwerte (0–23 h), linear zwischen Min und Max, periodisch über Mitternacht.

    Gleiches Ergebnis wie der Simple-Forcing-Dialog im QGIS-Plugin
    geodata2ENVI-met (update_temp_and_hum_simpleforcing); eigene Umsetzung.
    """
    if not (0 <= h_min < 24 and 0 <= h_max < 24) or h_min == h_max:
        raise Meldung("msg.forcing.min_max_hours_invalid", "Uhrzeiten von Min und Max müssen verschieden sein und in 0–23 liegen")
    werte = np.empty(24)
    auf = (h_max - h_min) % 24          # Stunden steigend von Min nach Max
    ab = 24 - auf                        # Stunden fallend von Max nach Min
    for h in range(24):
        s = (h - h_min) % 24
        if s <= auf:
            werte[h] = v_min + (v_max - v_min) * s / auf
        else:
            werte[h] = v_max - (v_max - v_min) * (s - auf) / ab
    return werte


def magnus(t_k):
    """Sättigungsdampfdruck in Pa, Formel und Konstanten wie PALM magnus_0d."""
    return 611.2 * np.exp(17.62 * (t_k - T0) / (t_k - 29.65))


def mischungsverhaeltnis(t_c, rh, p):
    e = np.asarray(rh) / 100.0 * magnus(np.asarray(t_c) + T0)
    return RD_D_RV * e / (p - e)


def _profile(f: SimpleForcing, t, rh, p, wind, theta_0):
    """Profile pt, qv, u, v je Zeitpunkt aus T (°C), rH (%), p (Pa), Wind (m/s) und Θ0 (K)."""
    z = np.asarray(f.hoehen, dtype=float)
    t, rh, p, wind, theta_0 = (np.asarray(x, dtype=float) for x in (t, rh, p, wind, theta_0))
    theta_m = t + T0
    zi = np.maximum(theta_m - theta_0, 0.0) / f.gamma
    pt = np.where(z[None, :] <= zi[:, None], theta_m[:, None], theta_0[:, None] + f.gamma * z[None, :])
    qv = np.repeat(np.asarray(mischungsverhaeltnis(t, rh, p))[:, None], z.size, axis=1)
    zz = np.clip(z, f.z0, f.z_log_max)
    form = np.log(zz / f.z0) / math.log(10.0 / f.z0)
    form[z < f.z0] = 0.0
    betrag = wind[:, None] * form[None, :]
    rad = math.radians(f.richtung)
    return dict(z=z, t=t, rh=rh, zi=zi, pt=pt, qv=qv, u=-betrag * math.sin(rad), v=-betrag * math.cos(rad))


def stundenprofile(f: SimpleForcing):
    """Stündliche Profile pt, qv, u, v auf den Höhen f.hoehen; außerdem z_i und T, rH."""
    t = linearer_tagesgang(f.t_min, f.h_t_min, f.t_max, f.h_t_max)
    rh = linearer_tagesgang(f.rh_min, f.h_rh_min, f.rh_max, f.h_rh_max)
    return _profile(f, t, rh, np.full(24, f.p_boden), np.full(24, f.wind_10m), np.full(24, f.t_min + T0))


@dataclass
class Reihe:
    """Stündliche Messreihe in UTC für Läufe mit gemessenem Antrieb (aus antrieb_bauen.py).

    Strahlung (W/m², horizontal) ist optional; fehlt sie, rechnet PALM clear-sky.
    """
    zeiten: list                 # datetime, UTC, stündlich lückenlos
    t: np.ndarray                # °C, 2 m
    rh: np.ndarray               # %
    wind: np.ndarray             # m/s, 10 m (Mindestwind schon angewandt)
    p: np.ndarray                # Pa
    richtung: float              # Grad, meteorologisch
    sw: np.ndarray | None = None       # Globalstrahlung
    sw_dif: np.ndarray | None = None   # diffuse Strahlung
    lw: np.ndarray | None = None       # langwellige Gegenstrahlung
    wasser: np.ndarray | None = None   # Wassertemperatur °C (Stationssensor), optional
    quelle: str = ""

    def index(self, t: datetime) -> int:
        i = round((t - self.zeiten[0]).total_seconds() / 3600.0)
        if not 0 <= i < len(self.zeiten) or self.zeiten[i] != t:
            raise Meldung("msg.forcing.series_time_not_covered", f"Antriebsreihe deckt {t:%Y-%m-%d %H:%M} UTC nicht ab "
                             f"({self.zeiten[0]:%Y-%m-%d %H:%M} bis {self.zeiten[-1]:%Y-%m-%d %H:%M})", time_utc=t.isoformat(),
                          series_start_utc=self.zeiten[0].isoformat(), series_end_utc=self.zeiten[-1].isoformat())
        return i


def richtungsmittel(rs, ws) -> float | None:
    """Mit der Geschwindigkeit gewichtetes Mittel der Richtungen (Vektormittel), Grad; None ohne Richtung."""
    x = sum(w * math.sin(math.radians(r)) for r, w in zip(rs, ws) if r is not None)
    y = sum(w * math.cos(math.radians(r)) for r, w in zip(rs, ws) if r is not None)
    if x == 0 and y == 0:
        return None
    return round(math.degrees(math.atan2(x, y)) % 360.0, 1)


def reihe_ausschnitt(prot: dict, tag, wind_min: float | None = None) -> dict:
    """Protokoll einer Reihe für einen Fall einfrieren (docs/palm/antrieb-wege.md, Abschnitt 4.10).

    Gesamtreihe (prot["gesamt"], z. B. ein ganzes TRY-Jahr): Ausschnitt Vortag 0 Uhr bis Folgetag 1 Uhr
    Modellzeit (MEZ), wie reihe_bauen.py ihn für einen einzelnen Tag schneidet; die feste Richtung für PALM
    wird für den Tag neu gemittelt (6–20 Uhr MESZ), außer sie war beim Bauen fest vorgegeben.
    wind_min (Einstellung des Falls): Wind je Stunde neu = max(wind_gemessen, wind_min).
    Ohne Gesamtreihe und ohne wind_min bleibt das Protokoll unverändert.
    """
    from datetime import date, datetime as _dt
    if isinstance(tag, str):
        tag = date.fromisoformat(tag)
    p = dict(prot)
    st = list(prot["stunden"])
    if prot.get("gesamt"):
        a0 = _dt.combine(tag - timedelta(days=1), _dt.min.time())
        a1 = _dt.combine(tag + timedelta(days=1), _dt.min.time()) + timedelta(hours=1)
        st = [h for h in st if a0 <= _dt.fromisoformat(h["modellzeit"]) <= a1]
        if len(st) != int((a1 - a0).total_seconds() // 3600) + 1:
            raise Meldung("msg.forcing.series_day_not_covered", f"Reihe deckt {tag} mit Vortag und Folgetag nicht lückenlos ab", date=str(tag))
        p.update(gesamt=False, tage=[tag.isoformat()],
                 ausschnitt={"aus": "Gesamtreihe", "von": st[0]["modellzeit"], "bis": st[-1]["modellzeit"]})
        if prot.get("richtung_herkunft") != "--richtung":
            th = [h for h in st if h["modellzeit"][:10] == tag.isoformat() and 5 <= int(h["modellzeit"][11:13]) <= 19]
            r = richtungsmittel([h.get("richtung_gemessen") for h in th], [h.get("wind_gemessen") or 0 for h in th])
            if r is not None:
                p.update(richtung=r, richtung_herkunft="Vektormittel der Richtung, gewichtet mit der Geschwindigkeit, "
                                                       "Falltag 6–20 Uhr MESZ")
    if wind_min is not None:
        if not 0 <= wind_min <= 10:
            raise Meldung("msg.common.out_of_range", "Mindestwind: 0 bis 10 m/s", field="simulation.wind_min_ms", min=0, max=10)
        if any(h.get("wind_gemessen") is None for h in st):
            raise Meldung("msg.forcing.wind_min_requires_measured_wind", "Mindestwind neu setzen geht nur mit wind_gemessen in jeder Stunde")
        st = [dict(h, wind=max(h["wind_gemessen"], wind_min)) for h in st]
        p["wind_min"] = wind_min
    p["stunden"] = st
    if "wind_gemessen" in (st[0] if st else {}):
        p["wind_angehoben"] = sum(h["wind"] > h["wind_gemessen"] for h in st)
    return p


def reihe_laden(pfad) -> Reihe:
    """Protokoll von station_antrieb.py/antrieb_bauen.py (<name>_protokoll.json) als Reihe."""
    import json
    from pathlib import Path
    d = json.loads(Path(pfad).read_text(encoding="utf-8"))
    st = d["stunden"]
    zeiten = [datetime.fromisoformat(s["utc"]) for s in st]
    if any((b - a) != timedelta(hours=1) for a, b in zip(zeiten, zeiten[1:])):
        raise Meldung("msg.forcing.series_hours_not_contiguous", "Stunden nicht lückenlos",
                      series=Path(pfad).stem.removesuffix("_protokoll"), nur_protokoll={"path": str(pfad)})
    arr = lambda k: np.array([s[k] for s in st], dtype=float)   # noqa: E731
    mit_strahlung = all(k in st[0] for k in ("sw_global", "sw_dif", "lw"))
    return Reihe(zeiten=zeiten, t=arr("t_c"), rh=arr("rh"), wind=arr("wind"), p=arr("p_hpa") * 100.0,
                 richtung=float(d["richtung"]),
                 sw=arr("sw_global") if mit_strahlung else None, sw_dif=arr("sw_dif") if mit_strahlung else None,
                 lw=arr("lw") if mit_strahlung else None,
                 wasser=arr("wasser_c") if all("wasser_c" in s for s in st) else None, quelle=str(pfad))


def wasser_tagesmittel(r: Reihe, tag, utc_versatz: int) -> float | None:
    """Mittel der gemessenen Wassertemperatur über den Ortstag (°C), sonst None."""
    if r.wasser is None:
        return None
    t0 = datetime.combine(tag, datetime.min.time()) - timedelta(hours=utc_versatz)
    return float(np.mean([r.wasser[r.index(t0 + timedelta(hours=h))] for h in range(24)]))


def reihe_als_simple(r: Reihe, tag, utc_versatz: int, basis: SimpleForcing | None = None) -> SimpleForcing:
    """Kennwerte des Ortstags (Min/Max mit Uhrzeit, Windmittel) als SimpleForcing.

    Für Vorlauf (spinup_pt_mean/-amplitude), Puffer und Oberflächenmodus; die LES-Profile
    kommen aus der Reihe selbst (synthetic_yaml_reihe).
    """
    from dataclasses import replace
    t0 = datetime.combine(tag, datetime.min.time()) - timedelta(hours=utc_versatz)
    idx = [r.index(t0 + timedelta(hours=h)) for h in range(24)]
    t, rh, w = r.t[idx], r.rh[idx], r.wind[idx]

    def stunden(x):        # über den Tag konstant: Max 12 h nach Min (Verlauf bleibt flach)
        lo, hi = int(x.argmin()), int(x.argmax())
        return lo, (hi if hi != lo else (lo + 12) % 24)
    (h_tn, h_tx), (h_rn, h_rx) = stunden(t), stunden(rh)
    return replace(basis or SimpleForcing(), t_min=float(t.min()), h_t_min=h_tn,
                   t_max=float(t.max()), h_t_max=h_tx, rh_min=float(rh.min()),
                   h_rh_min=h_rn, rh_max=float(rh.max()), h_rh_max=h_rx,
                   wind_10m=float(w.mean()), richtung=r.richtung, p_boden=float(r.p[idx].mean()))


def reihenprofile(r: Reihe, f: SimpleForcing):
    """Stündliche Profile aus der Messreihe (nicht periodisch).

    Wie stundenprofile, aber mit gemessenem T, rH, p und Wind je Stunde; Richtung aus f (bei
    gedrehtem Gitter dort schon in den Modellrahmen umgerechnet). Θ0 (Morgenprofil) ist das
    Minimum von T über die 24 h bis zur jeweiligen Stunde (am Reihenanfang über die vorhandenen).
    """
    theta_0 = np.array([r.t[max(0, i - 23):i + 1].min() for i in range(len(r.t))]) + T0
    return _profile(f, r.t, r.rh, r.p, r.wind, theta_0)


def _synthetic_text(p, idx, zeiten, kopf, case, base, gitter, nz, winddamp, p_surf, t_mittel) -> str:
    def liste(a, n=4):
        return "[" + ", ".join(f"{x:.{n}f}" for x in a) + "]"

    def var(name, arr, n):
        zeilen = [f"        {name}:", "            profiles:"]
        zeilen += [f"                - {liste(arr[i], n)}" for i in idx]
        zeilen.append(f"            heights: {liste(p['z'], 1)}")
        zeilen.append("            times:")
        zeilen += [f"                - {zt}" for zt in zeiten]
        return zeilen

    out = [
        kopf,
        f"case: {case}",
        "tasks:", "    - synthetic"] + (["    - winddamp"] if winddamp else []) + [
        "paths:", f"    base: '{base}/{{case}}{{scenario}}'",
        "output:", "    overwrite: true",
        "intermediate_files:", "    delete_after_success: true",
    ]
    if gitter:
        out += ["domain:", f"    dz: {gitter['dz']}", f"    nz: {gitter['nz']}",
                f"    dz_stretch_level: {gitter['dz_stretch_level']}",
                f"    dz_stretch_factor: {gitter['dz_stretch_factor']}",
                f"    dz_max: {gitter['dz_max']}"]
    elif nz:
        out += ["domain:", f"    nz: {nz}"]
    out += [
        "simulation:",
        f"    origin_time: {zeiten[0]}",
        f"    length: {len(zeiten) - 1} h",
        "    timestep: 1 h",
        "verbosity: 2",
        "synthetic:",
        f"    p_surf: {p_surf:.1f}",
        "    prof_vars:",
    ]
    out += var("pt", p["pt"], 3) + var("qv", p["qv"], 6) + var("u", p["u"], 3) + var("v", p["v"], 3)
    out += ["        w:", "            profiles:", "                - [0.0]", "            heights: [0.0]"]
    out += ["        soil_t:", "            profiles:",
            f"                - {liste([t_mittel] * 4, 2)}",
            "            heights: [0.05, 0.25, 0.7, 1.5]",
            "        soil_m:", "            profiles:",
            "                - [0.25, 0.25, 0.25, 0.25]",
            "            heights: [0.05, 0.25, 0.7, 1.5]"]
    if winddamp:
        out += ["winddamp:", "    damping_dist: 2", "    num_zeroed: 1", "    stagger_method: minimum"]
    out.append("")
    return "\n".join(out)


def synthetic_yaml(f: SimpleForcing, case: str, base: str, tag: datetime,
                   stunde_von: int = 0, stunde_bis: int = 24, nz: int | None = None,
                   gitter: dict | None = None, utc_versatz: int = 0,
                   winddamp: bool = True) -> str:
    """Konfiguration für PALM-meteo (Task synthetic, optional winddamp) als YAML-Text.

    tag: Datum 00:00. Die Uhrzeiten von Tmin/Tmax usw. gelten als Ortszeit;
    utc_versatz (z. B. 2 für MESZ) verschiebt die Zeitstempel nach UTC, wie
    origin_date_time in PALM. Profile stündlich von stunde_von bis stunde_bis
    (einschließlich, Ortszeit). gitter: Ergebnis von domain.vertikales_gitter;
    setzt dz, nz und die Streckungsparameter gleich wie in der PALM-Namelist.
    """
    p = stundenprofile(f)
    stunden = list(range(stunde_von, stunde_bis + 1))
    idx = [h % 24 for h in stunden]
    zeiten = [(tag + timedelta(hours=h - utc_versatz)).strftime("%Y-%m-%d %H:%M:%S") for h in stunden]
    return _synthetic_text(p, idx, zeiten, f"# Erzeugt von klimacheck_core.antrieb ({f})", case, base, gitter, nz,
                           winddamp, f.p_boden, float(np.mean(p["t"])) + T0)


def synthetic_yaml_reihe(r: Reihe, f: SimpleForcing, case: str, base: str, von_utc: datetime, stunden: int,
                         gitter: dict | None = None, winddamp: bool = True) -> str:
    """Wie synthetic_yaml, aber mit den gemessenen Stundenprofilen der Reihe ab von_utc.

    p_surf ist der mittlere gemessene Druck im Fenster; der Boden startet mit dem Mittel von T über
    die 24 h vor von_utc (Platzhalter wie beim einfachen Profil, der PALM-Vorlauf stellt ihn ein).
    """
    p = reihenprofile(r, f)
    i0 = r.index(von_utc)
    r.index(von_utc + timedelta(hours=stunden))
    idx = list(range(i0, i0 + stunden + 1))
    zeiten = [r.zeiten[i].strftime("%Y-%m-%d %H:%M:%S") for i in idx]
    t_boden = float(np.mean(r.t[max(0, i0 - 24):i0 + 1])) + T0
    kopf = f"# Erzeugt von klimacheck_core.antrieb aus der Messreihe {r.quelle}; Richtung {f.richtung:g} Grad"
    return _synthetic_text(p, idx, zeiten, kopf, case, base, gitter, None, winddamp,
                           float(np.mean(r.p[idx])), t_boden)


def strahlung_reihe(r: Reihe, von_utc: datetime, stunden: int) -> dict:
    """Externe Strahlung für PALM (radiation_scheme 'external') ab von_utc, stündlich.

    time_rad in s ab origin_date_time; PALM interpoliert linear zwischen den Stempeln und rechnet im
    Vorlauf clear-sky (radiation_model_mod.f90, PALM 25.10.1), deshalb erst ab 0 s.
    """
    if r.sw is None:
        raise Meldung("msg.forcing.series_without_radiation", "Antriebsreihe ohne Strahlung")
    i0 = r.index(von_utc)
    r.index(von_utc + timedelta(hours=stunden))
    idx = range(i0, i0 + stunden + 1)
    return {"origin_utc": von_utc.strftime("%Y-%m-%d %H:%M:%S"), "quelle": r.quelle,
            "time_rad": [3600.0 * k for k in range(stunden + 1)],
            "rad_sw_in": [float(r.sw[i]) for i in idx], "rad_sw_in_dif": [float(r.sw_dif[i]) for i in idx],
            "rad_lw_in": [float(r.lw[i]) for i in idx], "einheit": "W/m2",
            "bezug": "horizontal; Globalstrahlung, diffuser Anteil, langwellige Gegenstrahlung"}


def sonnenhoehe(breite: float, laenge: float, tag_im_jahr: int, sekunde_utc: float) -> float:
    """Sonnenhöhe in Grad wie PALM (radiation_model_mod.f90 in PALM 25.10.1, Zeile 2490 ff. und 7983 ff.).

    Deklination asin(sin 23,45° · sin(2π/365 · (Tag − 81))), Stundenwinkel 2π · s/86400 + λ − π;
    ohne Zeitgleichung, wie in PALM.
    """
    phi, lam = math.radians(breite), math.radians(laenge)
    d2 = 2.0 * math.pi / 365.0
    dekl = math.asin(math.sin(math.radians(23.45)) * math.sin(d2 * tag_im_jahr - d2 * 81.0))
    h = 2.0 * math.pi * (sekunde_utc / 86400.0) + lam - math.pi
    cz = math.sin(phi) * math.sin(dekl) + math.cos(phi) * math.cos(dekl) * math.cos(h)
    return math.degrees(math.asin(max(-1.0, min(1.0, cz))))


def sonnenstand(breite: float, laenge: float, tag_im_jahr: int, sekunde_utc: float) -> tuple[float, float]:
    """(Höhe, Azimut) in Grad; Höhe wie ``sonnenhoehe`` (PALM-Formel, ohne Zeitgleichung),
    Azimut von Norden im Uhrzeigersinn aus derselben Deklination und demselben Stundenwinkel."""
    phi, lam = math.radians(breite), math.radians(laenge)
    d2 = 2.0 * math.pi / 365.0
    dekl = math.asin(math.sin(math.radians(23.45)) * math.sin(d2 * tag_im_jahr - d2 * 81.0))
    h = 2.0 * math.pi * (sekunde_utc / 86400.0) + lam - math.pi
    cz = max(-1.0, min(1.0, math.sin(phi) * math.sin(dekl) + math.cos(phi) * math.cos(dekl) * math.cos(h)))
    az = math.atan2(math.sin(h), math.cos(h) * math.sin(phi) - math.tan(dekl) * math.cos(phi)) + math.pi
    return math.degrees(math.asin(cz)), math.degrees(az) % 360.0


def les_fenster(breite: float, laenge: float, tag, mindest_hoehe: float = 30.0,
                utc_versatz: int = 2) -> tuple[int, int, float, float]:
    """LES-Fenster in vollen Stunden Ortszeit, in dem die Sonne höher als mindest_hoehe steht.

    Rückgabe (von, bis, beginn, ende): beginn/ende exakt in Ortszeit-Stunden, von/bis auf die
    nächste volle Stunde gerundet (PALM-meteo-Antrieb ist stündlich).
    """
    doy = tag.timetuple().tm_yday
    stunden = [i / 60.0 for i in range(24 * 60 + 1)]                  # Ortszeit, Minutentakt
    ueber = [s for s in stunden
             if sonnenhoehe(breite, laenge, doy, ((s - utc_versatz) % 24) * 3600.0) > mindest_hoehe]
    if not ueber:
        raise Meldung("msg.forcing.sun_below_min_elevation", f"Sonne erreicht {mindest_hoehe}° an diesem Tag nicht", sun_elevation_min_deg=mindest_hoehe, date=tag.isoformat())
    beginn, ende = min(ueber), max(ueber)
    return int(round(beginn)), int(round(ende)), beginn, ende
