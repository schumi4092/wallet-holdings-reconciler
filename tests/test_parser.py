"""Parsing tests — markdown alert -> structured WalletEvent."""

from helpers import WALLET_A, CA_PONZI, buy, sell

from wallet_reconcile import parse_message, parse_messages


def test_parse_buy_fields():
    ev = parse_message(buy(100, "alpha", WALLET_A, "PONZI", CA_PONZI,
                           4000, "400.0M", holds_pct="0.80",
                           mc="$1.0M", price="0.00001", first=True))
    assert ev is not None
    assert ev.action == "BUY"
    assert ev.chain == "ETHEREUM"
    assert ev.wallet_name == "alpha"
    assert ev.wallet_addr == WALLET_A
    assert ev.token_symbol == "PONZI"
    assert ev.token_ca == CA_PONZI
    assert ev.usd_value == 4000
    assert ev.holds_amount == "400.0M"
    assert ev.holds_pct == 0.80
    assert ev.mc_usd == 1_000_000
    assert ev.price_usd == 0.00001
    assert ev.is_first_buy is True


def test_parse_sell_pnl_and_sold():
    ev = parse_message(sell(200, "alpha", WALLET_A, "PONZI", CA_PONZI,
                            2500, sold_pct=100, holds_amt="0.00", holds_pct="0.00",
                            pnl_usd=500, pnl_pct=25))
    assert ev.action == "SELL"
    assert ev.sold_pct == 100
    assert ev.has_pnl is True
    assert ev.pnl_usd == 500
    assert ev.pnl_pct == 25


def test_parse_negative_pnl():
    ev = parse_message(sell(201, "alpha", WALLET_A, "MOON", CA_PONZI,
                            3000, sold_pct=100, holds_amt="0.00", holds_pct="0.00",
                            pnl_usd=-2000, pnl_pct=-40))
    assert ev.pnl_usd == -2000
    assert ev.pnl_pct == -40


def test_non_alert_is_unparsed():
    events, unparsed = parse_messages([
        buy(100, "alpha", WALLET_A, "PONZI", CA_PONZI, 4000, "400.0M"),
        {"timestamp": 101, "text": "gm frens, wagmi"},
        {"timestamp": 102, "text": ""},  # blank: ignored, not 'unparsed'
    ])
    assert len(events) == 1
    assert len(unparsed) == 1
    assert "gm frens" in unparsed[0]


def test_first_buy_emoji_optional():
    # header without the new-buy emoji still parses; just is_first_buy=False
    ev = parse_message(buy(100, "alpha", WALLET_A, "PONZI", CA_PONZI,
                           4000, "400.0M", first=False))
    assert ev is not None
    assert ev.is_first_buy is False
