"""Runnable demo — no API keys, no network, no LLM. Just: python demo.py

Feeds a handful of synthetic wallet-tracker alerts through the pipeline and
prints the reconciled holdings + cost basis. Everything below is fabricated:
fake wallet names, fake addresses, fake tokens.

Watch `rotator_rick`: he buys PONZI, sells 100%, then buys again. Netting
buys-vs-sells would call him "flat" — the reconciler correctly reports
"rebought / still holding", which is the whole point.
"""

from wallet_reconcile import parse_messages, render_report, derive_holdings, HOLDING

# Each alert is what a tracker bot actually posts — messy markdown. The library
# turns it into structured state. (Addresses/tokens here are all made up.)
SAMPLE_ALERTS = [
    # alpha_hunter accumulates PONZI across two buys at different market caps.
    {"timestamp": 101, "text": (
        "🆕🟢 [BUY PONZI](https://etherscan.io/tx/0x01) (ETHEREUM)\n"
        "[**alpha_hunter**](https://etherscan.io/address/0xa1000000000000000000000000000000000000a1) "
        "swapped **1.6** ($4,000) [**ETH**] for **400.0M** ($4,000) [**PONZI**]\n"
        "✊Holds: 400.0M (0.80%)\n"
        "🔗 **#PONZI** | **MC**: $1.0M | @$0.00001\n"
        "`0x1111111111111111111111111111111111111111`")},
    {"timestamp": 102, "text": (
        "🟢 [BUY PONZI](https://etherscan.io/tx/0x02) (ETHEREUM)\n"
        "[**alpha_hunter**](https://etherscan.io/address/0xa1000000000000000000000000000000000000a1) "
        "swapped **1.5** ($4,000) [**ETH**] for **200.0M** ($4,000) [**PONZI**]\n"
        "✊Holds: 600.0M (1.20%)\n"
        "🔗 **#PONZI** | **MC**: $2.0M | @$0.00002\n"
        "`0x1111111111111111111111111111111111111111`")},

    # paperhands_pete buys MOON, then trims half at a profit (still holding).
    {"timestamp": 103, "text": (
        "🆕🟢 [BUY MOON](https://etherscan.io/tx/0x03) (ETHEREUM)\n"
        "[**paperhands_pete**](https://etherscan.io/address/0xb2000000000000000000000000000000000000b2) "
        "swapped **4.0** ($10,000) [**ETH**] for **2.0M** ($10,000) [**MOON**]\n"
        "✊Holds: 2.0M (0.50%)\n"
        "🔗 **#MOON** | **MC**: $5.0M | @$0.005\n"
        "`0x2222222222222222222222222222222222222222`")},
    {"timestamp": 104, "text": (
        "🔴 [SELL MOON](https://etherscan.io/tx/0x04) (ETHEREUM)\n"
        "[**paperhands_pete**](https://etherscan.io/address/0xb2000000000000000000000000000000000000b2) "
        "swapped **1.0M** ($6,000) [**MOON**] for **2.4** ($6,000) [**ETH**]\n"
        "➖Sold: 50%\n"
        "📈PnL: **$+1,000** (+16%)\n"
        "✊Holds: 1.0M (0.25%)\n"
        "🔗 **#MOON** | **MC**: $6.0M\n"
        "`0x2222222222222222222222222222222222222222`")},

    # rotator_rick: buy → sell 100% → buy again. The reentry case.
    {"timestamp": 105, "text": (
        "🆕🟢 [BUY PONZI](https://etherscan.io/tx/0x05) (ETHEREUM)\n"
        "[**rotator_rick**](https://etherscan.io/address/0xc3000000000000000000000000000000000000c3) "
        "swapped **0.8** ($2,000) [**ETH**] for **200.0M** ($2,000) [**PONZI**]\n"
        "✊Holds: 200.0M (0.40%)\n"
        "🔗 **#PONZI** | **MC**: $1.0M | @$0.00001\n"
        "`0x1111111111111111111111111111111111111111`")},
    {"timestamp": 106, "text": (
        "🔴 [SELL PONZI](https://etherscan.io/tx/0x06) (ETHEREUM)\n"
        "[**rotator_rick**](https://etherscan.io/address/0xc3000000000000000000000000000000000000c3) "
        "swapped **200.0M** ($2,500) [**PONZI**] for **1.0** ($2,500) [**ETH**]\n"
        "➖Sold: 100%\n"
        "📈PnL: **$+500** (+25%)\n"
        "✊Holds: 0.00 (0.00%)\n"
        "🔗 **#PONZI** | **MC**: $1.25M\n"
        "`0x1111111111111111111111111111111111111111`")},
    {"timestamp": 107, "text": (
        "🟢 [BUY PONZI](https://etherscan.io/tx/0x07) (ETHEREUM)\n"
        "[**rotator_rick**](https://etherscan.io/address/0xc3000000000000000000000000000000000000c3) "
        "swapped **1.2** ($3,000) [**ETH**] for **200.0M** ($3,000) [**PONZI**]\n"
        "✊Holds: 200.0M (0.40%)\n"
        "🔗 **#PONZI** | **MC**: $1.5M | @$0.000015\n"
        "`0x1111111111111111111111111111111111111111`")},

    # exit_liz buys MOON then dumps it all at a loss — fully exited.
    {"timestamp": 108, "text": (
        "🆕🟢 [BUY MOON](https://etherscan.io/tx/0x08) (ETHEREUM)\n"
        "[**exit_liz**](https://etherscan.io/address/0xd4000000000000000000000000000000000000d4) "
        "swapped **2.0** ($5,000) [**ETH**] for **1.0M** ($5,000) [**MOON**]\n"
        "✊Holds: 1.0M (0.25%)\n"
        "🔗 **#MOON** | **MC**: $5.0M | @$0.005\n"
        "`0x2222222222222222222222222222222222222222`")},
    {"timestamp": 109, "text": (
        "🔴 [SELL MOON](https://etherscan.io/tx/0x09) (ETHEREUM)\n"
        "[**exit_liz**](https://etherscan.io/address/0xd4000000000000000000000000000000000000d4) "
        "swapped **1.0M** ($3,000) [**MOON**] for **1.2** ($3,000) [**ETH**]\n"
        "➖Sold: 100%\n"
        "📉PnL: **$-2,000** (-40%)\n"
        "✊Holds: 0.00 (0.00%)\n"
        "🔗 **#MOON** | **MC**: $3.0M\n"
        "`0x2222222222222222222222222222222222222222`")},

    # Not an alert — surfaced as unparsed, never silently dropped.
    {"timestamp": 110, "text": "gm frens, wagmi 🚀 just here for the vibes"},
]


def main():
    events, unparsed = parse_messages(SAMPLE_ALERTS)
    print(render_report(events, unparsed))
    print()

    # Spell out the reentry detection that flow-netting would miss.
    rick = [r for r in derive_holdings(events)
            if r.wallet_name == "rotator_rick" and r.token_symbol == "PONZI"][0]
    net = rick.buy_usd - rick.sell_usd
    print("-" * 72)
    print(f"rotator_rick / PONZI:  buys={rick.n_buys} sells={rick.n_sells}  "
          f"net_flow={net:+,.0f}")
    print(f"  flow-netting would say: roughly flat")
    print(f"  reconciler says:        {rick.status.upper()} "
          f"(reentry={rick.reentry}) -- still holding after re-buying")


if __name__ == "__main__":
    main()
