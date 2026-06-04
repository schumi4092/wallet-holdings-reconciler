"""Synthetic alert builders for tests. All data is fabricated.

The header emoji and the fist/chart decorations are optional in the parser, so
fixtures here are plain ASCII except where a test specifically checks an emoji.
"""

WALLET_A = "0xa1000000000000000000000000000000000000a1"
WALLET_B = "0xb2000000000000000000000000000000000000b2"
CA_PONZI = "0x1111111111111111111111111111111111111111"
CA_MOON = "0x2222222222222222222222222222222222222222"


def buy(ts, name, addr, sym, ca, usd, holds_amt, holds_pct="0.50",
        mc="$1.0M", price="0.00001", first=False):
    head = "🆕🟢 " if first else ""
    foot = f"**#{sym}** | **MC**: {mc}"
    if price:
        foot += f" | @${price}"
    return {"timestamp": ts, "text": (
        f"{head}[BUY {sym}](https://etherscan.io/tx/0x{ts}) (ETHEREUM)\n"
        f"[**{name}**](https://etherscan.io/address/{addr}) "
        f"swapped **1.0** (${usd}) [**ETH**] for **{holds_amt}** (${usd}) [**{sym}**]\n"
        f"Holds: {holds_amt} ({holds_pct}%)\n"
        f"{foot}\n"
        f"`{ca}`")}


def sell(ts, name, addr, sym, ca, usd, sold_pct, holds_amt, holds_pct,
         pnl_usd=0, pnl_pct=0, mc="$1.0M"):
    lines = [
        f"[SELL {sym}](https://etherscan.io/tx/0x{ts}) (ETHEREUM)",
        f"[**{name}**](https://etherscan.io/address/{addr}) "
        f"swapped **{holds_amt}** (${usd}) [**{sym}**] for **1.0** (${usd}) [**ETH**]",
        f"Sold: {sold_pct}%",
    ]
    if pnl_usd:
        s = "+" if pnl_usd >= 0 else "-"
        ps = "+" if pnl_pct >= 0 else "-"
        lines.append(f"PnL: **${s}{abs(pnl_usd)}** ({ps}{abs(pnl_pct)}%)")
    lines.append(f"Holds: {holds_amt} ({holds_pct}%)")
    lines.append(f"**#{sym}** | **MC**: {mc}")
    lines.append(f"`{ca}`")
    return {"timestamp": ts, "text": "\n".join(lines)}
