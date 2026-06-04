"""Render reconciled holdings as a readable text report."""

from __future__ import annotations

import math
from collections import defaultdict

from .holdings import HOLDING, HoldingRecord, derive_holdings, status_label
from .parser import WalletEvent


def fmt_usd(v: float) -> str:
    a = abs(v)
    sign = "-" if v < 0 else ""
    if a >= 1_000_000:
        return f"{sign}${a/1_000_000:.2f}M"
    if a >= 1_000:
        return f"{sign}${a/1_000:.1f}K"
    return f"{sign}${a:,.0f}"


def fmt_signed_usd(v: float) -> str:
    return f"{'+' if v >= 0 else '-'}{fmt_usd(abs(v))}"


def fmt_price(v: float) -> str:
    """Per-token price in decimal (no sci notation), ~3 significant figures, so
    tiny meme prices read as $0.0000133 rather than $0 or $1.33e-05."""
    if v <= 0:
        return "?"
    if v >= 1:
        return f"${v:,.2f}"
    digits = max(2, 2 - int(math.floor(math.log10(v))))
    return "$" + f"{v:.{digits}f}".rstrip("0").rstrip(".")


def short_addr(addr: str) -> str:
    if not addr or len(addr) < 10:
        return addr or "?"
    return f"{addr[:6]}..{addr[-4:]}"


def _wallet_rank(items: list[HoldingRecord]) -> tuple[int, float]:
    holding = sum(1 for r in items if r.status == HOLDING)
    return holding, sum(r.buy_usd + r.sell_usd for r in items)


def render_report(events: list[WalletEvent], unparsed: list[str] | None = None,
                  max_wallets: int = 50) -> str:
    """Build a wallet-centric holdings report from parsed events."""
    records = derive_holdings(events)
    if not records:
        return "No buy/sell events to reconcile."

    by_wallet: dict[str, list[HoldingRecord]] = defaultdict(list)
    for r in records:
        by_wallet[r.wallet_addr or r.wallet_name].append(r)
    ranked = sorted(by_wallet.values(), key=_wallet_rank, reverse=True)

    total_holding = sum(1 for r in records if r.status == HOLDING)
    total_exited = sum(1 for r in records if r.status != HOLDING)

    out: list[str] = []
    out.append("CURRENT HOLDINGS  (reconciled from buy/sell flow)")
    out.append(
        f"wallets={len(by_wallet)}  positions={len(records)}  "
        f"holding={total_holding}  exited/other={total_exited}"
    )
    out.append("=" * 72)

    for items in ranked[:max_wallets]:
        items.sort(key=lambda r: (r.status != HOLDING, -(r.buy_usd + r.sell_usd)))
        head = items[0]
        holding_n = sum(1 for r in items if r.status == HOLDING)
        out.append("")
        out.append(f"{head.wallet_name or '?'}  ({short_addr(head.wallet_addr)})  "
                   f"[{head.chain}]  holding {holding_n}/{len(items)}")
        for r in items:
            tags = [status_label(r)]
            if r.holds_amount:
                tags.append(f"holds {r.holds_amount} ({r.holds_pct:.2f}%)")
            if r.avg_cost_mc:
                tags.append(f"cost {fmt_usd(r.avg_cost_mc)} MC")
            if r.avg_cost_price:
                tags.append(f"@ {fmt_price(r.avg_cost_price)}")
            if r.realized_pnl:
                tags.append(f"realized {fmt_signed_usd(r.realized_pnl)}")
            out.append(f"    ${r.token_symbol or '?':<10} {' | '.join(tags)}")

    if len(ranked) > max_wallets:
        out.append("")
        out.append(f"… {len(ranked) - max_wallets} lower-priority wallets omitted")

    if unparsed:
        out.append("")
        out.append(f"[{len(unparsed)} message(s) did not match the alert format]")

    return "\n".join(out)
