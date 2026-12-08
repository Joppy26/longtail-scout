# Longtail Scout

An autonomous Solana token due-diligence agent. Built for the CoinGecko x Superteam **Long Tail** hackathon, AI Agents track.

Longtail Scout watches the long tail of Solana tokens, researches each one with market data plus an on-chain check, and publishes a scored daily briefing. It never connects a wallet, never signs anything, and never trades. It only reads public data and writes a report.

## How it works

1. **Monitor.** Fetches trending Solana pools and newly listed Solana pools from the CoinGecko Pro API onchain endpoints.
2. **Research.** Takes price, liquidity, 24h volume, 24h price change, and pool age from CoinGecko, then checks the token mint on the public Solana RPC for live mint authority, freeze authority, and the top 10 holder share of total supply.
3. **Decide.** Scores every token 0-100 with transparent, explainable rules and sorts it into WATCH, CAUTION, or SKIP.
4. **Act.** Writes a daily briefing (JSON + readable markdown) and regenerates a static dashboard page.

## Scoring (no black box)

| Factor | Points | What earns full marks |
| --- | --- | --- |
| Liquidity depth | 0-30 | $100k+ in the pool |
| 24h volume | 0-25 | $500k+ traded in 24h |
| 24h price trend | 0-15 | Steady +5% to +200% (over +200% is flagged parabolic) |
| Pool age | 0-15 | 30 days or older |
| On-chain authority | 0-8 | Mint and freeze authority both revoked |
| Holder spread | 0-7 | Top 10 holders own 20% or less of total supply |

Holder spread uses the top 10 token accounts from the public Solana RPC (`getTokenLargestAccounts`) divided by total supply: 20% or less scores 7, 35% or less scores 5, 50% or less scores 3, 70% or less scores 1, over 70% scores 0. A concentrated top 10 pulls the score down because a few wallets can move the price or dump on everyone else. A check that was not run or failed scores neutral (authority 3 of 8, holder spread 3 of 7) and is flagged in the reasons.

Verdicts: **70+ WATCH**, **40-69 CAUTION**, **0-39 SKIP**. Two hard SKIP rules override the score: liquidity under $1,000, and a live mint authority with liquidity under $10,000. Every score lists its reasons in the briefing.

## Setup

```bash
cp .env.example .env
# put your CoinGecko API key in .env
python3 run.py
```

Requirements: Python 3.10+, standard library only. No other dependencies.

Options:

```bash
python3 run.py --trending 10 --new 10 --onchain-checks 20 --out output
```

The `--onchain-checks` flag sets how many top tokens get the Solana RPC checks (authority plus holder spread). The default 20 covers every scored token in a standard run, with a short delay between mints to respect the public RPC rate limit.

## Output

- `output/briefing-YYYY-MM-DD-HHMM.json` - machine readable results
- `output/briefing-YYYY-MM-DD-HHMM.md` - readable briefing with reasons per token
- `output/dashboard.html` - static dashboard page, regenerated each run

## Attribution

Data by Coingecko API. Market and pool data in every output comes from the CoinGecko API. On-chain authority facts come from the public Solana RPC.

## Hackathon

- Track: AI Agents
- Build window: 1-15 Dec 2026
- Submission: Superteam Earn, by 15 Dec 2026 23:59 UTC
- Results: 22 Dec 2026

## Safety

- The API key lives in a local `.env` file only. `.env` is gitignored from the first commit. A leaked key takes the entry out of the running.
- No wallet connection, no signing, no trades, no paid services.
- Scores are explainable rules, not financial advice.
