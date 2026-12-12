"""Kurse und Kennzahlen über Yahoo Finance (yfinance, kostenlos, inoffiziell)."""
from __future__ import annotations

import datetime as dt
import logging
import math
import time

import pandas as pd
import yfinance as yf

log = logging.getLogger(__name__)


def sauber(x):
    """NaN/inf -> None, numpy-Zahlen -> float. Fehlende Werte bleiben None (nie schätzen)."""
    if x is None:
        return None
    if isinstance(x, (str, bool)):
        return x
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def mit_wiederholung(fn, versuche: int = 2, pause: float = 5.0):
    """Höchstens `versuche` Anläufe mit kurzer Pause, nie endlos."""
    for i in range(versuche):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - Quelle soll den Lauf nie stoppen
            if i == versuche - 1:
                raise
            log.warning("Neuer Versuch in %.0fs nach Fehler: %s", pause, e)
            time.sleep(pause)


def kurshistorie(symbole: list[str]) -> dict[str, pd.DataFrame]:
    """Ein Jahr Tageskurse für viele Symbole in einem Abruf."""
    if not symbole:
        return {}
    df = mit_wiederholung(lambda: yf.download(
        symbole, period="1y", interval="1d", progress=False,
        auto_adjust=True, group_by="ticker", threads=True,
    ))
    out: dict[str, pd.DataFrame] = {}
    for s in symbole:
        try:
            if isinstance(df.columns, pd.MultiIndex):
                if s not in df.columns.get_level_values(0):
                    continue
                sub = df[s]
            else:
                sub = df
            sub = sub.dropna(subset=["Close"])
            if len(sub):
                out[s] = sub
        except Exception as e:  # noqa: BLE001
            log.warning("Kurse %s nicht lesbar: %s", s, e)
    return out


def nur_abgeschlossene_tage(h: pd.DataFrame, heute: dt.date | None = None) -> pd.DataFrame:
    """Entfernt den laufenden Tag, damit Volumen und Tagesänderung auf ganzen Tagen beruhen."""
    heute = heute or dt.datetime.now(dt.timezone.utc).date()
    if len(h) and pd.Timestamp(h.index[-1]).date() >= heute:
        return h.iloc[:-1]
    return h


def kurssignale(h: pd.DataFrame) -> dict:
    """RSI, Abstand zum 52-Wochen-Hoch, Volumen und Performance aus Tageskursen."""
    if h is None or len(h) < 30:
        return {}
    c = h["Close"].astype(float)
    v = h["Volume"].astype(float) if "Volume" in h else None

    delta = c.diff()
    gewinn = delta.clip(lower=0).rolling(14).mean().iloc[-1]
    verlust = (-delta.clip(upper=0)).rolling(14).mean().iloc[-1]
    rsi = 100.0 if not verlust else 100 - 100 / (1 + gewinn / verlust)

    def perf(n: int):
        return (c.iloc[-1] / c.iloc[-1 - n] - 1) * 100 if len(c) > n else None

    vol_ratio = None
    if v is not None and len(v) > 51:
        schnitt = v.iloc[-51:-1].mean()
        if schnitt and schnitt > 0:
            vol_ratio = v.iloc[-1] / schnitt

    return {
        "kurs": sauber(round(c.iloc[-1], 4)),
        "stand": str(pd.Timestamp(c.index[-1]).date()),
        "tag_pct": sauber(round(perf(1), 2)) if perf(1) is not None else None,
        "woche_pct": sauber(round(perf(5), 1)) if perf(5) is not None else None,
        "monat_pct": sauber(round(perf(21), 1)) if perf(21) is not None else None,
        "quartal_pct": sauber(round(perf(63), 1)) if perf(63) is not None else None,
        "jahr_pct": sauber(round((c.iloc[-1] / c.iloc[0] - 1) * 100, 1)),
        "rsi14": sauber(round(rsi, 1)),
        "abstand_52w_hoch_pct": sauber(round((c.iloc[-1] / c.max() - 1) * 100, 1)),
        "volumen_vs_50t": sauber(round(vol_ratio, 2)) if vol_ratio is not None else None,
    }


def fundamentaldaten(ticker: str) -> dict:
    """Bilanz- und Bewertungskennzahlen. Fehlt ein Feld, bleibt es None."""
    info = mit_wiederholung(lambda: yf.Ticker(ticker).info or {})
    g = lambda k: sauber(info.get(k))  # noqa: E731
    gewinn, ocf = g("netIncomeToCommon"), g("operatingCashflow")
    return {
        "name": info.get("shortName") or info.get("longName"),
        "waehrung": info.get("currency"),
        "sektor": info.get("sector"),
        "marktkapitalisierung": g("marketCap"),
        "kgv": g("trailingPE"),
        "kgv_erwartet": g("forwardPE"),
        "umsatzwachstum": g("revenueGrowth"),
        "gewinnwachstum": g("earningsGrowth"),
        "bruttomarge": g("grossMargins"),
        "operative_marge": g("operatingMargins"),
        "nettomarge": g("profitMargins"),
        "nettogewinn": gewinn,
        "operativer_cashflow": ocf,
        "cashflow_zu_gewinn": round(ocf / gewinn, 2) if ocf is not None and gewinn and gewinn > 0 else None,
        "free_cashflow": g("freeCashflow"),
        "schulden": g("totalDebt"),
        "cash": g("totalCash"),
        "debt_to_equity": g("debtToEquity"),
        "insider_anteil": g("heldPercentInsiders"),
        "analysten_kursziel": g("targetMeanPrice"),
    }


def maerkte_und_aktien(maerkte: dict[str, str], tickers: list[str]) -> tuple[dict, list[dict], dict, list[str]]:
    """Gibt (Märkte, Aktien, BTC-Kurssignale, Fehler) zurück."""
    fehler: list[str] = []
    symbole = list(maerkte.values()) + tickers + ["BTC-USD"]
    try:
        hist = kurshistorie(symbole)
    except Exception as e:  # noqa: BLE001
        fehler.append(f"Yahoo-Kurse nicht abrufbar: {e}")
        hist = {}

    markt_out = {}
    for name, sym in maerkte.items():
        h = hist.get(sym)
        markt_out[name] = {"symbol": sym, **kurssignale(nur_abgeschlossene_tage(h))} if h is not None else None
        if h is None:
            fehler.append(f"Markt {name} ({sym}): keine Kurse")

    aktien = []
    for t in tickers:
        eintrag: dict = {"ticker": t}
        h = hist.get(t)
        if h is not None:
            eintrag.update(kurssignale(nur_abgeschlossene_tage(h)))
        else:
            fehler.append(f"Aktie {t}: keine Kurse")
        try:
            eintrag.update(fundamentaldaten(t))
        except Exception as e:  # noqa: BLE001
            fehler.append(f"Aktie {t}: Kennzahlen fehlen ({e})")
        aktien.append(eintrag)

    btc_h = hist.get("BTC-USD")
    btc = kurssignale(nur_abgeschlossene_tage(btc_h)) if btc_h is not None else {}
    if btc:
        btc["waehrung"] = "USD"  # Yahoo BTC-USD; der Euro-Preis steht unter krypto.coins
    if not btc:
        fehler.append("Bitcoin-Kursverlauf (Yahoo) fehlt")
    return markt_out, aktien, btc, fehler
