"""CoinGecko Pro API client for Longtail Scout.

Reads the API key from the COINGECKO_API_KEY environment variable only.
The key is never written to a file, a log, or chat output by this project.

Base URL: https://pro-api.coingecko.com/api/v3/onchain
Auth header: x-cg-pro-api-key
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

BASE_URL = "https://pro-api.coingecko.com/api/v3/onchain"
NETWORK = "solana"

# Test harnesses may set this to a callable that adds auth to a request
# (for example a surrogate injector). Production runs always use the
# COINGECKO_API_KEY environment variable.
HEADER_PROVIDER = None


class CoinGeckoError(RuntimeError):
    pass


def _request(path, params=None, retries=2):
    url = BASE_URL + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    last_error = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        if HEADER_PROVIDER is not None:
            HEADER_PROVIDER(req)
        else:
            key = os.environ.get("COINGECKO_API_KEY", "").strip()
            if key:
                req.add_header("x-cg-pro-api-key", key)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:300]
            if exc.code == 429 and attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise CoinGeckoError(f"HTTP {exc.code} on {path}: {body}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
    raise CoinGeckoError(f"request failed for {path}: {last_error}")


def trending_pools(duration="24h", page=1):
    """Trending Solana pools, most active first."""
    data = _request(
        f"/networks/{NETWORK}/trending_pools",
        {"include": "base_token,quote_token,dex,network", "duration": duration, "page": page},
    )
    return data.get("data", [])


def new_pools(page=1):
    """Newest Solana pools, most recent first."""
    data = _request(f"/networks/{NETWORK}/new_pools", {"page": page})
    return data.get("data", [])


def token_price(addresses):
    """Live USD price (plus 24h change) for up to 30 token addresses."""
    joined = ",".join(addresses)
    data = _request(
        f"/simple/networks/{NETWORK}/token_price/{joined}",
        {"include_24hr_price_change": "true"},
    )
    return data.get("data", {})


def pool(pool_address):
    """Full detail for one pool by address."""
    data = _request(f"/networks/{NETWORK}/pools/{pool_address}")
    return data.get("data", {})


def parse_pool(raw):
    """Flatten one GeckoTerminal pool object into the fields the scorer needs."""
    attrs = raw.get("attributes", {})
    rels = raw.get("relationships", {})
    base = rels.get("base_token", {}).get("data", {})
    quote = rels.get("quote_token", {}).get("data", {})
    base_id = base.get("id", "")
    mint = base_id.split("_", 1)[1] if "_" in base_id else base_id
    volume = attrs.get("volume_usd", {}) or {}
    price_change = attrs.get("price_change_percentage", {}) or {}
    txns = attrs.get("transactions", {}) or {}
    h24_txns = txns.get("h24", {}) or {}

    def _f(value, default=0.0):
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    return {
        "pool_address": raw.get("id", ""),
        "name": attrs.get("name", ""),
        "dex": (rels.get("dex", {}).get("data", {}) or {}).get("id", ""),
        "mint": mint,
        "base_symbol": base.get("id", "").split("_")[-1][:12],
        "quote_symbol": quote.get("id", "").split("_")[-1][:12],
        "price_usd": _f(attrs.get("base_token_price_usd")),
        "liquidity_usd": _f(attrs.get("reserve_in_usd")),
        "volume_24h_usd": _f(volume.get("h24")),
        "price_change_24h_pct": _f(price_change.get("h24")),
        "txns_24h": int(h24_txns.get("buys", 0)) + int(h24_txns.get("sells", 0)),
        "pool_created_at": attrs.get("pool_created_at", ""),
        "fdv_usd": _f(attrs.get("fdv_usd")),
        "market_cap_usd": _f(attrs.get("market_cap_usd")),
    }
