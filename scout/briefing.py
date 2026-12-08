"""Briefing writer for Longtail Scout.

Writes three files per run into the output directory:
  briefing-YYYY-MM-DD-HHMM.json  machine readable results
  briefing-YYYY-MM-DD-HHMM.md    readable briefing
  dashboard.html                 static dashboard page (regenerated each run)

Every output that shows CoinGecko data carries the credit
"Data by Coingecko API".
"""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path

CREDIT = "Data by Coingecko API"


def _fmt_usd(value):
    if value >= 1_000_000:
        return f"${value / 1_000_000:.2f}M"
    if value >= 1_000:
        return f"${value / 1_000:.1f}k"
    return f"${value:.0f}"


def _fmt_pct(value):
    sign = "+" if value >= 0 else ""
    return f"{sign}{value:.1f}%"


def write_briefing(results, output_dir):
    """Write the JSON and markdown briefing. Returns (json_path, md_path)."""
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%d-%H%M")
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    counts = {"WATCH": 0, "CAUTION": 0, "SKIP": 0}
    for item in results:
        counts[item["score"]["verdict"]] += 1

    payload = {
        "generated_at_utc": now.isoformat(),
        "credit": CREDIT,
        "network": "solana",
        "counts": counts,
        "results": results,
    }
    json_path = out / f"briefing-{stamp}.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = [
        f"# Longtail Scout daily briefing - {now.strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        f"{CREDIT}. Solana pools scored from CoinGecko onchain data plus a public Solana RPC check.",
        "",
        f"Scored {len(results)} tokens: {counts['WATCH']} WATCH, {counts['CAUTION']} CAUTION, {counts['SKIP']} SKIP.",
        "",
        "## How scoring works",
        "",
        "Total is 0 to 100. Liquidity depth 0-30, 24h volume 0-25, 24h price trend 0-15, pool age 0-15, on-chain authority 0-8, holder spread 0-7. Holder spread is the share of total supply held by the top 10 token accounts: 20% or less scores 7, 35% or less scores 5, 50% or less scores 3, 70% or less scores 1, over 70% scores 0. Verdicts: 70+ WATCH, 40-69 CAUTION, 0-39 SKIP. Hard SKIP: liquidity under $1,000, or a live mint authority with liquidity under $10,000.",
        "",
        "| Verdict | Score | Mint | Token | Price | Liquidity | 24h vol | 24h chg | Pool age |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for item in results:
        pool = item["pool"]
        score = item["score"]
        lines.append(
            f"| {score['verdict']} | {score['score']} | {pool['mint'][:6]} | {pool['name']} | "
            f"${pool['price_usd']:.6g} | {_fmt_usd(pool['liquidity_usd'])} | "
            f"{_fmt_usd(pool['volume_24h_usd'])} | {_fmt_pct(pool['price_change_24h_pct'])} | "
            f"{pool['pool_created_at'][:10] or 'n/a'} |"
        )
    lines.append("")
    lines.append("## Why each token scored that way")
    lines.append("")
    for item in results:
        pool = item["pool"]
        score = item["score"]
        lines.append(f"### {pool['name']} - {score['verdict']} ({score['score']}/100)")
        lines.append("")
        lines.append(f"Mint: `{pool['mint']}` | Pool: `{pool['pool_address']}` | DEX: {pool['dex']}")
        lines.append("")
        for key, points in score["breakdown"].items():
            lines.append(f"- {key}: {points} pts")
        for reason in score["reasons"]:
            lines.append(f"- {reason}")
        mint_info = item.get("mint_info") or {}
        if mint_info.get("ok"):
            lines.append(f"- mint authority: {mint_info.get('mint_authority') or 'revoked'}")
            lines.append(f"- freeze authority: {mint_info.get('freeze_authority') or 'revoked'}")
        elif mint_info:
            lines.append(f"- on-chain check: {mint_info.get('error')}")
        holder_info = item.get("holder_info") or {}
        if holder_info.get("ok"):
            share = holder_info.get("top_n_share")
            lines.append(
                f"- top {holder_info.get('top_n')} holders own {share * 100:.1f}% of supply "
                f"({holder_info.get('accounts_returned')} largest accounts read)"
            )
        elif holder_info:
            lines.append(f"- holder spread check: {holder_info.get('error')}")
        lines.append("")
    lines.append(f"{CREDIT}.")
    lines.append("")
    md_path = out / f"briefing-{stamp}.md"
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path


def write_dashboard(results, output_dir):
    """Regenerate the static dashboard page from the latest results."""
    now = datetime.now(timezone.utc)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    rows = []
    for item in results:
        pool = item["pool"]
        score = item["score"]
        reasons = "; ".join(html.escape(r) for r in score["reasons"])
        rows.append(
            "<tr>"
            f"<td><strong>{html.escape(score['verdict'])}</strong></td>"
            f"<td>{score['score']}</td>"
            f"<td>{html.escape(pool['mint'][:6])}</td>"
            f"<td>{html.escape(pool['name'])}</td>"
            f"<td>${pool['price_usd']:.6g}</td>"
            f"<td>{_fmt_usd(pool['liquidity_usd'])}</td>"
            f"<td>{_fmt_usd(pool['volume_24h_usd'])}</td>"
            f"<td>{_fmt_pct(pool['price_change_24h_pct'])}</td>"
            f"<td>{html.escape(pool['pool_created_at'][:10] or 'n/a')}</td>"
            f"<td>{reasons}</td>"
            "</tr>"
        )
    body = "\n".join(rows) if rows else "<tr><td colspan='10'>No tokens scored in this run.</td></tr>"
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Longtail Scout - Solana token watch</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #111; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border: 1px solid #ccc; padding: 0.4rem 0.6rem; text-align: left; font-size: 0.9rem; }}
th {{ background: #f0f0f0; }}
footer {{ margin-top: 1.5rem; color: #555; font-size: 0.85rem; }}
</style>
</head>
<body>
<h1>Longtail Scout</h1>
<p>Autonomous Solana token due diligence. Generated {now.strftime('%Y-%m-%d %H:%M UTC')}.</p>
<table>
<tr><th>Verdict</th><th>Score</th><th>Mint</th><th>Token</th><th>Price</th><th>Liquidity</th><th>24h vol</th><th>24h chg</th><th>Pool age</th><th>Why</th></tr>
{body}
</table>
<footer>{CREDIT}. Scores are explainable rules, not financial advice. No wallet is connected and no trades are made.</footer>
</body>
</html>
"""
    path = out / "dashboard.html"
    path.write_text(page, encoding="utf-8")
    return path
