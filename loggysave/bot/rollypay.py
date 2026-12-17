"""Клиент RollyPay: создание платежа, статус платежа, проверка подписи вебхука."""
import hashlib
import hmac
import json
import time
import uuid

import aiohttp

from .config import (ROLLYPAY_API_KEY, ROLLYPAY_BASE_URL, ROLLYPAY_SIGNING_SECRET, ROLLYPAY_TERMINAL_ID, ROLLYPAY_TEST)


class RollyPayError(RuntimeError):
    pass


async def _call(method: str, path: str, body: dict | None = None) -> dict:
    # X-Nonce: уникальный на каждый запрос (повторно использовать нельзя 10 минут)
    headers = {"X-API-Key": ROLLYPAY_API_KEY, "X-Nonce": str(uuid.uuid4())}
    timeout = aiohttp.ClientTimeout(total=15)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.request(method, f"{ROLLYPAY_BASE_URL}{path}", json=body, headers=headers) as resp:
            text = await resp.text()
            if resp.status >= 400:
                raise RollyPayError(f"RollyPay {resp.status}: {text[:300]}")
    try:
        return json.loads(text)
    except ValueError:
        raise RollyPayError(f"RollyPay: не JSON в ответе: {text[:200]}")


async def create_payment(amount_rub: int | float, order_id: str, description: str, redirect_url: str = "",
                         metadata: dict | None = None, method: str | None = None) -> dict:
    """-> {"payment_id", "pay_url", "expires_at", ...}"""
    body: dict = {
        "amount": f"{float(amount_rub):.2f}",
        "payment_currency": "RUB",
        "order_id": order_id,
        "description": description[:200],
    }
    if method:  # sbp | card | crypto: сразу открывает нужный способ, иначе плательщик выбирает на странице оплаты
        body["payment_method"] = method
    if ROLLYPAY_TERMINAL_ID:
        body["terminal_id"] = ROLLYPAY_TERMINAL_ID
    if redirect_url:
        body["success_redirect_url"] = redirect_url
        body["fail_redirect_url"] = redirect_url
    if metadata:
        body["metadata"] = metadata
    if ROLLYPAY_TEST:
        body["test"] = True
    return await _call("POST", "/payments", body)


async def get_payment(payment_id: str) -> dict:
    return await _call("GET", f"/payments/{payment_id}")


def verify_signature(body: bytes, timestamp: str, signature: str, secret: str | None = None,
                     max_skew_seconds: int = 300) -> bool:
    """Проверяет свежесть timestamp и HMAC-SHA256(timestamp + "." + body)."""
    secret = ROLLYPAY_SIGNING_SECRET if secret is None else secret
    if not secret or not timestamp or not signature:
        return False
    # Защита от повторного воспроизведения старого корректно подписанного запроса.
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False
    if abs(time.time() - ts) > max_skew_seconds:
        return False
    expected = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip().lower())
