"""Минимальный клиент Crypto Pay API (@CryptoBot)."""
import aiohttp

from .config import CRYPTO_ASSETS, CRYPTO_TESTNET, CRYPTO_TOKEN

API = "https://testnet-pay.crypt.bot/api" if CRYPTO_TESTNET else "https://pay.crypt.bot/api"


async def _call(method: str, params: dict):
    headers = {"Crypto-Pay-API-Token": CRYPTO_TOKEN}
    timeout = aiohttp.ClientTimeout(total=15)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(f"{API}/{method}", json=params, headers=headers) as resp:
            data = await resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Crypto Pay: {data}")
    return data["result"]


async def create_invoice(amount_usd: float, description: str, payload: str) -> dict:
    return await _call("createInvoice", {
        "currency_type": "fiat",
        "fiat": "USD",
        "amount": f"{amount_usd:.2f}",
        "accepted_assets": CRYPTO_ASSETS,
        "description": description[:1000],
        "payload": payload,
        "expires_in": 3600,
    })


async def get_invoices(ids: list[str]) -> list[dict]:
    res = await _call("getInvoices", {"invoice_ids": ",".join(ids)})
    return res["items"] if isinstance(res, dict) else res
