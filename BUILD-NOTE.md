# Longtail Scout build note - MVP engine plus holder-spread layer, 2 Dec 2026

## What runs

Longtail Scout is a working local MVP. One command fetches live Solana pool
data from the CoinGecko Pro API, scores 20 tokens with transparent rules,
checks mint authority, freeze authority, and the top 10 holder share for
every scored token on the public Solana RPC, and writes a briefing plus a
static dashboard page.

Files:

- `run.py` - CLI entry point, loads `.env`, runs the whole pipeline
- `scout/coingecko.py` - CoinGecko Pro onchain client (trending pools, new
  pools, token price, pool detail)
- `scout/solana.py` - public Solana RPC client (mint authority check,
  top holder share via getTokenLargestAccounts)
- `scout/scoring.py` - transparent 0-100 scoring rules and verdicts
- `scout/briefing.py` - JSON + markdown briefing writer and dashboard page
- `tests/test_holder_spread.py` - stdlib-only tests for the holder layer
- `README.md`, `.env.example`, `.gitignore`

## Exact commands

```bash
cd ~/workspace/longtail-scout
cp .env.example .env
# put your CoinGecko API key in .env
python3 run.py
python3 run.py --trending 10 --new 10 --onchain-checks 20 --out output
python3 tests/test_holder_spread.py
```

Python 3.10+, standard library only, no extra packages to install.

## Round 1 live test result, 2 Dec 2026 17:17 WIB

Ran end to end against the live API (via the connected custom.coingecko
credential, surrogate injected per request, key never written anywhere).
20 tokens scored: 7 WATCH, 3 CAUTION, 10 SKIP.

Top of the list: CLAUDIA, STONK, SI, CATE, mihao, all 100/100 WATCH.
All five passed the on-chain check with mint and freeze authority both
revoked. TRUMP and USELESS scored 85 WATCH without an on-chain check
(only the top 5 get checked per run, and the briefing says so).

Outputs from that run are in `output/`:

- `briefing-2026-12-02-1017.json`
- `briefing-2026-12-02-1017.md`
- `dashboard.html`

## Round 2: holder-spread layer, 2 Dec 2026 17:37 WIB

### What changed

1. **Holder spread is now a real score factor.** `scout/solana.py` has
   `get_top_holder_share`, which calls getTokenLargestAccounts on the
   public Solana RPC and divides the top 10 accounts' total by the total
   supply (taken from the mint account's own supply and decimals, so no
   extra call is needed). `get_mint_info` now returns `supply_ui`.
2. **Scoring rebalanced, total still 100.** The old 0-15 on-chain
   authority factor is now two factors: authority 0-8 (both revoked 8,
   one revoked 4, both live 0) and holder spread 0-7 (top 10 share 20%
   or less 7, 35% or less 5, 50% or less 3, 70% or less 1, over 70% 0).
   A check that was not run or failed scores neutral (authority 3 of 8,
   holder spread 3 of 7) and is flagged in the reasons. All other
   factors are unchanged. The exact rule is documented in `README.md`
   and in the "How scoring works" section of every briefing.
3. **On-chain checks now cover every scored token.** `--onchain-checks`
   defaults to 20 instead of 5, so authority plus holder spread run for
   the whole shortlist, with a 0.5 second delay between mints.
4. **Mint prefix in every table.** The briefing table, the dashboard,
   and the console table all show the first 6 characters of the mint,
   so two pools sharing a token name are easy to tell apart (seen in
   the live run with two tokens both named the same).
5. **Fail-fast RPC calls.** `_rpc_call` now uses a 15 second timeout and
   1 retry instead of 30 seconds and 2 retries. When the public RPC is
   unreachable the run records the check as failed instead of grinding
   through minutes of retries.
6. **Tests.** `tests/test_holder_spread.py` (7 tests, stdlib unittest)
   covers the holder bands, the RPC response parsing, and a full
   scoring plus briefing check. All 7 pass.

### Live test result, 2 Dec 2026 17:37 WIB

Ran end to end live via the connected custom.coingecko credential
(surrogate injected per request, key never written anywhere).
19 tokens scored: 8 WATCH, 2 CAUTION, 9 SKIP. Run took 473 seconds.

Top WATCH: CLAUDIA 91, STONK 91, USELESS 91, SI 91, CATE 91, mihao 91,
TRUMP 86, Warren 70. Warren moved from CAUTION 69 in round 1 to WATCH
70 here, but that move came only from the rebalanced neutral scores,
not from holder data, so it is not a holder-spread effect.

**The holder layer did not get live data in this run.** All 19 mint
checks and all 19 holder checks failed with the same error: the egress
proxy refuses the tunnel to the public Solana RPC with `Tunnel
connection failed: 403 Forbidden`. A direct probe of one mint failed
the same way three times (17:37, 17:38, 17:40 WIB), while a GET to the
same host returns 200 and the CoinGecko API works fine, so the block is
specific to POST calls to the Solana RPC in this session. The round 1
run at 17:17 WIB did the same calls successfully, so this is an egress
window problem, not a code problem. Every failed check scored neutral
and is flagged in the briefing ("on-chain check failed"), so no verdict
pretends a check passed.

**The holder layer is verified without the live RPC.** The fixture
tests prove the whole pipeline: parsing a real-shaped
getTokenLargestAccounts response, computing the top 10 share, folding
it into the score, and writing it into the briefing. The headline
example: the same borderline token scores 72 WATCH when the top 10
hold 15% of supply and 65 CAUTION when they hold 85%. The 7 point
swing is exactly the holder factor doing its job.

Outputs from this run are in `output/`:

- `briefing-2026-12-02-1037.json`
- `briefing-2026-12-02-1037.md`
- `dashboard.html` (regenerated, now with the Mint column)

### What the re-run needs

The next live run should happen when the egress proxy allows POST to
api.mainnet-beta.solana.com again. It costs one command
(`python3 run.py`) and should take about 1-2 minutes with the new
fail-fast RPC settings when the RPC is healthy. That run is the moment
the holder layer gets its first live proof: expect the top tokens to
move from 91 toward 100 (well spread) or down toward 84 (concentrated),
and at least one verdict to move on holder data alone.

## What still needs the user's .env key

The project reads `COINGECKO_API_KEY` from a local `.env` file only.
A `.env` file exists in the project folder now (copied from
`.env.example` on 2 Dec 17:19 WIB) but it still holds the placeholder,
so a standalone run stops with a clear message until the user pastes
the key from the CoinGecko email into it. The key must never go into
git, logs, or chat. `.env` is gitignored from the first commit.

### Round 3: Dec 3 morning run, 3 Dec 2026 08:00 WIB

Fresh daily briefing via the CoinGecko connector surrogate (no key in
files). 20 tokens scored: 8 WATCH, 2 CAUTION, 10 SKIP. Run took 232
seconds. Top WATCH: STONK 91, USELESS 91, SI 91, JOB 91 (new in the
top list), CATE 86, Warren 83, CLAUDIA 82 (down from 91), TRUMP 82.
New CAUTION: Jellykit 62 (+1572.3% in 24h), BUFFETT 52 (-94%).
mihao fell out of the top list.

**Solana RPC still blocked.** All 40 on-chain checks failed with the
same egress error as round 2 (`Tunnel connection failed: 403
Forbidden`), so every token again scored neutral on authority and
holder spread and the briefing flags it. The holder layer still has no
live proof. The CoinGecko half of the run is healthy.

Outputs: `output/briefing-2026-12-03-0100.json`,
`output/briefing-2026-12-03-0100.md`, `output/dashboard.html`
(regenerated).

## What is still missing

1. **Live holder proof.** One clean live run when the Solana RPC tunnel
   is open again (see above). Until then the holder layer is
   implemented, tested, and honest about failed checks, but has no live
   holder numbers in a briefing.
2. **Dashboard server.** The dashboard is a static page regenerated each
   run. Next: a tiny local server or a scheduled run that refreshes it,
   plus a history view of past briefings.
3. **Daily run.** No cron yet. A daily run at a fixed morning time would
   produce one briefing per day for the demo.
4. **Demo video.** Max 3 minutes, showing a live run, the briefing, and
   the dashboard. Record after the live holder proof lands.
5. **Public GitHub repo and submission.** Repo not created yet, nothing
   pushed. Before pushing: confirm no key in any file, keep `.env`
   gitignored, keep the "Data by Coingecko API" credit on every screen.
   Submit on Superteam Earn by 15 Dec 2026 23:59 UTC.
