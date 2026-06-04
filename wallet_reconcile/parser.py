"""Parse a wallet-tracker bot's markdown alerts into structured events.

Many on-chain "wallet tracker" bots (GMGN-style and similar) post a markdown
alert every time a watched wallet buys, sells, transfers, or approves a token.
The alerts are human-readable but not machine-readable. This module turns each
alert into a typed `WalletEvent` with regex — no LLM, no network, pure stdlib.

Expected alert layout (one message):

    🆕🟢 [BUY KISHU](https://etherscan.io/tx/0x…) (ETHEREUM)
    [**whale_alpha**](https://etherscan.io/address/0x…) swapped **1.0** ($5,000)
        [**ETH**] for **120.0M** ($5,000) [**KISHU**]
    ✊Holds: 120.0M (3.45%)
    🔗 **#KISHU** | **MC**: $1.2M
    `0x1111111111111111111111111111111111111111`

    🔴 [SELL KISHU](https://…/tx/0x…) (ETHEREUM)
    [**whale_alpha**](https://…/address/0x…) swapped … for …
    ➖Sold: 40%
    📉PnL: **$-120** (-2.4%)
    ✊Holds: 72.0M (2.0%)

Anything that doesn't match the header pattern is reported as unparsed rather
than silently dropped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# Regex — match the markdown alert layout (see module docstring for samples).
# ---------------------------------------------------------------------------

_HEADER_RE = re.compile(
    r"(?P<emoji>🔴|🆕🟢|🟢|💸|🆗|🔄)?\s*"
    r"\[(?P<action>BUY|SELL|TRANSFER|APPROVE|SWAP)"
    r"(?:\s+(?P<symbol>[^\]]+))?\]\([^)]+\)"
    r"(?:\s+\((?P<chain>[A-Z]+)\)|\s+on\s+(?P<venue>[A-Z0-9_ -]+))"
)
# Wallet link can appear name-first or address-first depending on the bot.
_WALLET_NAME_FIRST_RE = re.compile(
    r"\[\*\*(?P<name>[^*]+)\*\*\]\("
    r"https?://[^)]+/(?:address|account)/(?P<addr>[A-Za-z0-9]{32,64})"
)
_WALLET_ADDR_FIRST_RE = re.compile(
    r"\[[^\]]+\]\("
    r"https?://[^)]+/(?:address|account)/(?P<addr>[A-Za-z0-9]{32,64})[^)]*\)"
    r"\s+\*\*(?P<name>[^*]+)\*\*"
)
_TRANSFER_COUNTERPARTY_RE = re.compile(
    r"\[\*\*(?P<from_name>[^*]+)\*\*\]\("
    r"https?://[^)]+/(?:address|account)/(?P<from_addr>[A-Za-z0-9]{32,64})[^)]*\)"
    r"\s+transferred to multiple accounts",
    re.I,
)
_CA_TAIL_RE = re.compile(r"`(0x[a-fA-F0-9]{40})`")          # EVM contract address
_SOL_CA_RE = re.compile(r"`(?P<ca>[1-9A-HJ-NP-Za-km-z]{32,44})`")  # Solana base58
_FOOTER_SYMBOL_RE = re.compile(r"\*\*#(?P<symbol>[A-Za-z0-9_$.\-]+)\*\*")
_PRICE_RE = re.compile(r"@\$(?P<price>[\d,]+(?:\.\d+)?)")
_SWAP_USD_RE = re.compile(r"swapped\s+\*\*[\d,.]+\*\*\s+\(\$(?P<u1>[\d,]+(?:\.\d+)?)\)")
_TRANSFER_USD_RE = re.compile(
    r"transferred[\s\S]*?\*\*[\d,.]+\*\*\s+\(\$(?P<usd>[\d,]+(?:\.\d+)?)\)", re.I)
_SOLD_RE = re.compile(r"Sold:\s*(?P<pct>\d+(?:\.\d+)?)%")
_PNL_RE = re.compile(
    r"PnL[^$]*?\*\*\$(?P<sign>-?\+?)(?P<amt>[\d,]+(?:\.\d+)?)\*\*"
    r"\s*\((?P<psign>-?\+?)(?P<pct>[\d.]+)%\)")
_HOLDS_RE = re.compile(r"Holds:\s*(?P<amt>[\d.,]+[KMBkmb]?)\s*\((?P<pct>[\d.]+)%\)")
_MC_RE = re.compile(r"\*\*MC\*\*:\s*\$(?P<amt>[\d,]+(?:\.\d+)?)(?P<unit>[KMB])?")
_SEEN_RE = re.compile(r"\*\*Seen\*\*:\s*(?P<seen>[^:|\[]+?):\s*\[")

# Venues that imply a chain when the header says "… on VENUE" instead of "(CHAIN)".
_SOLANA_VENUES = {"JUPITER", "RAYDIUM", "ORCA", "PUMPFUN", "METEORA"}


@dataclass
class WalletEvent:
    """One parsed wallet-tracker alert."""
    timestamp: int = 0
    date: str = ""
    action: str = ""          # BUY / SELL / TRANSFER / APPROVE / SWAP
    chain: str = ""
    wallet_name: str = ""
    wallet_addr: str = ""
    token_symbol: str = ""
    token_ca: str = ""
    usd_value: float = 0.0
    sold_pct: float = 0.0
    pnl_usd: float = 0.0
    pnl_pct: float = 0.0
    has_pnl: bool = False
    holds_amount: str = ""
    holds_pct: float = 0.0
    mc_usd: float = 0.0
    price_usd: float = 0.0
    seen_age: str = ""
    transfer_from_name: str = ""
    transfer_from_addr: str = ""
    transfer_direction: str = ""   # "IN" when the tracked wallet receives
    is_first_buy: bool = False     # 🆕🟢 marks a wallet's first-ever buy


def _usd_to_float(amt_str: str, unit: str = "") -> float:
    try:
        v = float(amt_str.replace(",", ""))
    except ValueError:
        return 0.0
    return v * {"K": 1e3, "M": 1e6, "B": 1e9}.get(unit or "", 1.0)


def _msg_timestamp(msg: dict) -> int:
    """Epoch seconds from an explicit `timestamp`, else parsed from `date`.
    Naive datetimes are assumed UTC."""
    raw_ts = msg.get("timestamp")
    if raw_ts not in (None, ""):
        try:
            return int(float(raw_ts))
        except (TypeError, ValueError):
            pass
    raw_date = msg.get("date")
    if not raw_date:
        return 0
    if isinstance(raw_date, datetime):
        dt = raw_date
    else:
        text = str(raw_date).strip()
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            try:
                dt = datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S")
            except ValueError:
                return 0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def parse_message(msg: dict) -> WalletEvent | None:
    """Parse one alert dict (`{"text", "date"?, "timestamp"?}`).
    Returns None if the text isn't a recognizable alert."""
    text = (msg.get("text") or "").strip()
    if not text:
        return None

    header = _HEADER_RE.search(text)
    if not header:
        return None

    action = header.group("action")
    chain = header.group("chain")
    if not chain:
        venue = (header.group("venue") or "").upper()
        chain = "SOLANA" if venue in _SOLANA_VENUES else (venue or "UNKNOWN")

    wallet = _WALLET_ADDR_FIRST_RE.search(text) or _WALLET_NAME_FIRST_RE.search(text)
    if not wallet:
        return None

    addr = wallet.group("addr")
    ev = WalletEvent(
        timestamp=_msg_timestamp(msg),
        date=msg.get("date") or "",
        action=action,
        chain=chain,
        wallet_name=wallet.group("name").strip(),
        wallet_addr=addr.lower() if addr.startswith("0x") else addr,
        token_symbol=(header.group("symbol") or "").strip(),
        is_first_buy=header.group("emoji") == "🆕🟢",
    )

    if not ev.token_symbol:
        fm = _FOOTER_SYMBOL_RE.search(text)
        if fm:
            ev.token_symbol = fm.group("symbol").lstrip("$")

    # Subject token contract address — the last backtick block on its own line.
    ca_matches = _CA_TAIL_RE.findall(text)
    if ca_matches:
        ev.token_ca = ca_matches[-1].lower()
    elif chain == "SOLANA":
        sol_matches = _SOL_CA_RE.findall(text)
        if sol_matches:
            ev.token_ca = sol_matches[-1]

    if action in {"BUY", "SELL", "SWAP"}:
        um = _SWAP_USD_RE.search(text)
        if um:
            ev.usd_value = _usd_to_float(um.group("u1"))
    elif action == "TRANSFER":
        um = _TRANSFER_USD_RE.search(text)
        if um:
            ev.usd_value = _usd_to_float(um.group("usd"))
        tm = _TRANSFER_COUNTERPARTY_RE.search(text)
        if tm:
            ev.transfer_from_name = tm.group("from_name")
            from_addr = tm.group("from_addr")
            ev.transfer_from_addr = from_addr.lower() if from_addr.startswith("0x") else from_addr
            ev.transfer_direction = "IN"
    # APPROVE carries no USD value.

    sm = _SOLD_RE.search(text)
    if sm:
        ev.sold_pct = float(sm.group("pct"))

    pm = _PNL_RE.search(text)
    if pm:
        ev.pnl_usd = (-1.0 if pm.group("sign") == "-" else 1.0) * float(pm.group("amt").replace(",", ""))
        ev.pnl_pct = (-1.0 if pm.group("psign") == "-" else 1.0) * float(pm.group("pct"))
        ev.has_pnl = True

    hm = _HOLDS_RE.search(text)
    if hm:
        ev.holds_amount = hm.group("amt")
        ev.holds_pct = float(hm.group("pct"))

    mm = _MC_RE.search(text)
    if mm:
        ev.mc_usd = _usd_to_float(mm.group("amt"), mm.group("unit") or "")

    pr = _PRICE_RE.search(text)
    if pr:
        ev.price_usd = _usd_to_float(pr.group("price"))

    seen = _SEEN_RE.search(text)
    if seen:
        ev.seen_age = seen.group("seen").strip()

    return ev


def parse_messages(messages: list[dict]) -> tuple[list[WalletEvent], list[str]]:
    """Parse a batch. Returns (events, unparsed) where `unparsed` holds the raw
    text of anything that didn't match — surfaced, never silently dropped."""
    events: list[WalletEvent] = []
    unparsed: list[str] = []
    for m in messages:
        ev = parse_message(m)
        if ev is None:
            raw = (m.get("text") or "").strip()
            if raw:
                unparsed.append(f"[{(m.get('date') or '')[:19]}] {raw[:400]}")
            continue
        events.append(ev)
    return events, unparsed
