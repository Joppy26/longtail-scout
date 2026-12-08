"""Public Solana RPC checks for Longtail Scout.

Uses only the public mainnet RPC, no wallet, no signing, no trades.
https://api.mainnet-beta.solana.com

For a token mint address, getAccountInfo with jsonParsed encoding returns
the mint account data, including mint_authority and freeze_authority.
A revoked authority shows up as null, which is the safer state.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

RPC_URL = "https://api.mainnet-beta.solana.com"


class SolanaRpcError(RuntimeError):
    pass


def _rpc_call(method, params, retries=1, timeout=15):
    """One JSON-RPC call with a short fuse.

    retries=1 and a 15 second timeout on purpose: when the public RPC
    is unreachable the run should fail fast and record the check as
    failed, not grind through minutes of retries. A failed check scores
    neutral and is flagged in the briefing, so a slow RPC never blocks
    the run or pretends the check passed.
    """
    payload = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    ).encode("utf-8")
    last_error = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(
            RPC_URL,
            data=payload,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            if "error" in body:
                raise SolanaRpcError(f"RPC error: {body['error']}")
            return body.get("result")
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise SolanaRpcError(f"HTTP {exc.code} from Solana RPC") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
    raise SolanaRpcError(f"Solana RPC request failed: {last_error}")


def get_mint_info(mint_address):
    """Return mint authority facts for a token mint, or a failure record.

    Result keys: mint, mint_authority (address or None), freeze_authority
    (address or None), supply_ui (total supply in whole tokens, or None),
    ok (bool), error (str or None).
    """
    result = {
        "mint": mint_address,
        "mint_authority": None,
        "freeze_authority": None,
        "supply_ui": None,
        "ok": False,
        "error": None,
    }
    try:
        account = _rpc_call(
            "getAccountInfo",
            [mint_address, {"encoding": "jsonParsed", "commitment": "confirmed"}],
        )
    except SolanaRpcError as exc:
        result["error"] = str(exc)
        return result
    if not account or not account.get("value"):
        result["error"] = "mint account not found on mainnet"
        return result
    data = account["value"].get("data", {})
    parsed = data.get("parsed", {}) if isinstance(data, dict) else {}
    info = parsed.get("info", {}) if isinstance(parsed, dict) else {}
    if parsed.get("type") != "mint":
        result["error"] = "account is not a mint account"
        return result
    result["mint_authority"] = info.get("mintAuthority")
    result["freeze_authority"] = info.get("freezeAuthority")
    try:
        raw_supply = int(info.get("supply", 0))
        decimals = int(info.get("decimals", 0))
        result["supply_ui"] = raw_supply / (10 ** decimals) if decimals >= 0 else None
    except (TypeError, ValueError):
        result["supply_ui"] = None
    result["ok"] = True
    return result


def get_top_holder_share(mint_address, supply_ui, top_n=10):
    """Return the share of total supply held by the top N token accounts.

    Uses getTokenLargestAccounts on the public RPC. The share is the sum
    of the top N accounts' uiAmount divided by the total supply in whole
    tokens (from get_mint_info). A high share means a few wallets can
    move the price or dump on everyone else.

    Result keys: mint, top_n, top_n_share (0.0-1.0 or None), top_n_total_ui,
    supply_ui, accounts_returned, ok (bool), error (str or None).
    """
    result = {
        "mint": mint_address,
        "top_n": top_n,
        "top_n_share": None,
        "top_n_total_ui": None,
        "supply_ui": supply_ui,
        "accounts_returned": 0,
        "ok": False,
        "error": None,
    }
    if not supply_ui or supply_ui <= 0:
        result["error"] = "total supply unknown, cannot compute holder share"
        return result
    try:
        accounts = _rpc_call(
            "getTokenLargestAccounts",
            [mint_address, {"commitment": "confirmed"}],
        )
    except SolanaRpcError as exc:
        result["error"] = str(exc)
        return result
    if not accounts:
        result["error"] = "no holder accounts returned"
        return result
    values = accounts.get("value", []) if isinstance(accounts, dict) else []
    result["accounts_returned"] = len(values)
    top = values[:top_n]
    total_ui = 0.0
    for entry in top:
        try:
            total_ui += float(entry.get("uiAmount") or 0)
        except (TypeError, ValueError):
            continue
    result["top_n_total_ui"] = total_ui
    result["top_n_share"] = total_ui / supply_ui
    result["ok"] = True
    return result
