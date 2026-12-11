"""Цены тарифов в звёздах, рублях и долларах с учётом скидки промокода (чистые функции)."""
from .config import PRICES_RUB, PRICES_USD
from .db import PLANS


def stars_price(plan: str, pct: int = 0) -> int:
    return max(1, round(PLANS[plan][2] * (100 - pct) / 100))


def usd_price(plan: str, pct: int = 0) -> float:
    return max(0.1, round(PRICES_USD[plan] * (100 - pct) / 100, 2))


def rub_price(plan: str, pct: int = 0) -> int:
    return max(1, round(PRICES_RUB[plan] * (100 - pct) / 100))


def price_rows(pct: int = 0) -> list[dict]:
    """Все тарифы с ценами «до» и «после» скидки: из этого строятся текст и кнопки экрана покупки."""
    rows = []
    for code, (title, days, _stars) in PLANS.items():
        rows.append({
            "code": code, "title": title, "days": days,
            "rub": rub_price(code, pct), "rub_base": rub_price(code),
            "stars": stars_price(code, pct), "stars_base": stars_price(code),
            "usd": usd_price(code, pct),
        })
    return rows
