"""Unveränderlicher Standort nach Maßnahmen; parallele Referenzstufe 0.2.

Keine Modellrechnung oder fremden Installationsimporte. Laufkonfigurationen
werden erhalten, aber hier noch nicht physikalisch normalisiert/validiert.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, fields

import numpy as np

from .meldungen import Meldung, sammelmeldung
from .standort import Baum, Standort, standortbefunde


RASTEREINHEITEN = {
    "gebaeude_hoehe": "m_ueber_Grund", "gelaende": "m_im_Pakethoehenbezug",
    "veg_hoehe": "m_ueber_Grund", "veg_lad": "m2/m3", "veg_lai": "m2/m2",
    "kronen_lad": "m2/m3", "kronen_bad": "m2/m3",
    "gruen_eg": "1", "gruen_og": "1", "gruen_dach": "1",
}


def _kanonisch(value):
    def number(item):
        if isinstance(item, np.generic):
            return item.item()
        raise TypeError(f"Not a JSON value: {type(item).__name__}")
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":"), default=number).encode("utf-8")


def _sha(value):
    return hashlib.sha256(value).hexdigest()


@dataclass(frozen=True)
class Raster:
    name: str
    form: tuple[int, ...]
    datentyp: str
    daten: bytes

    @classmethod
    def einfrieren(cls, name, values):
        a = np.asarray(values)
        if a.dtype.kind not in "biuf" or not np.isfinite(a).all():
            raise Meldung("msg.case_build.raster_values_not_finite", f"{name}: nur endliche numerische Rasterwerte erlaubt", raster=name)
        return cls(name, a.shape, a.dtype.str, a.tobytes(order="C"))

    def array(self):
        """Unveränderliche Sicht auf bytes; keine frei schaltbare Schreibfreigabe."""
        return np.frombuffer(self.daten, dtype=self.datentyp).reshape(self.form)

    def beschreibung(self):
        return {"form": list(self.form), "datentyp": self.datentyp,
                "einheit": RASTEREINHEITEN.get(self.name, "Kennung"),
                "orientierung": "Zeile_0_Norden", "sha256": _sha(self.daten)}


@dataclass(frozen=True)
class Referenzzustand:
    kennung: str
    inhalt_json: bytes
    raster: tuple[Raster, ...]

    @property
    def metadaten(self):
        """Neue Kopie; Bearbeitung verändert den eingefrorenen Zustand nicht."""
        return json.loads(self.inhalt_json)

    def standort(self):
        """Eigenständige mutable Kopie für bestehende Adapter."""
        value = self.metadaten["standort"]
        value["baeume"] = [Baum(**b) for b in value["baeume"]]
        value.update({r.name: r.array().copy() for r in self.raster})
        return Standort(**value)


def _definitionen(standort, katalog, db):
    definitions = db["eintraege"]
    selected = {}
    surfaces = []

    def take(ident):
        if ident in selected:
            return
        if ident not in definitions:
            raise Meldung("msg.case_build.material_reference_missing", f"Materialreferenz fehlt: {ident}", reference=ident)
        rec = definitions[ident]
        selected[ident] = rec
        for ref in rec.get("referenzen", {}).values():
            if isinstance(ref, str):
                take(ref)
        for layer in rec.get("schichten", []):
            ref = layer.get("material_ref")
            if ref and ref not in rec.get("fehlende_referenzen", []):
                take(ref)

    used = np.unique(standort.boden_code[standort.gebaeude_hoehe <= 0])
    package = (standort.materialien or {}).get("boden", {})
    for code in used:
        key = str(int(code))
        if key in katalog["materialien"]:
            item = katalog["materialien"][key]
            ident = "klimacheck:oberflaeche:" + item["name"]
            take(ident)
            # Abweichende Katalogzuordnung niemals still als gleiche Definition behandeln.
            actual = {k: v for k, v in definitions[ident]["zuordnungen"].items()
                      if k != "klimacheck_code"}
            if actual != item["palm"]:
                raise Meldung("msg.case_build.catalog_mapping_differs",
                              f"{key}: Katalog und Materialbestand haben andere Modellzuordnungen", material=ident)
            recorded = {}
            for prop in definitions[ident]["eigenschaften"].values():
                for evidence in prop["belege"]:
                    parameter = evidence.get("parameter", "")
                    if parameter.startswith("palm_pars/"):
                        recorded[parameter] = prop["wert"]
            requested = {f"palm_pars/{table}/{index}": value
                         for table, values in item.get("palm_pars", {}).items()
                         for index, value in values.items()}
            if recorded != requested:
                raise Meldung("msg.case_build.catalog_parameters_differ",
                              f"{key}: Katalog und Materialbestand haben andere Parameterüberschreibungen", material=ident)
            surfaces.append({"code": int(code), "ursprung": "catalog", "referenz": ident,
                             "katalog_parameter": item.get("palm_pars", {}),
                             "zellen": int(np.sum(standort.boden_code == code))})
        else:
            # Originalsatz bleibt vollständig erhalten. Modellreduktion macht der Adapter.
            surfaces.append({"code": int(code), "ursprung": "package",
                             "originalsatz": package[key],
                             "zellen": int(np.sum(standort.boden_code == code))})
    names = {key.casefold(): key for key in definitions if key.startswith("pflanze:palm:")}
    for plant in standort.pflanzen:
        ident = names.get(("pflanze:palm:" + plant["gattung"]).casefold())
        if ident is None:
            raise Meldung("msg.case_build.genus_missing_in_material_db", f"Pflanzengattung fehlt im Materialbestand: {plant['gattung']}", genus=plant["gattung"])
        take(ident)
    return surfaces, selected


def aufloesen(standort, katalog, materialdatenbank, *, massnahmen=(),
              antrieb=None, initialisierung=None, auswertung=None, herkunft=None):
    """Standort vollständig einfrieren, bestehende Maßnahmenlogik wiederverwenden.

    Referenzmaterialien sind nachvollziehbare Vorgaben, keine unabhängig
    berechneten PALM-Felder. Der Paralleladapter darf weiter den alten Treiber
    verwenden; eine produktive Umstellung ist damit nicht verbunden.
    """
    from .szenario import anwenden

    scene = standort
    report = {"massnahmen": []}
    if massnahmen:
        scene, report = anwenden(standort, list(massnahmen), katalog)
    errors = standortbefunde(scene, katalog)
    if errors:
        raise sammelmeldung("msg.case_build.site_unresolvable", "Standort nicht auflösbar:\n  ", errors)
    values = {}
    rasters = []
    for field in fields(Standort):
        value = getattr(scene, field.name)
        if isinstance(value, np.ndarray):
            rasters.append(Raster.einfrieren(field.name, value))
        elif field.name == "baeume":
            values[field.name] = [asdict(b) for b in value]
        else:
            values[field.name] = value
    surfaces, definitions = _definitionen(scene, katalog, materialdatenbank)
    blocks = {"antrieb": antrieb, "initialisierung": initialisierung, "auswertung": auswertung}
    meta = {
        "schema_version": "0.2", "stufe": "Standort_nach_Massnahmen",
        "standort": values, "raster": {r.name: r.beschreibung() for r in rasters},
        "katalog": katalog, "katalog_sha256": _sha(_kanonisch(katalog)),
        "materialbestand_sha256": _sha(_kanonisch(materialdatenbank)),
        "oberflaechen": surfaces, "materialdefinitionen": definitions,
        "massnahmen": list(massnahmen), "massnahmenbericht": report,
        "laufbloecke": blocks, "offene_laufbloecke": [k for k, v in blocks.items() if v is None],
        "laufbloecke_pruefstatus": "original_configurations_not_checked",
        "herkunft": herkunft or {},
        "grenzen": ["no_complete_run_state", "no_downstream_adjustments", "no_independent_validation"],
    }
    content = _kanonisch(meta)
    return Referenzzustand(_sha(content), content, tuple(rasters))
