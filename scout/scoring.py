"""Transparent scoring rules for Longtail Scout.

Every point is explained in the reasons list. No black box, no hidden
weights. Total is 0 to 100.

  Liquidity depth     0-30 points
  24h volume          0-25 points
  24h price trend     0-15 points
  Pool age            0-15 points
  On-chain authority  0-8 points
  Holder spread       0-7 points

The on-chain factor is split in two. Authority covers mint and freeze
authority on the mint account. Holder spread covers the share of total
supply held by the top 10 token accounts (from getTokenLargestAccounts):
a well spread holder base scores full marks, a concentrated top 10
scores little or nothing, because a few wallets can move the price or
dump on everyone else.

  Top 10 share <= 20%   7 points
  Top 10 share <= 35%   5 points
  Top 10 share <= 50%   3 points
  Top 10 share <= 70%   1 point
  Top 10 share > 70%    0 points

A check that was not run or failed scores neutral (authority 3 of 8,
holder spread 3 of 7) and is flagged in the reasons, so the verdict
never pretends a check passed.

Verdicts:
  70-100  WATCH    - worth a closer look
  40-69   CAUTION  - interesting but one or more weak spots
  0-39    SKIP     - fails the basic safety or activity bar

Hard SKIP rules (applied after scoring):
  - liquidity below $1,000
  - mint authority still live AND liquidity below $10,000
"""

from __future__ import annotations

from datetime import datetime, timezone

WATCH_MIN = 70
CAUTION_MIN = 40
HARD_SKIP_LIQUIDITY_USD = 1_000
HARD_SKIP_MINT_LIVE_LIQUIDITY_USD = 10_000


def _score_liquidity(liquidity_usd):
    if liquidity_usd >= 100_000:
        return 30, "liquidity $100k+"
    if liquidity_usd >= 50_000:
        return 22, "liquidity $50k-100k"
    if liquidity_usd >= 10_000:
        return 14, "liquidity $10k-50k"
    if liquidity_usd >= 2_000:
        return 7, "liquidity $2k-10k"
    return 0, "liquidity under $2k"


def _score_volume(volume_usd):
    if volume_usd >= 500_000:
        return 25, "24h volume $500k+"
    if volume_usd >= 100_000:
        return 18, "24h volume $100k-500k"
    if volume_usd >= 25_000:
        return 12, "24h volume $25k-100k"
    if volume_usd >= 5_000:
        return 6, "24h volume $5k-25k"
    return 0, "24h volume under $5k"


def _score_trend(change_pct):
    if change_pct > 200:
        return 5, "24h move over +200% (parabolic, treat with suspicion)"
    if change_pct >= 5:
        return 15, "24h move +5% to +200%"
    if change_pct >= 0:
        return 10, "24h move flat to +5%"
    if change_pct >= -10:
        return 6, "24h move -10% to 0%"
    if change_pct >= -30:
        return 2, "24h move -30% to -10%"
    return 0, "24h move below -30%"


def _pool_age_hours(pool_created_at):
    if not pool_created_at:
        return None
    try:
        created = datetime.fromisoformat(pool_created_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    now = datetime.now(timezone.utc)
    return max(0.0, (now - created).total_seconds() / 3600.0)


def _score_age(pool_created_at):
    hours = _pool_age_hours(pool_created_at)
    if hours is None:
        return 4, "pool age unknown"
    if hours >= 24 * 30:
        return 15, "pool age 30 days+"
    if hours >= 24 * 7:
        return 11, "pool age 7-30 days"
    if hours >= 24:
        return 7, "pool age 1-7 days"
    if hours >= 6:
        return 4, "pool age 6-24 hours"
    return 1, "pool age under 6 hours (very new)"


def _score_authority(mint_info):
    """Score the on-chain mint and freeze authority state, 0-8 points.

    mint_info comes from scout.solana.get_mint_info. A revoked authority
    (None) is safer than a live one. A failed check scores neutral and is
    flagged so the verdict never pretends the check passed.
    """
    if mint_info is None:
        return 3, "on-chain check not run yet"
    if not mint_info.get("ok"):
        return 3, f"on-chain check failed ({mint_info.get('error')})"
    mint_live = mint_info.get("mint_authority") is not None
    freeze_live = mint_info.get("freeze_authority") is not None
    if not mint_live and not freeze_live:
        return 8, "mint and freeze authority both revoked"
    if not mint_live:
        return 4, "mint authority revoked, freeze authority still live"
    if not freeze_live:
        return 4, "freeze authority revoked, mint authority still live"
    return 0, "mint and freeze authority both still live"


def _score_holder_spread(holder_info):
    """Score the top 10 holder share of total supply, 0-7 points.

    holder_info comes from scout.solana.get_top_holder_share. A low top
    10 share means the supply is spread across many wallets. A high
    share means a few wallets hold most of the token. A check that was
    not run or failed scores neutral and is flagged.
    """
    if holder_info is None:
        return 3, "holder spread not checked yet"
    if not holder_info.get("ok"):
        return 3, f"holder spread check failed ({holder_info.get('error')})"
    share = holder_info.get("top_n_share")
    if share is None:
        return 3, "holder spread unknown"
    pct = share * 100
    if share <= 0.20:
        return 7, f"top 10 holders own {pct:.1f}% of supply (well spread)"
    if share <= 0.35:
        return 5, f"top 10 holders own {pct:.1f}% of supply"
    if share <= 0.50:
        return 3, f"top 10 holders own {pct:.1f}% of supply (concentrated)"
    if share <= 0.70:
        return 1, f"top 10 holders own {pct:.1f}% of supply (concentrated)"
    return 0, f"top 10 holders own {pct:.1f}% of supply (heavily concentrated)"


def score_token(pool, mint_info=None, holder_info=None):
    """Score one parsed pool. Returns a dict with the total, the verdict,
    a per-factor breakdown, and human readable reasons."""
    breakdown = {}
    reasons = []

    points, reason = _score_liquidity(pool["liquidity_usd"])
    breakdown["liquidity"] = points
    reasons.append(reason)

    points, reason = _score_volume(pool["volume_24h_usd"])
    breakdown["volume"] = points
    reasons.append(reason)

    points, reason = _score_trend(pool["price_change_24h_pct"])
    breakdown["trend"] = points
    reasons.append(reason)

    points, reason = _score_age(pool["pool_created_at"])
    breakdown["pool_age"] = points
    reasons.append(reason)

    points, reason = _score_authority(mint_info)
    breakdown["authority"] = points
    reasons.append(reason)

    points, reason = _score_holder_spread(holder_info)
    breakdown["holder_spread"] = points
    reasons.append(reason)

    total = sum(breakdown.values())

    if total >= WATCH_MIN:
        verdict = "WATCH"
    elif total >= CAUTION_MIN:
        verdict = "CAUTION"
    else:
        verdict = "SKIP"

    # Hard SKIP rules override the points total.
    if pool["liquidity_usd"] < HARD_SKIP_LIQUIDITY_USD:
        verdict = "SKIP"
        reasons.append("hard SKIP: liquidity under $1,000")
    mint_live = bool(mint_info and mint_info.get("ok") and mint_info.get("mint_authority"))
    if mint_live and pool["liquidity_usd"] < HARD_SKIP_MINT_LIVE_LIQUIDITY_USD:
        verdict = "SKIP"
        reasons.append("hard SKIP: mint authority live with liquidity under $10,000")

    return {
        "score": total,
        "verdict": verdict,
        "breakdown": breakdown,
        "reasons": reasons,
    }
