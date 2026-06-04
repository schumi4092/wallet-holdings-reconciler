# wallet-holdings-reconciler

**Turn a wallet-tracker bot's buy/sell alerts into a deterministic answer to "which wallets still hold what, and at what cost" — no LLM, no database, no network, just stdlib Python.**

On-chain "wallet tracker" bots (GMGN-style and friends) spam a markdown alert
every time a watched wallet trades. Reading them by eye doesn't scale, and the
obvious shortcut — netting buy USD against sell USD — is *wrong*: a wallet that
sells 100% and then re-buys nets out to "flat" but is clearly holding again.

This library reconciles the flow into current positions by reading the
`Holds: <amount> (<pct>)` snapshot each alert carries *after* the trade, so the
state is read off the latest event rather than inferred from arithmetic.

```
$ python demo.py

CURRENT HOLDINGS  (reconciled from buy/sell flow)
wallets=4  positions=4  holding=3  exited/other=1
========================================================================

paperhands_pete  (0xb200..00b2)  [ETHEREUM]  holding 1/1
    $MOON       round-trip / still holding | holds 1.0M (0.25%) | cost $5.00M MC | @ $0.005 | realized +$1.0K

alpha_hunter  (0xa100..00a1)  [ETHEREUM]  holding 1/1
    $PONZI      new / added | holds 600.0M (1.20%) | cost $1.50M MC | @ $0.0000133

rotator_rick  (0xc300..00c3)  [ETHEREUM]  holding 1/1
    $PONZI      rebought / still holding | holds 200.0M (0.40%) | cost $1.30M MC | @ $0.0000125 | realized +$500

exit_liz  (0xd400..00d4)  [ETHEREUM]  holding 0/1
    $MOON       exited | holds 0.00 (0.00%) | cost $5.00M MC | @ $0.005 | realized -$2.0K

[1 message(s) did not match the alert format]

------------------------------------------------------------------------
rotator_rick / PONZI:  buys=2 sells=1  net_flow=+5,000
  flow-netting would say: roughly flat
  reconciler says:        HOLDING (reentry=True) -- still holding after re-buying
```

## Quick start

```bash
python demo.py            # runnable demo on synthetic alerts — no setup
pip install pytest && python -m pytest   # 15 tests, all synthetic data
```

Zero runtime dependencies (Python 3.10+, stdlib only).

```python
from wallet_reconcile import parse_messages, derive_holdings, render_report

alerts = [{"text": "<one wallet-tracker alert>", "timestamp": 1700000000}, ...]
events, unparsed = parse_messages(alerts)     # markdown -> structured events
holdings = derive_holdings(events)            # list[HoldingRecord]
print(render_report(events, unparsed))        # human-readable report

for h in holdings:
    print(h.wallet_name, h.token_symbol, h.status, h.reentry, h.avg_cost_mc)
```

## How it works

```mermaid
flowchart LR
    A["wallet-tracker alerts<br/>(markdown text)"] --> B["parser.py<br/>regex → WalletEvent"]
    B -. unmatched .-> U["unparsed bucket<br/>(surfaced, not dropped)"]
    B --> C{"action?"}
    C -->|BUY / SELL| D["holdings.py<br/>group by wallet × token"]
    C -->|TRANSFER / APPROVE| K["kept as events"]
    D --> E["latest Holds snapshot<br/>→ status: holding / exited<br/>+ reentry, round-trip"]
    D --> F["buys → cost basis<br/>avg entry MC + price/token"]
    E --> R["report.py<br/>holdings report"]
    F --> R
```

The one idea worth stealing: **status comes from the latest `Holds` snapshot,
cost basis comes from the buys, and the two are computed independently.** That
sidesteps every netting bug (sold-then-rebought, partial exits, round-trips)
because you never reconstruct the position from deltas — the bot already told
you the post-trade balance, you just have to read the *right* one.

Status labels:

| label | meaning |
|---|---|
| `new / added` | latest event is a buy, never sold |
| `trimmed / still holding` | sold some, latest Holds snapshot still > 0 |
| `round-trip / still holding` | bought and sold within the span, still holding |
| `rebought / still holding` | sold then bought again later (the netting trap) |
| `exited` | latest sell reports ~0 holds |

Cost basis per (wallet, token):
- **avg entry MC** — USD-weighted average market cap across the wallet's buys (the meme-native "what cap did they get in at").
- **avg price/token** — total USD spent ÷ total tokens acquired.

## Scope & honest limitations

This is a **parser + reconciler**, not a data pipeline. It deliberately does
**not**:

- **fetch** anything — you supply the alert text (from your own Telegram export, a bot webhook, a log file, wherever). No API keys, no scraping.
- do **on-chain verification** — it trusts the bot's reported `Holds` / `PnL` / `MC`. If the bot's snapshot is stale or missing, status falls back to `unknown` rather than guessing.
- handle **price feeds, FX, or fee accounting** — cost basis is only as precise as the USD/price/MC fields in the alerts.
- **dedup across sources** or merge multiple bots — one feed in, one view out.

The parser targets a **specific family of markdown alert formats** (the
`[BUY SYM](tx) (CHAIN)` / `swapped **A** ($U) … Holds: … MC: …` shape used by
GMGN-style trackers). It's regex-driven and easy to adapt — see the patterns at
the top of [`parser.py`](wallet_reconcile/parser.py) and the worked examples in
[`demo.py`](demo.py). Alerts that don't match are returned in an `unparsed`
list, never silently dropped.

## Background

Extracted and sanitized from the wallet-analysis core of a larger private
Telegram-intelligence pipeline. The reusable *method* (deterministic
reconciliation from snapshot-bearing alerts) is here; the trading-specific parts
(which wallets/KOLs were tracked, the alpha prompts) are not.

## License

MIT — see [LICENSE](LICENSE).
