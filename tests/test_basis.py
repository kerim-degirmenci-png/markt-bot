"""Tests ohne Internet und ohne KI: Regeln, Rückfall-Bericht, HTML, Zeitplan."""
import datetime as dt
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from marktbot import ablauf, bericht, config, ki, signale  # noqa: E402
from marktbot.quellen import kurse, news  # noqa: E402

SCHWELLEN = config.einstellungen()["schwellen"]


def aktie(**kw):
    basis = {"ticker": "TEST", "name": "Test AG", "rsi14": 50, "abstand_52w_hoch_pct": -10, "volumen_vs_50t": 1.0,
             "cashflow_zu_gewinn": 1.2, "debt_to_equity": 50, "free_cashflow": 1e9, "nettogewinn": 1e9, "operative_marge": 0.2}
    basis.update(kw)
    return basis


def titel(sig):
    return {s["titel"] for s in sig}


def test_gewinn_nicht_gedeckt():
    assert "Gewinn nicht durch Cash gedeckt" in titel(signale.aktien_signale(aktie(cashflow_zu_gewinn=0.5), SCHWELLEN))


def test_negativer_fcf_bei_gewinn_ist_hohes_risiko():
    sig = signale.aktien_signale(aktie(free_cashflow=-5e8), SCHWELLEN)
    assert any(s["titel"].startswith("Negativer Free Cashflow") and s["staerke"] == "hoch" for s in sig)


def test_qualitaet_im_ausverkauf_braucht_zwei_signale():
    assert "Qualität im Ausverkauf" in titel(signale.aktien_signale(aktie(abstand_52w_hoch_pct=-30), SCHWELLEN))
    # Rücksetzer allein, aber negativer Free Cashflow -> keine Chance
    assert "Qualität im Ausverkauf" not in titel(signale.aktien_signale(aktie(abstand_52w_hoch_pct=-30, free_cashflow=-1), SCHWELLEN))


def test_fehlende_werte_erzeugen_keine_signale():
    leer = {"ticker": "X", "name": None}
    assert signale.aktien_signale(leer, SCHWELLEN) == []


def test_bitcoin_ueberhitzung_nur_mit_volumen():
    k = {"coins": [], "angst_gier": {"wert": 50}}
    assert signale.krypto_signale(k, {"rsi14": 80, "volumen_vs_50t": 1.0}, SCHWELLEN) == []
    assert "Überhitzung mit Volumen-Spike" in titel(signale.krypto_signale(k, {"rsi14": 80, "volumen_vs_50t": 2.5}, SCHWELLEN))


def test_extreme_angst_ist_chance_mit_gegenargument():
    sig = signale.krypto_signale({"coins": [], "angst_gier": {"wert": 7}}, {}, SCHWELLEN)
    assert sig[0]["art"] == "chance" and sig[0]["dagegen"]


def test_deutsche_zahlen():
    assert bericht.zahl(1234567.891) == "1.234.567,89"
    assert bericht.pct(-3.14159, 1, False) == "-3,1 %"
    assert bericht.zahl(None) == "–"
    assert bericht.gross(2.5e12) == "2,5 Bio."


def test_kurssignale_rsi_und_hoch():
    idx = pd.date_range("2026-01-01", periods=120, freq="D")
    h = pd.DataFrame({"Close": [100 + i for i in range(120)], "Volume": [1000] * 119 + [3000]}, index=idx)
    s = kurse.kurssignale(h)
    assert s["rsi14"] == 100.0 and s["abstand_52w_hoch_pct"] == 0.0 and s["volumen_vs_50t"] == 3.0


def test_laufender_tag_wird_entfernt():
    idx = pd.to_datetime(["2026-12-10", "2026-12-11", "2026-12-12"])
    h = pd.DataFrame({"Close": [1, 2, 3]}, index=idx)
    assert len(kurse.nur_abgeschlossene_tage(h, dt.date(2026, 12, 12))) == 2


def test_html_saeubern():
    assert news.text_saeubern("<p>Hallo &amp; <b>Welt</b></p>") == "Hallo & Welt"


def test_schema_ist_streng():
    s = ki._schema(ki.Bericht)
    def pruefe(k):
        if isinstance(k, dict):
            if "properties" in k:
                assert k["additionalProperties"] is False
                assert set(k["required"]) == set(k["properties"])
            for v in k.values():
                pruefe(v)
    pruefe(s)


def beispiel_tag(ki_ok=True):
    daten = {"datum": "2026-12-12", "maerkte": {"VIX": {"symbol": "^VIX", "kurs": 30.0, "tag_pct": 20.0}, "DAX": None},
             "aktien": [aktie(ticker="AAPL", name="Apple <Inc>", kurs=338.65, cashflow_zu_gewinn=0.5)],
             "bitcoin_kurse": {"rsi14": 40}, "sec_meldungen": [], "gurus": [], "fehler": ["Feed X: 404"],
             "krypto": {"coins": [{"id": "bitcoin", "name": "Bitcoin", "preis_eur": 80000.0, "aenderung_7d_pct": -12.0}],
                        "angst_gier": {"wert": 7, "stimmung": "Extreme Fear"}, "bitcoin_dominanz_pct": 54.5},
             "anzahl_meldungen": 1}
    daten["signale"] = signale.alle_signale(daten, SCHWELLEN)
    return {"datum": "2026-12-12", "erstellt": "12.12.2026 06:55", "ki_ok": ki_ok, "ki_fehler": "" if ki_ok else "Test",
            "bericht": ki.regel_bericht(daten), "daten": daten, "ausgewaehlt": [], "quellen_statistik": {"A": 3}}


def test_rueckfall_bericht_enthaelt_regel_risiken():
    tag = beispiel_tag(ki_ok=False)
    titel_risiken = " ".join(p["titel"] for p in tag["bericht"]["risiken"])
    assert "VIX" in titel_risiken and "Scharfer Kursrückgang" in titel_risiken


def test_webseite_und_mail_escapen_und_warnen(tmp_path):
    tag = beispiel_tag(ki_ok=False)
    seite = bericht.webseite(tag)
    assert "Apple &lt;Inc&gt;" in seite and "ohne KI-Einordnung" in seite
    m = bericht.mail(tag, "https://beispiel.de/berichte/2026-12-12.html")
    assert "ohne KI-Einordnung" in m and "https://beispiel.de/berichte/2026-12-12.html#risiken" in m
    (tmp_path / "tage").mkdir()
    (tmp_path / "tage" / "2026-12-12.json").write_text(json.dumps(tag), encoding="utf-8")
    bericht.seite_schreiben(tmp_path / "site", tmp_path / "tage", tag)
    assert "Archiv" in (tmp_path / "site" / "index.html").read_text(encoding="utf-8")


class Uhr:
    def __init__(self, t):
        self.t = t


@pytest.fixture
def zeitplan(monkeypatch, tmp_path):
    """Zeitplan-Lauf mit gefälschter Uhr, ohne Datenabruf und ohne Mail."""
    monkeypatch.setattr(ablauf, "STATUS", tmp_path / "status.json")
    monkeypatch.setattr(ablauf, "TAGE", tmp_path / "tage")
    monkeypatch.setattr(ablauf.config, "DATEN", tmp_path)
    uhr = Uhr(None)
    monkeypatch.setattr(ablauf, "jetzt_lokal", lambda cfg: uhr.t)
    erstellt, gesendet, geschlafen = [], [], []
    monkeypatch.setattr(ablauf, "erstellen", lambda cfg, heute, mit_ki, verspaetet: erstellt.append(verspaetet) or
                        {"datum": heute.isoformat(), "bericht": {}, "verspaetet": verspaetet})
    monkeypatch.setattr(ablauf, "verschicken", lambda tag: gesendet.append(tag["verspaetet"]) or [])
    monkeypatch.setattr(ablauf.time, "sleep", lambda s: geschlafen.append(s))
    return uhr, erstellt, gesendet, geschlafen


def berlin(h, m):
    from zoneinfo import ZoneInfo
    return dt.datetime(2026, 12, 12, h, m, tzinfo=ZoneInfo("Europe/Berlin"))


def test_zeitplan_zu_frueh_macht_nichts(zeitplan):
    uhr, erstellt, gesendet, _ = zeitplan
    uhr.t = berlin(5, 50)
    assert ablauf.zeitplan_lauf(config.einstellungen()) == 0
    assert erstellt == [] and gesendet == []


def test_zeitplan_wartet_bis_0730_und_sendet_nur_einmal(zeitplan):
    uhr, erstellt, gesendet, geschlafen = zeitplan
    uhr.t = berlin(6, 50)
    ablauf.zeitplan_lauf(config.einstellungen())
    assert gesendet == [False] and round(geschlafen[0]) == 40 * 60
    uhr.t = berlin(7, 50)  # zweiter Lauf am selben Tag
    ablauf.zeitplan_lauf(config.einstellungen())
    assert gesendet == [False] and len(erstellt) == 1


def test_zeitplan_spaet_ist_verspaetet(zeitplan):
    uhr, erstellt, gesendet, geschlafen = zeitplan
    uhr.t = berlin(9, 15)
    ablauf.zeitplan_lauf(config.einstellungen())
    assert erstellt == [True] and gesendet == [True] and geschlafen == []


def test_banken_ohne_cashflow_regeln():
    sig = signale.aktien_signale(aktie(sektor="Financial Services", cashflow_zu_gewinn=0.2, debt_to_equity=400), SCHWELLEN)
    assert sig == []


# ---------- Gedächtnis ----------
from marktbot import gedaechtnis  # noqa: E402


@pytest.fixture
def gedaechtnis_tmp(monkeypatch, tmp_path):
    monkeypatch.setattr(gedaechtnis, "GESEHEN", tmp_path / "gesehen.json")
    monkeypatch.setattr(gedaechtnis, "LAGEBILD", tmp_path / "lagebild.json")
    monkeypatch.setattr(gedaechtnis, "ARCHIV", tmp_path / "archiv")
    monkeypatch.setattr(gedaechtnis.config, "DATEN", tmp_path)
    return tmp_path


def meldung(i, titel):
    return {"id": i, "titel": titel, "quelle": "Q", "gruppe": "maerkte", "text": "", "link": "", "betrifft": []}


def test_nur_neue_meldungen_werden_gelesen(gedaechtnis_tmp):
    gestern = [meldung("a1", "Fed erhöht Zinsen"), meldung("b2", "Bitcoin fällt")]
    gedaechtnis.merken(gestern, dt.date(2026, 12, 11))
    heute = [meldung("a1", "Fed erhöht Zinsen"), meldung("zz", "Bitcoin fällt - Reuters"), meldung("c3", "Öl steigt")]
    neu, schon = gedaechtnis.nur_neue(heute, dt.date(2026, 12, 12))
    assert [m["id"] for m in neu] == ["c3"] and schon == 2


def test_gedaechtnis_vergisst_nach_zehn_tagen(gedaechtnis_tmp):
    gedaechtnis.merken([meldung("a1", "Alt")], dt.date(2026, 12, 1))
    gedaechtnis.merken([meldung("b2", "Neu")], dt.date(2026, 12, 12))
    neu, _ = gedaechtnis.nur_neue([meldung("a1", "Alt")], dt.date(2026, 12, 13))
    assert len(neu) == 1


def test_lagebild_raeumt_auf_und_archiviert(gedaechtnis_tmp):
    lb = {"grosswetterlage": "x", "profile": [], "lernnotizen": [],
          "themen": [{"name": "alt", "status": "erledigt", "letzte_aenderung": "2026-11-01"},
                     {"name": "laeuft", "status": "wächst", "letzte_aenderung": "2026-12-10"}],
          "termine": [{"datum": "2026-12-01", "was": "vorbei"}, {"datum": "2026-12-17", "was": "Fed"}]}
    gedaechtnis.lagebild_speichern(lb, dt.date(2026, 12, 12))
    neu = gedaechtnis.lagebild_laden()
    assert [t["name"] for t in neu["themen"]] == ["laeuft"] and len(neu["termine"]) == 1
    assert neu["stand"] == "2026-12-12" and (gedaechtnis_tmp / "archiv" / "2026-12-12.json").exists()


def test_lagebild_schema_streng_und_seite():
    s = ki._schema(ki.Lagebild)
    assert s["additionalProperties"] is False
    lb = {"stand": "2026-12-12", "grosswetterlage": "Lage <gut>", "profile": [{"wert": "Bitcoin", "trend": "fällt",
          "geschichte": "", "risiken": "", "chancen": ""}], "termine": [], "lernnotizen": [],
          "themen": [{"name": "Fed", "seit": "2026-11-01", "status": "wächst", "zusammenfassung": "", "bedeutung": "",
                      "beobachten": "", "betrifft": ["Zinsen"], "letzte_aenderung": "2026-12-12"}]}
    seite = bericht.lagebild_seite(lb)
    assert "Lage &lt;gut&gt;" in seite and "seit 2026-11-01" in seite


def test_zweiter_lauf_am_selben_tag_sieht_alles(gedaechtnis_tmp):
    gedaechtnis.merken([meldung("a1", "Fed")], dt.date(2026, 12, 12))
    neu, schon = gedaechtnis.nur_neue([meldung("a1", "Fed")], dt.date(2026, 12, 12))
    assert len(neu) == 1 and schon == 0


def test_erster_satz_respektiert_abkuerzungen():
    assert bericht.erster_satz("Apple setzte 109,4 Mrd. Dollar um. Das ist viel.") == "Apple setzte 109,4 Mrd. Dollar um."
    assert bericht.erster_satz("Am 09.12. stieg der Zins. Dann fiel er.") == "Am 09.12. stieg der Zins."
    assert bericht.erster_satz("Nur ein Satz ohne Punkt") == "Nur ein Satz ohne Punkt"
