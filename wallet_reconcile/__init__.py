"""wallet_reconcile — turn wallet-tracker alerts into reconciled holdings.

Public API:

    from wallet_reconcile import parse_messages, derive_holdings, render_report

    events, unparsed = parse_messages(alert_dicts)
    holdings = derive_holdings(events)          # list[HoldingRecord]
    print(render_report(events, unparsed))      # human-readable report
"""

from .parser import WalletEvent, parse_message, parse_messages
from .holdings import (
    EXITED,
    HOLDING,
    UNKNOWN,
    HoldingRecord,
    cost_basis,
    derive_holdings,
    holder_amount_value,
    status_label,
    wallet_holding_status,
)
from .report import render_report

__all__ = [
    "WalletEvent",
    "parse_message",
    "parse_messages",
    "HoldingRecord",
    "derive_holdings",
    "cost_basis",
    "wallet_holding_status",
    "holder_amount_value",
    "status_label",
    "render_report",
    "HOLDING",
    "EXITED",
    "UNKNOWN",
]

__version__ = "0.1.0"
