"""Tests ohne Internet und ohne KI: Regeln, Rückfall-Bericht, HTML, Zeitplan."""
import datetime as dt
import json
import types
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

    def schlafen(s):
        geschlafen.append(s)
        uhr.t += dt.timedelta(seconds=s)

    monkeypatch.setattr(ablauf.time, "sleep", schlafen)
    return uhr, erstellt, gesendet, geschlafen


def berlin(h, m):
    from zoneinfo import ZoneInfo
    return dt.datetime(2026, 12, 12, h, m, tzinfo=ZoneInfo("Europe/Berlin"))


def test_zeitplan_zu_frueh_macht_nichts(zeitplan):
    uhr, erstellt, gesendet, _ = zeitplan
    uhr.t = berlin(2, 30)
    assert ablauf.zeitplan_lauf(config.einstellungen()) == 0
    assert erstellt == [] and gesendet == []


def test_zeitplan_wartet_bis_0730_und_sendet_nur_einmal(zeitplan):
    uhr, erstellt, gesendet, geschlafen = zeitplan
    uhr.t = berlin(6, 50)
    ablauf.zeitplan_lauf(config.einstellungen())
    assert gesendet == [False] and round(sum(geschlafen)) == 40 * 60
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
    monkeypatch.setattr(gedaechtnis, "AUSWIRKUNGEN", tmp_path / "auswirkungen.json")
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


# ---------- Tiefe und Zusammenhänge ----------
def test_schema_hat_neue_felder():
    s = json.dumps(ki._schema(ki.Bericht))
    for feld in ("warum", "verbunden_mit"):
        assert f'"{feld}"' in s


def test_reserve_modell_bei_abbruch(monkeypatch):
    aufrufe = []

    def falsch_aufruf(client, modell, system, inhalt, model, denktiefe, max_tokens, kosten, schritt):
        aufrufe.append(modell)
        if len(aufrufe) == 1:
            raise ki.KiFehler("Bericht: Antwort zu lang abgeschnitten")
        return ki.Bericht.model_validate(ki.regel_bericht({"datum": "2026-12-13", "maerkte": {}, "krypto": {}, "signale": []}))

    monkeypatch.setattr(ki, "_aufruf", falsch_aufruf)
    monkeypatch.setattr(ki, "vorsortieren", lambda *a, **k: ([], []))
    monkeypatch.setattr(ki.anthropic, "Anthropic", lambda: None)
    cfg = {"anbieter": "claude", "modell_bericht": "claude-sonnet-5-5", "modell_reserve": "claude-haiku-5-5"}
    b, _, fehler = ki.bericht_erstellen({"datum": "2026-12-13"}, cfg, "", [])
    assert aufrufe == ["claude-sonnet-5-5", "claude-haiku-5-5"]
    assert "zusammenhaenge" not in b and any("Reserve" in f for f in fehler)


# ---------- Finanz-ABC ----------
from marktbot import glossar  # noqa: E402


def test_glossar_mindestens_40():
    assert len(glossar.BEGRIFFE) >= 40
    for name, b in glossar.BEGRIFFE.items():
        assert b["muster"] and b["kurz"] and b["warum_wichtig"], name


def test_glossar_markiert_einmal():
    html_text = glossar.markieren("Der Leitzins steigt. Ein höherer Leitzins bremst.", set())
    assert html_text.count('class="begriff"') == 1


def test_glossar_nicht_in_links():
    html_text = glossar.markieren('<a href="x">Leitzins</a> und Inflation', set())
    assert '<a href="x">Leitzins</a>' in html_text and html_text.count('class="begriff"') == 1


def test_glossar_wortgrenzen():
    # "Gewinner" ist nicht "Gewinn"; "Fed" nicht in "Federer"
    assert 'class="begriff"' not in glossar.markieren("Die Gewinner des Tages, Roger Federer", set())


# ---------- Webseite: Warum, Zusammenhänge, Grundlagen ----------
def tag_mit_tiefe():
    tag = beispiel_tag()
    b = tag["bericht"]
    b["risiken"] = [
        {"titel": "Fed erhöht Zinsen", "einfach": "Der Leitzins stieg.", "details": "d", "staerke": "hoch",
         "warum": "Höhere Zinsen machen Kredite teurer.", "dagegen": "", "verbunden_mit": ["Bitcoin unter Druck", "Gibt es nicht"],
         "betrifft": [], "quellen": []},
        {"titel": "Bitcoin unter Druck", "einfach": "Bitcoin fiel.", "details": "d", "staerke": "mittel",
         "dagegen": "", "betrifft": [], "quellen": []},  # alte Form ohne warum/verbunden_mit
    ]
    b["zusammenhaenge"] = [{"titel": "Vom Öl zum Bitcoin", "schritte": ["Ölpreis steigt", "Inflation bleibt hoch", "Bitcoin fällt"],
                            "bedeutung": "Alles hängt am Zins."}]
    return tag


def test_webseite_zeigt_warum_und_ketten():
    seite = bericht.webseite(tag_mit_tiefe())
    assert "Warum ist das so?" in seite and "Kredite teurer" in seite
    assert 'class="kette"' in seite and "Inflation bleibt hoch" in seite
    assert 'href="#p-bitcoin-unter-druck"' in seite and 'id="p-bitcoin-unter-druck"' in seite
    assert "Gibt es nicht" not in seite
    assert 'class="begriff"' in seite and "grundlagen.html" in seite


def test_alte_tagesdatei_ohne_neue_felder():
    tag = beispiel_tag()
    tag["bericht"].pop("zusammenhaenge", None)
    seite = bericht.webseite(tag)
    assert "Wie alles zusammenhängt" not in seite


def test_mail_hat_warum_und_kette():
    m = bericht.mail(tag_mit_tiefe(), "https://beispiel.de/")
    assert "Warum:" not in m and "Ölpreis steigt → Inflation bleibt hoch → Bitcoin fällt" in m  # alte Tage: Ketten


def test_grundlagen_seite():
    seite = bericht.grundlagen_seite()
    assert "Leitzins" in seite and "Free Cashflow" in seite and 'id="g-' in seite


def test_zeitplan_frueher_start_wartet(zeitplan):
    uhr, erstellt, gesendet, geschlafen = zeitplan
    uhr.t = berlin(3, 10)
    ablauf.zeitplan_lauf(config.einstellungen())
    # erst bis 07:00 warten, dann mit frischen Nachrichten erstellen, dann bis 07:30 warten und senden
    assert erstellt == [False] and gesendet == [False]
    assert [round(x / 60) for x in geschlafen] == [3 * 60 + 50, 30]


def test_workflow_laedt_neuesten_stand():
    """Ein wartender Ersatzlauf muss sehen, dass die Mail schon raus ist (sonst kommen zwei Mails)."""
    wf = (Path(__file__).parent.parent / ".github/workflows/taeglich.yml").read_text(encoding="utf-8")
    nach_checkout = wf.split("uses: actions/checkout@v4", 1)[1].split("- uses:", 1)[0]
    assert "ref: ${{ github.ref_name }}" in nach_checkout


def test_kosten_rechnung():
    from marktbot import kosten
    assert kosten.usd("claude-sonnet-5-5", 60_000, 24_000) == 0.36
    assert kosten.usd("claude-haiku-5-5", 100_000, 40_000) == 0.03


def test_mail_ohne_anhang_mit_link_und_kopfzeilen(monkeypatch):
    from marktbot import mail as mailmod
    gesendet = []

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, **k): pass
        def login(self, u, p): pass
        def send_message(self, msg): gesendet.append(msg); return {}

    for k, v in {"SMTP_HOST": "smtp.test", "SMTP_PORT": "587", "SMTP_USER": "bot@gmail.com", "SMTP_PASSWORT": "x",
                 "MAIL_EMPFAENGER": "a@test.de, b@verdi.de"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("SITE_URL", raising=False)
    monkeypatch.setattr(mailmod.smtplib, "SMTP", FakeSMTP)
    assert ablauf.verschicken(beispiel_tag()) == []
    assert [m["To"] for m in gesendet] == ["a@test.de", "b@verdi.de"]
    for m in gesendet:
        assert m["Date"] and not m["Message-ID"]  # Kennung setzt Gmail selbst (weniger Spam-Verdacht)
        assert not any(t.get_filename() for t in m.iter_attachments())
        assert "github.io/markt-bot/berichte/2026-12-12.html" in m.get_body(("html",)).get_content()



# ---------- "Was das auslöst": Folgen der Neuigkeiten ----------
def auswirkung(titel="Iran-Israel: Straße von Hormus in Gefahr", status="neu", aenderung=""):
    return {"titel": titel, "status": status, "ausloeser": "Iran greift Israel an",
            "was_sich_geaendert_hat": aenderung,
            "kette": "Durch die Straße von Hormus fährt etwa ein Fünftel des Öls. Ist sie zu, steigt der Ölpreis.",
            "alltag": "Sprit und Heizöl werden in Deutschland teurer.",
            "geldanlage": "Ölkonzerne profitieren eher, Bitcoin und Tech geraten unter Druck.",
            "beobachten": "Brent über 90 $.", "wahrscheinlichkeit": "möglich"}


def test_auswirkungen_schema_streng():
    s = ki._schema(ki.Auswirkungen)
    assert s["additionalProperties"] is False and "Auswirkung" in s["$defs"]


def test_mail_beginnt_mit_neu_und_zeigt_auswirkungen():
    tag = beispiel_tag()
    tag["bericht"]["neu_seit_gestern"] = ["Iran greift Israel an."]
    tag["auswirkungen"] = [auswirkung()]
    m = bericht.mail(tag, "https://beispiel.de/")
    assert "Das Wichtigste" not in m and "Neu seit gestern" in m
    assert m.index("Neu seit gestern") < m.index("Was das auslöst") < m.index("Die Zahlen")
    assert "Sprit und Heizöl" in m and "Ölkonzerne profitieren" in m and "Brent über 90" in m
    t = bericht.mail_text(tag, None)
    assert "WAS DAS AUSLÖST" in t and "Alltag: Sprit" in t


def test_mail_ohne_neues_zeigt_das_wichtigste_und_ruhigen_tag():
    tag = beispiel_tag()
    tag["auswirkungen"] = []
    m = bericht.mail(tag, None)
    assert "Das Wichtigste" in m and "nichts, was neue Folgen auslöst" in m


def test_webseite_zeigt_fortgeschriebene_auswirkung():
    tag = beispiel_tag()
    tag["auswirkungen"] = [{**auswirkung(status="fortgeschrieben", aenderung="Tanker fahren wieder."), "seit": "2026-12-10"}]
    seite = bericht.webseite(tag)
    assert "Was das auslöst" in seite and "Tanker fahren wieder." in seite and "seit 10.12." in seite


def test_auswirkungen_gedaechtnis_behaelt_startdatum(gedaechtnis_tmp):
    import datetime as dt
    tag1, tag2 = dt.date(2026, 12, 10), dt.date(2026, 12, 12)
    gedaechtnis.auswirkungen_speichern([auswirkung()], tag1)
    alt = gedaechtnis.auswirkungen_laden(tag2)
    assert alt[0]["seit"] == "2026-12-10"
    neu = gedaechtnis.auswirkungen_speichern([auswirkung(status="fortgeschrieben", aenderung="x")], tag2)
    assert neu[0]["seit"] == "2026-12-10" and neu[0]["zuletzt"] == "2026-12-12"
    assert gedaechtnis.auswirkungen_laden(dt.date(2026, 12, 30)) == []  # nach 14 Tagen vergessen


# ---------- Kostenlos über FreeLLMAPI ----------
class _FakeAntwort:
    def __init__(self, inhalt, ende="stop", modell="google/gemini-3.8-flash"):
        self.headers = {"x-routed-via": modell}
        self._inhalt, self._ende = inhalt, ende

    def parse(self):
        from types import SimpleNamespace as N
        return N(choices=[N(message=N(content=self._inhalt), finish_reason=self._ende)],
                 usage=N(prompt_tokens=1000, completion_tokens=200))


class _FakeOpenAI:
    def __init__(self, antworten):
        from types import SimpleNamespace as N
        self.antworten, self.aufrufe = list(antworten), []
        rr = N(create=self._create)
        self.chat = N(completions=N(with_raw_response=rr))

    def _create(self, **kw):
        self.aufrufe.append(kw)
        return self.antworten.pop(0)


def _frei(antworten):
    return ki.FreiKI(_FakeOpenAI(antworten), klug="auto:smart", schnell="auto:fast")


GUELTIG = '{"punkte": []}'


def test_frei_liest_json_in_zaeunen_und_notiert_modell():
    c, kosten = _frei([_FakeAntwort("Hier ist es:\n```json\n" + GUELTIG + "\n```")]), []
    r = ki._aufruf(c, "egal", "sys", "inhalt", ki.Auswirkungen, "medium", 8000, kosten, "Auswirkungen")
    assert r.punkte == []
    assert kosten[0]["modell"] == "frei:google/gemini-3.8-flash" and kosten[0]["kosten_usd"] == 0
    assert c.openai.aufrufe[0]["model"] == "auto:smart"
    assert c.openai.aufrufe[0]["response_format"]["type"] == "json_schema"


def test_frei_wiederholt_bei_kaputtem_json():
    c = _frei([_FakeAntwort("leider kein json"), _FakeAntwort(GUELTIG)])
    r = ki._aufruf(c, "egal", "sys", "inhalt", ki.Auswirkungen, "medium", 8000, [], "Auswirkungen")
    assert r.punkte == [] and len(c.openai.aufrufe) == 2


def test_frei_abgeschnitten_ist_fehler():
    c = _frei([_FakeAntwort('{"punkte": [', ende="length"), _FakeAntwort('{"punkte": [', ende="length")])
    with pytest.raises(ki.KiFehler):
        ki._aufruf(c, "egal", "sys", "inhalt", ki.Auswirkungen, "medium", 8000, [], "Bericht")


def test_frei_vorsortierung_nimmt_schnelles_modell():
    c = _frei([_FakeAntwort('{"meldungen": []}')])
    ki._aufruf(c, "egal", "sys", "inhalt", ki.Vorsortierung, "low", 8000, [], "Vorsortierung 1")
    assert c.openai.aufrufe[0]["model"] == "auto:fast"


def test_ki_verfuegbar_frei_und_claude(monkeypatch):
    for k in ("FREI_BASIS_URL", "FREI_SCHLUESSEL", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    ok, grund = ki.verfuegbar({"anbieter": "frei"})
    assert not ok and "FREI_" in grund
    monkeypatch.setenv("FREI_BASIS_URL", "http://127.0.0.1:3001/v1")
    monkeypatch.setenv("FREI_SCHLUESSEL", "x")
    assert ki.verfuegbar({"anbieter": "frei"})[0]
    assert not ki.verfuegbar({"anbieter": "claude"})[0]
    assert isinstance(ki.neuer_client({"anbieter": "frei"}), ki.FreiKI)


def test_workflow_feste_version_und_maskiert():
    wf = (Path(__file__).parent.parent / ".github" / "workflows" / "taeglich.yml").read_text(encoding="utf-8")
    assert "freellmapi:v0.16.72" in wf and "freellmapi:latest" not in wf
    assert "::add-mask::" in wf and "FREI_SCHLUESSEL" in wf and "docker rm -f freellmapi" in wf
    assert "modus" in wf and "test" in wf


# ---------- Claude über das Abo (Claude Code) ----------
class _FakeLauf:
    def __init__(self, antwort=None, rc=0, fehler=None):
        self.stdout = json.dumps(antwort) if isinstance(antwort, dict) else (antwort or "")
        self.rc, self.fehler, self.befehl, self.kw = rc, fehler, None, None

    def __call__(self, befehl, **kw):
        self.befehl, self.kw = befehl, kw
        if self.fehler:
            raise self.fehler
        return types.SimpleNamespace(stdout=self.stdout, stderr="", returncode=self.rc)


ABO = {"schreiber": "claude-abo", "abo_modell": "sonnet"}


def test_abo_liest_structured_output(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "geheim")
    lauf = _FakeLauf({"is_error": False, "result": "", "structured_output": {"punkte": []},
                      "usage": {"input_tokens": 10, "cache_read_input_tokens": 5, "output_tokens": 7}})
    kosten = []
    r = ki._aufruf_abo(ABO, "SYS", "INHALT", ki.Auswirkungen, "Auswirkungen", kosten, ausfuehren=lauf)
    assert r.punkte == []
    assert kosten == [{"schritt": "Auswirkungen", "modell": "abo:sonnet", "eingabe_tokens": 15,
                       "ausgabe_tokens": 7, "kosten_usd": 0.0}]
    b = lauf.befehl
    assert "--json-schema" in b and b[b.index("--tools") + 1] == "" and b[b.index("--system-prompt") + 1].startswith("SYS")
    assert b[b.index("--model") + 1] == "sonnet" and "--bare" not in b
    assert lauf.kw["input"] == "INHALT"
    assert "ANTHROPIC_API_KEY" not in lauf.kw["env"]  # Abo statt Guthaben


def test_abo_fehler_faellt_auf_frei_zurueck(monkeypatch):
    monkeypatch.setattr(ki, "abo_verfuegbar", lambda cfg: True)
    monkeypatch.setattr(ki.subprocess, "run", _FakeLauf({"is_error": True, "result": "usage limit reached"}, rc=1))
    fehler = []
    r = ki._schreiben(ABO, "S", "I", ki.Auswirkungen, "Auswirkungen", [], fehler, lambda: "FREI")
    assert r == "FREI" and "usage limit" in fehler[0]


def test_abo_timeout_und_kaputtes_format_fallen_zurueck(monkeypatch):
    monkeypatch.setattr(ki, "abo_verfuegbar", lambda cfg: True)
    monkeypatch.setattr(ki.subprocess, "run", _FakeLauf(fehler=ki.subprocess.TimeoutExpired("claude", 900)))
    assert ki._schreiben(ABO, "S", "I", ki.Auswirkungen, "A", [], [], lambda: "FREI") == "FREI"
    monkeypatch.setattr(ki.subprocess, "run", _FakeLauf({"is_error": False, "structured_output": {"falsch": 1}}))
    assert ki._schreiben(ABO, "S", "I", ki.Auswirkungen, "A", [], None, lambda: "FREI") == "FREI"


def test_abo_nicht_verfuegbar_ohne_token_oder_programm(monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    monkeypatch.setattr(ki.shutil, "which", lambda n: "/usr/bin/claude")
    assert not ki.abo_verfuegbar(ABO)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "x")
    assert ki.abo_verfuegbar(ABO)
    assert not ki.abo_verfuegbar({"schreiber": "frei"})
    monkeypatch.setattr(ki.shutil, "which", lambda n: None)
    assert not ki.abo_verfuegbar(ABO)
    aufrufe = []
    monkeypatch.setattr(ki.subprocess, "run", lambda *a, **k: aufrufe.append(1))
    assert ki._schreiben(ABO, "S", "I", ki.Auswirkungen, "A", [], [], lambda: "FREI") == "FREI" and not aufrufe


def test_workflow_installiert_claude_code_mit_abo_token():
    wf = (Path(__file__).parent.parent / ".github/workflows/taeglich.yml").read_text(encoding="utf-8")
    assert "@anthropic-ai/claude-code@2.1.346" in wf
    assert "CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}" in wf
    assert "secrets.ANTHROPIC_API_KEY" not in wf  # sonst nähme Claude Code das Guthaben statt des Abos
