"""
Read-only bookkeeping check for the crypto bot (places no orders, changes no state).

Builds the account books two ways - from the order cache the bot uses (state/orders_cache.json,
copied first so it is never touched) and from Alpaca's full order history - and compares them
with each other and with the coins the Alpaca account actually holds. Prints a report.

    python diagnose.py
"""
import json
import os
import shutil
import tempfile
from collections import defaultdict

import ledger
from ledger import raw_client, account_qty, _fetch_orders, _is_bot, QueryOrderStatus


def build(client, cache_path):
    ledger.ORDER_CACHE = cache_path
    book = ledger.load(client)
    return book


def main():
    client = raw_client()
    tmp = tempfile.mkdtemp()
    cached = os.path.join(tmp, "cached.json")
    empty = os.path.join(tmp, "none.json")
    real = os.path.join(ledger.STATE_DIR, "orders_cache.json")
    has_cache = os.path.exists(real)
    if has_cache:
        shutil.copy(real, cached)
        with open(real, encoding="utf-8") as f:
            c = json.load(f)
        print(f"cache: {len(c.get('closed', []))} closed orders, until {c.get('until')}, "
              f"{len(c.get('open_ids', []))} open ids")
    else:
        print("no order cache in the restored state")

    print("\n== books from Alpaca's full order history ==")
    full = build(client, empty)
    print("\n== books from the cache ==")
    book = build(client, cached) if has_cache else full

    # orders: full history vs cache
    all_closed = {o["id"]: o for o in _fetch_orders(client, QueryOrderStatus.CLOSED, nested=False)
                  if _is_bot(o.get("client_order_id")) and float(o.get("filled_qty") or 0) > 0}
    if has_cache:
        with open(cached, encoding="utf-8") as f:
            cc = {o["id"]: o for o in json.load(f).get("closed", [])}
        missing = [o for oid, o in all_closed.items() if oid not in cc]
        differ = [(o, cc[oid]) for oid, o in all_closed.items() if oid in cc and
                  (str(cc[oid].get("filled_qty")) != str(o.get("filled_qty")) or cc[oid].get("status") != o.get("status"))]
        print(f"\nfilled bot orders at Alpaca: {len(all_closed)} | missing from cache: {len(missing)} | "
              f"cached with a different fill/status: {len(differ)}")
        for o in sorted(missing, key=lambda x: x.get("submitted_at") or "")[:40]:
            print(f"  MISSING {o['client_order_id']} {o['symbol']} {o['side']} {o['status']} qty {o.get('filled_qty')} "
                  f"submitted {o.get('submitted_at')} filled {o.get('filled_at')} type {o.get('type')}")
        for o, c in differ[:20]:
            print(f"  DIFFERS {o['client_order_id']} alpaca {o['status']} {o.get('filled_qty')} | cache {c.get('status')} {c.get('filled_qty')}")

    # accounts: cache vs full
    print("\n| Account | cash (cache) | cash (full) | holding (cache) | holding (full) |")
    diffs = 0
    for a in sorted(full.accounts):
        fa, ca = full.accounts[a], book.accounts[a]
        fh, ch = full.holdings.get(a), book.holdings.get(a)
        same = abs(fa.cash - ca.cash) < 0.01 and (fh is None) == (ch is None) and (fh is None or abs(fh.qty - ch.qty) < 1e-9)
        if not same:
            diffs += 1
            print(f"| {a} | {ca.cash:.2f} | {fa.cash:.2f} | {ch.symbol + ' ' + format(ch.qty, '.6f') if ch else '-'} | "
                  f"{fh.symbol + ' ' + format(fh.qty, '.6f') if fh else '-'} |")
    print(f"accounts that differ: {diffs}")

    # coins: books vs Alpaca
    held = account_qty(client)
    for name, b in (("full", full), ("cache", book)):
        want = defaultdict(float)
        for h in b.holdings.values():
            want[h.symbol] += h.qty
        print(f"\ncoins, books ({name}) vs Alpaca:")
        for sym in sorted(set(want) | set(held)):
            print(f"  {sym}: books {want[sym]:.6f} | Alpaca {held.get(sym, 0):.6f} | diff {held.get(sym, 0) - want[sym]:+.6f}")
        print(f"  dropped (coins missing at Alpaca): {[(h.account, h.symbol, round(h.cost, 2)) for h in b.dropped]}")
    acct = client.get_account()
    print(f"\nAlpaca account: equity {acct.get('equity')} cash {acct.get('cash')} | "
          f"books (full) cash total {sum(a.cash for a in full.accounts.values()):.2f}")


if __name__ == "__main__":
    main()
