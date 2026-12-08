#!/usr/bin/env python3
"""Tests for the Longtail Scout holder-spread layer.

Standard library only. Run from the project root:

  python3 tests/test_holder_spread.py

The Solana RPC is faked with canned responses shaped like the real
getAccountInfo and getTokenLargestAccounts results, so these tests run
without network access and without the API key.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scout import briefing as briefing_mod
from scout import scoring, solana

MINT = "2j5SaS7xy776qCBpyPQbZjyQSAtKiFgrwjfErthnW2ZM"


def _mint_account(supply="1000000000000", decimals=6,
                  mint_authority=None, freeze_authority=None):
    """A canned getAccountInfo result for a mint account."""
    return {
        "value": {
            "data": {
                "parsed": {
                    "info": {
                        "decimals": decimals,
                        "mintAuthority": mint_authority,
                        "freezeAuthority": freeze_authority,
                        "supply": supply,
                    },
                    "type": "mint",
                }
            }
        }
    }


def _largest_accounts(amounts_ui):
    """A canned getTokenLargestAccounts result from ui amounts."""
    return {
        "value": [
            {
                "address": f"holder{i}",
                "amount": str(int(amount * 1_000_000)),
                "decimals": 6,
                "uiAmount": float(amount),
            }
            for i, amount in enumerate(amounts_ui)
        ]
    }


class HolderSpreadScoringTests(unittest.TestCase):
    def test_bands(self):
        def points(share):
            info = {"ok": True, "top_n": 10, "top_n_share": share}
            return scoring._score_holder_spread(info)[0]

        self.assertEqual(points(0.10), 7)
        self.assertEqual(points(0.20), 7)
        self.assertEqual(points(0.30), 5)
        self.assertEqual(points(0.45), 3)
        self.assertEqual(points(0.60), 1)
        self.assertEqual(points(0.85), 0)

    def test_not_run_and_failed_are_neutral(self):
        self.assertEqual(scoring._score_holder_spread(None)[0], 3)
        failed = {"ok": False, "error": "boom"}
        self.assertEqual(scoring._score_holder_spread(failed)[0], 3)

    def test_concentration_flips_a_borderline_verdict(self):
        pool = {
            "liquidity_usd": 60_000,
            "volume_24h_usd": 150_000,
            "price_change_24h_pct": 2.0,
            "pool_created_at": "2026-11-29T00:00:00Z",
        }
        mint_info = {"ok": True, "mint_authority": None, "freeze_authority": None}
        spread = {"ok": True, "top_n": 10, "top_n_share": 0.15}
        concentrated = {"ok": True, "top_n": 10, "top_n_share": 0.85}
        wide = scoring.score_token(pool, mint_info, spread)
        tight = scoring.score_token(pool, mint_info, concentrated)
        self.assertEqual((wide["score"], wide["verdict"]), (72, "WATCH"))
        self.assertEqual((tight["score"], tight["verdict"]), (65, "CAUTION"))
        self.assertEqual(wide["score"] - tight["score"], 7)


class SolanaParsingTests(unittest.TestCase):
    def test_mint_info_reads_supply_and_authorities(self):
        real = solana._rpc_call
        solana._rpc_call = lambda method, params: _mint_account()
        try:
            info = solana.get_mint_info(MINT)
        finally:
            solana._rpc_call = real
        self.assertTrue(info["ok"])
        self.assertEqual(info["supply_ui"], 1_000_000)
        self.assertIsNone(info["mint_authority"])
        self.assertIsNone(info["freeze_authority"])

    def test_top_holder_share_sums_top_ten(self):
        real = solana._rpc_call
        amounts = [400_000, 200_000, 100_000, 50_000, 50_000,
                   25_000, 25_000, 20_000, 15_000, 15_000,
                   10_000, 5_000]  # top 10 sum to 900,000
        solana._rpc_call = lambda method, params: _largest_accounts(amounts)
        try:
            share = solana.get_top_holder_share(MINT, 1_000_000)
        finally:
            solana._rpc_call = real
        self.assertTrue(share["ok"])
        self.assertEqual(share["accounts_returned"], 12)
        self.assertAlmostEqual(share["top_n_share"], 0.90)
        self.assertEqual(share["top_n_total_ui"], 900_000)

    def test_top_holder_share_needs_supply(self):
        share = solana.get_top_holder_share(MINT, None)
        self.assertFalse(share["ok"])
        self.assertIn("supply", share["error"])


class BriefingTests(unittest.TestCase):
    def test_briefing_shows_mint_prefix_and_holder_line(self):
        pool = {
            "pool_address": "solana_abc",
            "name": "TEST / SOL",
            "dex": "raydium",
            "mint": MINT,
            "price_usd": 0.01,
            "liquidity_usd": 600_000,
            "volume_24h_usd": 10_000_000,
            "price_change_24h_pct": 50.0,
            "pool_created_at": "2026-10-07T00:00:00Z",
        }
        mint_info = {"ok": True, "mint_authority": None, "freeze_authority": None}
        holder_info = {"ok": True, "top_n": 10, "top_n_share": 0.15,
                       "accounts_returned": 20}
        item = {
            "pool": pool,
            "score": scoring.score_token(pool, mint_info, holder_info),
            "mint_info": mint_info,
            "holder_info": holder_info,
        }
        with tempfile.TemporaryDirectory() as tmp:
            _, md_path = briefing_mod.write_briefing([item], tmp)
            text = Path(md_path).read_text(encoding="utf-8")
        self.assertIn("| 2j5SaS | TEST / SOL |", text)
        self.assertIn("top 10 holders own 15.0% of supply", text)
        self.assertIn("How scoring works", text)
        self.assertIn("Data by Coingecko API", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
