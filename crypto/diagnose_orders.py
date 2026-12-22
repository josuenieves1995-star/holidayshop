"""Read-only: dump every bot order (closed and open) for the given accounts as CSV."""
import csv
import sys

from ledger import raw_client, _fetch_orders, _is_bot, _account_of, QueryOrderStatus

accts = set(sys.argv[1].split(","))
client = raw_client()
w = csv.writer(sys.stdout)
w.writerow(["state", "account", "client_order_id", "symbol", "side", "type", "status", "qty", "notional",
            "limit", "filled_qty", "filled_avg_price", "submitted_at", "filled_at"])
for state, st in (("closed", QueryOrderStatus.CLOSED), ("open", QueryOrderStatus.OPEN)):
    for o in _fetch_orders(client, st, nested=False):
        if _is_bot(o.get("client_order_id")) and _account_of(o["client_order_id"]) in accts:
            w.writerow([state, _account_of(o["client_order_id"]), o["client_order_id"], o["symbol"], o["side"],
                        o.get("type"), o.get("status"), o.get("qty"), o.get("notional"), o.get("limit_price"),
                        o.get("filled_qty"), o.get("filled_avg_price"), o.get("submitted_at"), o.get("filled_at")])
