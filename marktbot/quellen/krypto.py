"""Krypto über CoinGecko (kostenlos, ohne Schlüssel) und den Fear-&-Greed-Index."""
from __future__ import annotations

import requests

from .kurse import mit_wiederholung, sauber


def _json(url: str, **params):
    def holen():
        r = requests.get(url, params=params, timeout=30)
        r.raise_for_status()
        return r.json()
    return mit_wiederholung(holen, versuche=2, pause=10)


def krypto(ids: list[str]) -> tuple[dict, list[str]]:
    out: dict = {"coins": [], "bitcoin_dominanz_pct": None, "gesamt_marktkap_24h_pct": None, "angst_gier": None}
    fehler: list[str] = []
    try:
        daten = _json(
            "https://api.coingecko.com/api/v3/coins/markets",
            vs_currency="eur", ids=",".join(ids), price_change_percentage="24h,7d,30d",
        )
        out["coins"] = [
            {
                "id": c.get("id"),
                "name": c.get("name"),
                "symbol": (c.get("symbol") or "").upper(),
                "preis_eur": sauber(c.get("current_price")),
                "marktkapitalisierung_eur": sauber(c.get("market_cap")),
                "aenderung_24h_pct": sauber(c.get("price_change_percentage_24h_in_currency")),
                "aenderung_7d_pct": sauber(c.get("price_change_percentage_7d_in_currency")),
                "aenderung_30d_pct": sauber(c.get("price_change_percentage_30d_in_currency")),
                "abstand_allzeithoch_pct": sauber(c.get("ath_change_percentage")),
                "allzeithoch_eur": sauber(c.get("ath")),
            }
            for c in daten
        ]
    except Exception as e:  # noqa: BLE001
        fehler.append(f"CoinGecko-Kurse: {e}")

    try:
        g = _json("https://api.coingecko.com/api/v3/global")["data"]
        out["bitcoin_dominanz_pct"] = sauber(round(g["market_cap_percentage"]["btc"], 1))
        out["gesamt_marktkap_24h_pct"] = sauber(round(g.get("market_cap_change_percentage_24h_usd") or 0, 2))
    except Exception as e:  # noqa: BLE001
        fehler.append(f"CoinGecko-Gesamtmarkt: {e}")

    try:
        werte = _json("https://api.alternative.me/fng/", limit=8)["data"]
        out["angst_gier"] = {
            "wert": int(werte[0]["value"]),
            "stimmung": werte[0]["value_classification"],
            "vor_7_tagen": int(werte[7]["value"]) if len(werte) > 7 else None,
        }
    except Exception as e:  # noqa: BLE001
        fehler.append(f"Fear & Greed Index: {e}")
    return out, fehler
