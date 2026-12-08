#!/usr/bin/env python3
"""Longtail Scout - autonomous Solana token due-diligence agent.

Fetches trending and newly listed Solana pools from the CoinGecko Pro API,
scores each token with transparent rules, checks mint and freeze authority
for the top scorers on the public Solana RPC, and writes a daily briefing
(JSON + markdown) plus a static dashboard page.

Setup:
  cp .env.example .env   then put your key in .env
  python3 run.py

The API key is read from COINGECKO_API_KEY only. It is never written to
any file, log, or chat output by this project.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from scout import briefing as briefing_mod
from scout import coingecko, scoring, solana

CREDIT = "Data by Coingecko API"
DEFAULT_TRENDING = 10
DEFAULT_NEW = 10
DEFAULT_ONCHAIN_CHECKS = 20
ONCHAIN_DELAY_SECONDS = 0.5


def load_dotenv(path):
    """Load KEY=VALUE lines from a .env file into the environment.

    Only sets variables that are not already set. Ignores blanks and
    comments. The file itself is gitignored and never committed.
    """
    env_path = Path(path)
    if not env_path.exists():
        return False
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
    return True


def print_table(results):
    print(f"\n{'Verdict':<8} {'Score':<6} {'Mint':<7} {'Token':<28} {'Price':>12} {'Liquidity':>11} {'24h vol':>11} {'24h chg':>8}")
    print("-" * 104)
    for item in results:
        pool = item["pool"]
        score = item["score"]
        name = pool["name"][:28]
        print(
            f"{score['verdict']:<8} {score['score']:<6} {pool['mint'][:6]:<7} {name:<28} "
            f"${pool['price_usd']:>11.6g} {pool['liquidity_usd']:>11,.0f} "
            f"{pool['volume_24h_usd']:>11,.0f} {pool['price_change_24h_pct']:>+7.1f}%"
        )
    print(f"\n{CREDIT}.")


def main():
    parser = argparse.ArgumentParser(description="Longtail Scout: score Solana tokens")
    parser.add_argument("--trending", type=int, default=DEFAULT_TRENDING,
                        help="how many trending pools to fetch (default 10)")
    parser.add_argument("--new", type=int, default=DEFAULT_NEW,
                        help="how many new pools to fetch (default 10)")
    parser.add_argument("--onchain-checks", type=int, default=DEFAULT_ONCHAIN_CHECKS,
                        help="how many top tokens get the Solana RPC checks "
                             "(authority + holder spread, default 20, i.e. all scored)")
    parser.add_argument("--out", default="output", help="output directory (default output)")
    args = parser.parse_args()

    started_at = time.monotonic()

    load_dotenv(Path(__file__).resolve().parent / ".env")
    if not os.environ.get("COINGECKO_API_KEY"):
        print("Missing COINGECKO_API_KEY. Copy .env.example to .env and add your key.")
        print("Get a key by registering for the Long Tail hackathon on Superteam Earn.")
        return 1

    print("Longtail Scout: fetching Solana pools from CoinGecko...")
    seen = {}
    try:
        for raw in coingecko.trending_pools()[: args.trending]:
            pool = coingecko.parse_pool(raw)
            if pool["mint"]:
                seen.setdefault(pool["mint"], pool)
        print(f"  trending pools: {len(seen)} unique tokens so far")
        for raw in coingecko.new_pools()[: args.new]:
            pool = coingecko.parse_pool(raw)
            if pool["mint"]:
                seen.setdefault(pool["mint"], pool)
        print(f"  plus new pools: {len(seen)} unique tokens total")
    except coingecko.CoinGeckoError as exc:
        print(f"CoinGecko API error: {exc}")
        return 1

    pools = list(seen.values())
    if not pools:
        print("No pools returned. Nothing to score.")
        return 1

    # First pass: score without the on-chain checks so we can rank.
    staged = []
    for pool in pools:
        staged.append({"pool": pool, "score": scoring.score_token(pool),
                       "mint_info": None, "holder_info": None})
    staged.sort(key=lambda item: item["score"]["score"], reverse=True)

    # On-chain checks for the top scorers: mint and freeze authority plus
    # the top 10 holder share. A short delay between mints keeps the
    # public RPC happy.
    checked = 0
    for item in staged:
        if checked >= args.onchain_checks:
            break
        mint = item["pool"]["mint"]
        if not mint or mint == "So11111111111111111111111111111111111111112":
            continue
        print(f"  on-chain check: {item['pool']['name']} ({mint[:8]}...)")
        mint_info = solana.get_mint_info(mint)
        item["mint_info"] = mint_info
        holder_info = solana.get_top_holder_share(mint, mint_info.get("supply_ui"))
        item["holder_info"] = holder_info
        item["score"] = scoring.score_token(item["pool"], mint_info, holder_info)
        checked += 1
        time.sleep(ONCHAIN_DELAY_SECONDS)

    staged.sort(key=lambda item: item["score"]["score"], reverse=True)
    print_table(staged)

    json_path, md_path = briefing_mod.write_briefing(staged, args.out)
    dash_path = briefing_mod.write_dashboard(staged, args.out)
    counts = {"WATCH": 0, "CAUTION": 0, "SKIP": 0}
    for item in staged:
        counts[item["score"]["verdict"]] += 1
    elapsed = time.monotonic() - started_at
    print(f"\nScored {len(staged)} tokens: {counts['WATCH']} WATCH, "
          f"{counts['CAUTION']} CAUTION, {counts['SKIP']} SKIP.")
    print(f"On-chain checks run: {checked}. Run took {elapsed:.0f} seconds.")
    print(f"Briefing JSON: {json_path}")
    print(f"Briefing MD:   {md_path}")
    print(f"Dashboard:     {dash_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
