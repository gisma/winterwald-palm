"""Fachmeldungen mit Sprachschlüssel und typisierten Parametern."""

import json

PROZESS_PREFIX = "KLIMACHECK_MELDUNG "


class Meldung(ValueError):
    """Deutscher Kompatibilitätstext und getrennte Angaben für das Protokoll."""

    def __init__(self, code: str, deutsch: str, /, *, nur_protokoll: dict | None = None, **params):
        super().__init__(deutsch)
        self.code = code
        self.params = params
        self.nur_protokoll = nur_protokoll or {}

    def objekt(self) -> dict:
        return {"code": self.code, "params": self.params}


class DateiExistiert(Meldung, FileExistsError):
    """Eine vorhandene Zieldatei bleibt erhalten."""


class Laufzeitfehler(Meldung, RuntimeError):
    """Fehler bei der Ausführung eines bereits angenommenen Auftrags."""


def sammelmeldung(code: str, deutsch: str, befunde: list[Meldung]) -> Meldung:
    return Meldung(code, deutsch + "\n  ".join(map(str, befunde)),
                  findings=[befund.objekt() for befund in befunde])


def prozesszeile(meldung: Meldung) -> str:
    """Ein Datensatz für den aufrufenden Prozess. Der übrige Logtext bleibt frei."""
    daten = {**meldung.objekt(), "detail": str(meldung), "nur_protokoll": meldung.nur_protokoll,
             "laufzeitfehler": isinstance(meldung, Laufzeitfehler)}
    return PROZESS_PREFIX + json.dumps(daten, ensure_ascii=True, allow_nan=False)


def prozessmeldung(logtext: str) -> Meldung | None:
    """Letzte strukturierte Meldung aus dem Bauprotokoll lesen."""
    for zeile in reversed(logtext.splitlines()):
        if not zeile.startswith(PROZESS_PREFIX):
            continue
        try:
            daten = json.loads(zeile[len(PROZESS_PREFIX):])
            typ = Laufzeitfehler if daten["laufzeitfehler"] else Meldung
            if isinstance(daten["code"], str) and isinstance(daten["detail"], str):
                return typ(daten["code"], daten["detail"], nur_protokoll=daten["nur_protokoll"], **daten["params"])
        except (ValueError, TypeError, KeyError):
            continue
    return None
