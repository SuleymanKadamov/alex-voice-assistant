"""ALEX — Döviz kuru / para birimi çevirme (gerçek, güncel kurla).

convert_currency(amount, from_currency, to_currency): tarayıcı açmadan, doğrudan
ücretsiz bir kur servisinden güncel kuru çeker ve hesaplar.
Örn: 24 USD -> UZS (Özbek somu).
"""
from __future__ import annotations

from core.tool_outcome import outcome_failure, outcome_success

# Türkçe/konuşma dili adları -> ISO 4217 kodu
_ALIASES = {
    "dolar": "USD", "dollar": "USD", "usd": "USD", "amerikan dolari": "USD", "$": "USD",
    "som": "UZS", "sum": "UZS", "uzs": "UZS", "ozbek": "UZS", "özbek": "UZS",
    "ozbek somu": "UZS", "özbek somu": "UZS", "soum": "UZS",
    "euro": "EUR", "avro": "EUR", "eur": "EUR", "€": "EUR",
    "tl": "TRY", "lira": "TRY", "turk lirasi": "TRY", "türk lirası": "TRY", "try": "TRY", "₺": "TRY",
    "ruble": "RUB", "rubl": "RUB", "rub": "RUB", "rus rublesi": "RUB",
    "sterlin": "GBP", "pound": "GBP", "gbp": "GBP", "ingiliz sterlini": "GBP", "£": "GBP",
    "yen": "JPY", "jpy": "JPY", "japon yeni": "JPY",
    "yuan": "CNY", "cny": "CNY", "cin yuani": "CNY", "çin yuanı": "CNY",
    "dirhem": "AED", "aed": "AED", "riyal": "SAR", "sar": "SAR",
    "tenge": "KZT", "kzt": "KZT", "som kirgiz": "KGS", "kgs": "KGS",
    "manat": "AZN", "azn": "AZN", "grivna": "UAH", "uah": "UAH",
    "frank": "CHF", "chf": "CHF", "isvicre frangi": "CHF",
    "won": "KRW", "krw": "KRW", "rupi": "INR", "inr": "INR",
}

_NAMES = {
    "USD": "ABD doları", "UZS": "Özbek somu", "EUR": "euro", "TRY": "Türk lirası",
    "RUB": "Rus rublesi", "GBP": "İngiliz sterlini", "JPY": "Japon yeni",
    "CNY": "Çin yuanı", "AED": "BAE dirhemi", "SAR": "Suudi riyali",
    "KZT": "Kazak tengesi", "KGS": "Kırgız somu", "AZN": "Azerbaycan manatı",
    "UAH": "Ukrayna grivnası", "CHF": "İsviçre frangı", "KRW": "Güney Kore wonu",
    "INR": "Hindistan rupisi",
}


def _norm(cur: str) -> str:
    c = (cur or "").strip().lower()
    if c in _ALIASES:
        return _ALIASES[c]
    cu = c.upper()
    if len(cu) == 3 and cu.isalpha():
        return cu
    # "özbek som", "amerikan dolar" gibi çok kelimeli
    for k, v in _ALIASES.items():
        if k in c:
            return v
    return cu


def _fmt_amount(x: float) -> str:
    # Binlik ayraç nokta, ondalık virgül (TR).
    if abs(x - round(x)) < 1e-9 and abs(x) >= 1:
        s = f"{round(x):,}"            # tam sayı → ondalıksız
    elif abs(x) >= 1:
        s = f"{x:,.2f}"
    else:
        s = f"{x:,.4f}"                # küçük kurlar için 4 hane
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _fetch_rate(frm: str, to: str) -> tuple[float | None, str]:
    import requests
    # 1) open.er-api.com (ücretsiz, anahtarsız, UZS dahil)
    try:
        r = requests.get(f"https://open.er-api.com/v6/latest/{frm}", timeout=12)
        if r.ok:
            j = r.json()
            if j.get("result") == "success":
                rate = (j.get("rates") or {}).get(to)
                if rate:
                    return float(rate), "open.er-api.com"
    except Exception:
        pass
    # 2) exchangerate.host yedeği
    try:
        r = requests.get("https://api.exchangerate.host/convert",
                         params={"from": frm, "to": to, "amount": 1}, timeout=12)
        if r.ok:
            j = r.json()
            rate = j.get("result") or ((j.get("info") or {}).get("rate"))
            if rate:
                return float(rate), "exchangerate.host"
    except Exception:
        pass
    return None, ""


def convert_currency(amount, from_currency: str, to_currency: str) -> dict:
    try:
        amt = float(str(amount).replace(",", "."))
    except Exception:
        amt = 1.0
    frm = _norm(from_currency)
    to = _norm(to_currency)
    if not frm or not to or len(frm) != 3 or len(to) != 3:
        return outcome_failure(
            f"Para birimini anlayamadım (from='{from_currency}', to='{to_currency}'). "
            "Örn: dolar, euro, som, lira.", {"from": from_currency, "to": to_currency})
    if frm == to:
        return outcome_success(f"{_fmt_amount(amt)} {frm} = {_fmt_amount(amt)} {to} (aynı birim).",
                               {"amount": amt, "from": frm, "to": to, "result": amt}, verified=True)

    rate, source = _fetch_rate(frm, to)
    if rate is None:
        return outcome_failure(
            "Güncel kura şu an ulaşamadım (internet ya da kur servisi sorunu olabilir). "
            "Biraz sonra tekrar dener misin?", {"from": frm, "to": to})

    result = amt * rate
    frm_name = _NAMES.get(frm, frm)
    to_name = _NAMES.get(to, to)
    msg = (f"{_fmt_amount(amt)} {frm_name} = {_fmt_amount(result)} {to_name}. "
           f"(Kur: 1 {frm} = {_fmt_amount(rate)} {to})")
    return outcome_success(
        msg,
        {"amount": amt, "from": frm, "to": to, "rate": rate, "result": result, "source": source},
        verified=True,
    )
