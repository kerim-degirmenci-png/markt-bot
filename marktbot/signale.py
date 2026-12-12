"""Regelbasierte Risiken und Chancen nach criteria.md.

Diese Regeln laufen immer, auch wenn die KI ausfällt. Die Schwellen stehen in einstellungen.toml.
"""
from __future__ import annotations


def _s(art, bereich, titel, text, staerke="mittel", dagegen=""):
    return {"art": art, "bereich": bereich, "titel": titel, "text": text, "staerke": staerke, "dagegen": dagegen}


def _z(x, stellen=1):
    """Deutsche Zahl: 1234.5 -> 1.234,5"""
    return f"{x:,.{stellen}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _pct(x, stellen=1):
    return (("+" if x > 0 else "") + _z(x, stellen) + " %") if x is not None else "–"


def aktien_signale(a: dict, s: dict) -> list[dict]:
    out = []
    t = a.get("ticker")
    name = a.get("name") or t
    bereich = f"{name} ({t})"
    rsi, abstand, vol = a.get("rsi14"), a.get("abstand_52w_hoch_pct"), a.get("volumen_vs_50t")
    cfg, de, fcf, gewinn = a.get("cashflow_zu_gewinn"), a.get("debt_to_equity"), a.get("free_cashflow"), a.get("nettogewinn")
    spike = vol is not None and vol >= s["volumen_spike"]
    # Banken und Versicherer: Cashflow- und Schuldenkennzahlen sind dort nicht aussagekräftig
    if a.get("sektor") == "Financial Services":
        cfg = de = fcf = None

    # --- Warnsignale ---
    if cfg is not None and cfg < s["cashflow_zu_gewinn_min"]:
        out.append(_s("risiko", bereich, "Gewinn nicht durch Cash gedeckt",
                      f"Operativer Cashflow ist nur das {_z(cfg, 2)}-fache des Gewinns."))
    if de is not None and de > s["debt_to_equity_max"]:
        out.append(_s("risiko", bereich, "Hohe Verschuldung", f"Schulden zu Eigenkapital {de:.0f} %."))
    if fcf is not None and fcf < 0 and gewinn and gewinn > 0:
        out.append(_s("risiko", bereich, "Negativer Free Cashflow trotz Gewinn",
                      "Das Unternehmen weist Gewinn aus, verbrennt aber Geld.", "hoch"))
    if rsi is not None and rsi > s["rsi_ueberkauft"]:
        out.append(_s("risiko", bereich, "Überkauft", f"RSI {rsi:.0f}: Der Kurs ist schnell gestiegen, Rücksetzer werden wahrscheinlicher.",
                      "niedrig"))

    # --- Chancen (mindestens zwei Signale zusammen) ---
    if abstand is not None and abstand <= -s["ruecksetzer_pct"] and fcf and fcf > 0 and cfg is not None and cfg >= 1:
        out.append(_s("chance", bereich, "Qualität im Ausverkauf",
                      f"{_pct(abstand)} unter dem 52-Wochen-Hoch, aber positiver Free Cashflow und Gewinn voll durch Cash gedeckt.",
                      "hoch", "Ein großer Rücksetzer hat oft einen Grund. Nachrichtenlage prüfen."))
    if rsi is not None and rsi < s["rsi_ueberverkauft"] and de is not None and de < s["debt_to_equity_solide"]:
        out.append(_s("chance", bereich, "Überverkauft mit solider Bilanz",
                      f"RSI {rsi:.0f} bei niedriger Verschuldung ({de:.0f} %).",
                      "mittel", "Fallende Kurse können weiter fallen; RSI allein ist kein Kaufsignal."))
    if abstand is not None and abstand >= -s["nahe_hoch_pct"] and spike:
        marge = a.get("operative_marge")
        out.append(_s("chance", bereich, "Ausbruch mit hohem Volumen",
                      f"Kurs nahe 52-Wochen-Hoch, Volumen {_z(vol)}-fach."
                      + (f" Operative Marge {marge * 100:.0f} %." if marge is not None else ""),
                      "mittel", "Ausbrüche scheitern häufig; auf Bestätigung in den nächsten Tagen achten."))
    return out


def krypto_signale(krypto: dict, btc: dict, s: dict) -> list[dict]:
    out = []
    ag = krypto.get("angst_gier") or {}
    wert = ag.get("wert")
    if wert is not None and wert > s["angst_gier_hoch"]:
        out.append(_s("risiko", "Bitcoin", "Extreme Gier im Kryptomarkt",
                      f"Fear & Greed bei {wert}. Hohe Euphorie ging oft Rücksetzern voraus.", "mittel"))
    if wert is not None and wert < s["angst_gier_tief"]:
        out.append(_s("chance", "Bitcoin", "Extreme Angst im Kryptomarkt",
                      f"Fear & Greed bei {wert}. Extreme Angst war historisch oft eine Kaufgelegenheit.",
                      "mittel", "Nie allein ein Grund: Angst kann wochenlang anhalten."))
    rsi, vol = btc.get("rsi14"), btc.get("volumen_vs_50t")
    spike = vol is not None and vol >= s["volumen_spike"]
    if rsi is not None and rsi > s["rsi_btc_warnung"] and spike:
        out.append(_s("risiko", "Bitcoin", "Überhitzung mit Volumen-Spike",
                      f"RSI {rsi:.0f} und Volumen {_z(vol)}-fach des Schnitts.", "hoch"))
    btc_coin = next((c for c in krypto.get("coins", []) if c.get("id") == "bitcoin"), {})
    w7 = btc_coin.get("aenderung_7d_pct")
    if w7 is not None and w7 < s["btc_absturz_7t_pct"]:
        out.append(_s("risiko", "Bitcoin", "Scharfer Kursrückgang",
                      f"Bitcoin {_pct(w7)} in 7 Tagen" + (" bei steigendem Volumen." if spike else "."),
                      "hoch" if spike else "mittel"))
    if rsi is not None and rsi < s["rsi_ueberverkauft"]:
        out.append(_s("chance", "Bitcoin", "Bitcoin überverkauft",
                      f"RSI {rsi:.0f}.", "niedrig", "Überverkauft heißt nicht, dass der Boden erreicht ist."))
    return out


def markt_signale(maerkte: dict, s: dict) -> list[dict]:
    out = []
    vix = next((v for k, v in maerkte.items() if v and v.get("symbol") == "^VIX"), None)
    if vix and vix.get("kurs") is not None:
        if vix["kurs"] > s["vix_hoch"]:
            out.append(_s("risiko", "Aktienmarkt", "Hohe Nervosität (VIX)",
                          f"Der Angstbarometer VIX steht bei {_z(vix['kurs'])}.", "hoch"))
        if vix.get("tag_pct") is not None and vix["tag_pct"] > s["vix_sprung_pct"]:
            out.append(_s("risiko", "Aktienmarkt", "VIX springt nach oben",
                          f"VIX {_pct(vix['tag_pct'])} an einem Tag.", "mittel"))
    return out


def sec_signale(meldungen: list[dict]) -> list[dict]:
    return [
        _s("risiko", m["ticker"], f"Pflichtmeldung mit Warnsignal ({m['formular']})", ", ".join(m["punkte"]), "hoch")
        for m in meldungen if m.get("warnsignal")
    ]


def alle_signale(daten: dict, schwellen: dict) -> list[dict]:
    out = []
    out += krypto_signale(daten.get("krypto", {}), daten.get("bitcoin_kurse", {}), schwellen)
    out += markt_signale(daten.get("maerkte", {}), schwellen)
    for a in daten.get("aktien", []):
        out += aktien_signale(a, schwellen)
    out += sec_signale(daten.get("sec_meldungen", []))
    rang = {"hoch": 0, "mittel": 1, "niedrig": 2}
    out.sort(key=lambda x: rang.get(x["staerke"], 3))
    return out
