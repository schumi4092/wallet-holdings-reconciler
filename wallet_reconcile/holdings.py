"""Reconcile a stream of buy/sell events into current positions.

A wallet tracker only ever reports *flows* ("wallet X bought/sold token Y").
The question you actually care about — "what does wallet X hold *right now*, and
at what cost?" — has to be reconstructed. Naively netting buys against sells is
wrong: a wallet that sells 100% then re-buys nets out to "flat" on paper but is
clearly holding again.

The trick: every alert carries a `Holds: <amount> (<pct>)` snapshot of the
position *after* that trade. So the current status is read off the
chronologically **latest** event for each (wallet, token) pair, not inferred
from flow arithmetic. This module is pure, deterministic, and dependency-free.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

from .parser import WalletEvent

HOLDING = "holding"
EXITED = "exited"
UNKNOWN = "unknown"

_HOLD_AMOUNT_RE = re.compile(r"^([-+]?\d+(?:\.\d+)?)([KMBkmb]?)$")


def holder_amount_value(value) -> float:
    """Parse a hold amount string ('0.00' / '500K' / '1.2M') to a float."""
    raw = str(value or "").strip().replace(",", "")
    if not raw:
        return 0.0
    m = _HOLD_AMOUNT_RE.match(raw)
    if not m:
        return 0.0
    mult = {"": 1.0, "K": 1e3, "M": 1e6, "B": 1e9}
    return float(m.group(1)) * mult.get((m.group(2) or "").upper(), 1.0)


def wallet_holding_status(latest: WalletEvent) -> tuple[str, str]:
    """Infer whether a wallet still holds a token after its latest event.

    `latest` must be the chronologically last BUY/SELL for one (wallet, token)
    pair. Returns (status, reason) with status in HOLDING / EXITED / UNKNOWN.
    """
    if latest.action == "BUY":
        return HOLDING, "latest_buy"
    if latest.action == "SELL":
        holds_value = holder_amount_value(latest.holds_amount)
        if latest.sold_pct >= 99.5:
            return EXITED, "sold_nearly_all"
        if latest.holds_pct > 0 or holds_value > 0:
            return HOLDING, "sell_reports_holds"
        if latest.holds_amount and holds_value <= 0:
            return EXITED, "sell_reports_zero_holds"
        if 0 < latest.sold_pct < 99.5:
            return HOLDING, "partial_sell"
        return UNKNOWN, "sell_without_holds_snapshot"
    return UNKNOWN, (latest.action or "unknown").lower()


def wallet_key(ev: WalletEvent) -> str:
    return ev.wallet_addr or ev.wallet_name or "unknown"


def token_key(ev: WalletEvent) -> str:
    return ev.token_ca or f"symbol:{ev.token_symbol}"


@dataclass
class HoldingRecord:
    """Reconciled current position for one (wallet, token) pair."""
    wallet_name: str = ""
    wallet_addr: str = ""
    chain: str = ""
    token_symbol: str = ""
    token_ca: str = ""
    status: str = ""
    status_reason: str = ""
    holds_amount: str = ""
    holds_pct: float = 0.0
    sold_pct: float = 0.0
    realized_pnl: float = 0.0
    buy_usd: float = 0.0
    sell_usd: float = 0.0
    n_buys: int = 0
    n_sells: int = 0
    round_trip: bool = False   # bought and sold within the span
    reentry: bool = False      # sold, then bought again later
    first_ts: int = 0
    last_ts: int = 0
    last_action: str = ""
    mc_usd: float = 0.0
    avg_cost_price: float = 0.0   # total buy USD / total tokens bought
    avg_cost_mc: float = 0.0      # USD-weighted average entry market cap


def _latest_pnl_event(evs: list[WalletEvent]) -> WalletEvent | None:
    """Realized PnL in these feeds is a cumulative wallet/token snapshot, not a
    per-sell delta — so the latest snapshot is the realized total."""
    with_pnl = [e for e in evs if e.has_pnl]
    return max(with_pnl, key=lambda e: e.timestamp) if with_pnl else None


def cost_basis(buys: list[WalletEvent]) -> tuple[float, float]:
    """(avg_cost_price, avg_cost_mc) from a wallet's BUY events.

    - avg_cost_price: total USD spent / total tokens acquired = true average
      cost per token, over buys that report a unit price.
    - avg_cost_mc: USD-weighted average entry market cap.
    Either is 0.0 when the underlying field is absent on every buy.
    """
    priced = [e for e in buys if e.price_usd and e.usd_value]
    cost_tokens = sum(e.usd_value / e.price_usd for e in priced)
    cost_usd = sum(e.usd_value for e in priced)
    avg_cost_price = (cost_usd / cost_tokens) if cost_tokens else 0.0

    mc_buys = [e for e in buys if e.mc_usd and e.usd_value]
    mc_weight = sum(e.usd_value for e in mc_buys)
    avg_cost_mc = (sum(e.mc_usd * e.usd_value for e in mc_buys) / mc_weight) if mc_weight else 0.0
    return avg_cost_price, avg_cost_mc


def derive_holdings(events: list[WalletEvent]) -> list[HoldingRecord]:
    """Collapse BUY/SELL events into one current-position record per
    (wallet, token), using the latest event's Holds snapshot for status and the
    wallet's buys for cost basis."""
    groups: dict[tuple, list[WalletEvent]] = defaultdict(list)
    for ev in events:
        if ev.action not in {"BUY", "SELL"}:
            continue
        groups[(wallet_key(ev), token_key(ev), ev.chain)].append(ev)

    records: list[HoldingRecord] = []
    for (_wk, _tk, chain), evs in groups.items():
        evs.sort(key=lambda e: e.timestamp)
        latest, first = evs[-1], evs[0]
        buys = [e for e in evs if e.action == "BUY"]
        sells = [e for e in evs if e.action == "SELL"]
        status, reason = wallet_holding_status(latest)

        # reentry: a BUY after the first SELL → sold then re-bought.
        first_sell_ts = min((e.timestamp for e in sells), default=None)
        reentry = first_sell_ts is not None and any(e.timestamp > first_sell_ts for e in buys)

        latest_pnl = _latest_pnl_event(evs)
        avg_cost_price, avg_cost_mc = cost_basis(buys)
        records.append(HoldingRecord(
            wallet_name=latest.wallet_name or first.wallet_name,
            wallet_addr=latest.wallet_addr or first.wallet_addr,
            chain=chain,
            token_symbol=next((e.token_symbol for e in evs if e.token_symbol), ""),
            token_ca=next((e.token_ca for e in evs if e.token_ca), ""),
            status=status,
            status_reason=reason,
            holds_amount=latest.holds_amount,
            holds_pct=latest.holds_pct,
            sold_pct=max((e.sold_pct for e in sells), default=0.0),
            realized_pnl=latest_pnl.pnl_usd if latest_pnl else 0.0,
            buy_usd=sum(e.usd_value for e in buys),
            sell_usd=sum(e.usd_value for e in sells),
            n_buys=len(buys),
            n_sells=len(sells),
            round_trip=bool(buys and sells),
            reentry=reentry,
            first_ts=first.timestamp,
            last_ts=latest.timestamp,
            last_action=latest.action,
            mc_usd=latest.mc_usd or first.mc_usd,
            avg_cost_price=avg_cost_price,
            avg_cost_mc=avg_cost_mc,
        ))
    return records


def status_label(r: HoldingRecord) -> str:
    """Short human label describing the reconciled position."""
    if r.status == HOLDING:
        if r.reentry:
            return "rebought / still holding"
        if r.round_trip:
            return "round-trip / still holding"
        if r.last_action == "SELL":
            return "trimmed / still holding"
        return "new / added"
    if r.status == EXITED:
        return "exited"
    return "unknown"
