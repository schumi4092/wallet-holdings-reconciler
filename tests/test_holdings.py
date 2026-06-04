"""Reconciliation tests — the core 'who still holds what' logic."""

from helpers import WALLET_A, CA_PONZI, buy, sell

from wallet_reconcile import (
    EXITED,
    HOLDING,
    derive_holdings,
    parse_messages,
    status_label,
    wallet_holding_status,
)
from wallet_reconcile.parser import parse_message


def _records(msgs):
    events, _ = parse_messages(msgs)
    return derive_holdings(events)


def test_buy_only_is_holding():
    recs = _records([buy(100, "alpha", WALLET_A, "PONZI", CA_PONZI, 4000, "400.0M")])
    assert len(recs) == 1
    assert recs[0].status == HOLDING
    assert recs[0].round_trip is False
    assert status_label(recs[0]) == "new / added"


def test_partial_sell_still_holding():
    recs = _records([
        buy(100, "alpha", WALLET_A, "MOON", CA_PONZI, 10000, "2.0M", holds_pct="0.50"),
        sell(200, "alpha", WALLET_A, "MOON", CA_PONZI, 6000, sold_pct=50,
             holds_amt="1.0M", holds_pct="0.25", pnl_usd=1000, pnl_pct=16),
    ])
    r = recs[0]
    assert r.status == HOLDING
    assert r.round_trip is True
    assert r.n_buys == 1 and r.n_sells == 1
    assert r.realized_pnl == 1000
    assert status_label(r) == "round-trip / still holding"


def test_full_exit():
    recs = _records([
        buy(100, "alpha", WALLET_A, "MOON", CA_PONZI, 5000, "1.0M"),
        sell(200, "alpha", WALLET_A, "MOON", CA_PONZI, 3000, sold_pct=100,
             holds_amt="0.00", holds_pct="0.00", pnl_usd=-2000, pnl_pct=-40),
    ])
    assert recs[0].status == EXITED
    assert status_label(recs[0]) == "exited"


def test_reentry_detected():
    """buy -> sell 100% -> buy again: netting says flat, reconciler says holding."""
    recs = _records([
        buy(100, "rick", WALLET_A, "PONZI", CA_PONZI, 2000, "200.0M"),
        sell(200, "rick", WALLET_A, "PONZI", CA_PONZI, 2500, sold_pct=100,
             holds_amt="0.00", holds_pct="0.00", pnl_usd=500, pnl_pct=25),
        buy(300, "rick", WALLET_A, "PONZI", CA_PONZI, 3000, "200.0M"),
    ])
    r = recs[0]
    assert r.status == HOLDING
    assert r.reentry is True
    assert r.n_buys == 2 and r.n_sells == 1
    assert status_label(r) == "rebought / still holding"


def test_status_sold_nearly_all_is_exited():
    ev = parse_message(sell(100, "a", WALLET_A, "X", CA_PONZI, 100, sold_pct=100,
                            holds_amt="0.00", holds_pct="0.00"))
    status, reason = wallet_holding_status(ev)
    assert status == EXITED and reason == "sold_nearly_all"


def test_event_order_independent():
    """Out-of-order input still reconciles to the latest-by-timestamp state."""
    msgs = [
        buy(300, "rick", WALLET_A, "PONZI", CA_PONZI, 3000, "200.0M"),   # latest
        buy(100, "rick", WALLET_A, "PONZI", CA_PONZI, 2000, "200.0M"),
        sell(200, "rick", WALLET_A, "PONZI", CA_PONZI, 2500, sold_pct=100,
             holds_amt="0.00", holds_pct="0.00"),
    ]
    r = _records(msgs)[0]
    assert r.status == HOLDING      # latest event (ts=300) is a BUY
    assert r.last_action == "BUY"
