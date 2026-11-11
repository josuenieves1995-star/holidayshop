"""Diagnostic: what Alpaca's order history returns for the bot (read-only, places no orders)."""
from collections import Counter
from datetime import datetime, timezone
from alpaca.trading.requests import GetOrdersRequest
from alpaca.trading.enums import QueryOrderStatus
from alpaca.common.enums import Sort
import broker
import ledger

raw = broker.get_raw_client()
calls = []
orig = raw.get_orders
def counted(req):
    r = orig(req)
    calls.append((req.after, req.until, len(r), sum(len(o.get("legs") or []) for o in r)))
    return r
raw.get_orders = counted
orders = ledger._bot_orders(raw)
print(f"window fetch: {len(calls)} requests, {len(orders)} bot orders incl. legs")
for a, u, n, legs in calls:
    print(f"  {a} -> {u}: {n} top-level, {legs} legs")
days = Counter((o.get("submitted_at") or "")[:10] for o in orders if not o.get("_leg"))
print("top-level bot orders by day:", sorted(days.items()))
for sym, acct in (("MU", "A02"), ("NIO", "A03"), ("AMD", "A14"), ("JBLU", "A17")):
    hits = [o for o in orders if o["symbol"] == sym and f"-{acct}-" in o.get("client_order_id", "")]
    print(f"{acct} {sym} in window fetch:", [(o["side"], o["status"], o.get("filled_qty"), o.get("filled_at"), o.get("_leg", False)) for o in hits])
    direct = raw.get_orders(GetOrdersRequest(status=QueryOrderStatus.ALL, symbols=[sym], limit=500,
                                             after=datetime(2026, 11, 4, tzinfo=timezone.utc), nested=True))
    print(f"{acct} {sym} direct query:", [(o["client_order_id"], o["side"], o["status"], o.get("filled_qty"), o.get("submitted_at"), o.get("filled_at")) for o in direct])
print("positions:", sorted((p["symbol"], p["qty"]) for p in raw.get_all_positions() if p["symbol"] in ("MU", "NIO", "AMD", "JBLU", "INTC")))
