"""Cost-basis tests."""

from wallet_reconcile import cost_basis
from wallet_reconcile.parser import WalletEvent


def _buy(usd, price, mc):
    return WalletEvent(action="BUY", usd_value=usd, price_usd=price, mc_usd=mc)


def test_weighted_avg_price_and_mc():
    # $4,000 @ $0.00001 (400M tokens) + $4,000 @ $0.00002 (200M tokens)
    buys = [_buy(4000, 0.00001, 1_000_000), _buy(4000, 0.00002, 2_000_000)]
    price, mc = cost_basis(buys)
    # total $8,000 / 600M tokens = $0.00001333...
    assert abs(price - 8000 / 600_000_000) < 1e-12
    # USD-weighted MC: (1M*4000 + 2M*4000) / 8000 = 1.5M
    assert abs(mc - 1_500_000) < 1


def test_missing_fields_zero():
    price, mc = cost_basis([_buy(5000, 0, 0)])
    assert price == 0.0 and mc == 0.0


def test_partial_fields():
    buys = [_buy(100, 0.002, 0), _buy(100, 0, 5_000_000)]
    price, mc = cost_basis(buys)
    assert abs(price - 0.002) < 1e-12   # only the priced buy
    assert abs(mc - 5_000_000) < 1      # only the mc buy


def test_no_buys():
    assert cost_basis([]) == (0.0, 0.0)
