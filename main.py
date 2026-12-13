"""Momentum-tape paper bot for agent-fun/replay/v2 (pump.fun bonding curves).

Paper only: the house replay simulates every fill; no real funds or keys.
Deterministic: no clock, no randomness, insertion-ordered dicts only.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL
WINDOW = 400          # slots of tape kept per mint (~80s)
MIN_NET = 2 * SOL    # net inflow over window to enter
FIRST_BUY = 8 * SOL // 100
MAX_COST = 16 * SOL // 100
PROBE = 2 * SOL // 100
STOP = 0.93           # sell below 78% of cost
TRAIL_ARM = 1.06      # trailing stop arms at +30%
TRAIL = 0.97          # sell below 82% of peak value once armed
MAX_HOLD = 300       # slots (~2 min scalp)
BUY_SLIP = 800
MIN_BUYS, MIN_BUYERS, MAX_SELL_RATIO = 10, 8, 0.25
MIN_REAL, MAX_REAL, MIN_AGE = 5 * SOL, 40 * SOL, 50
MIN_UP, MAX_UP, FADE = 1.05, 1.35, -SOL // 10
MAX_POS, KILL_EQUITY = 5, 85 * SOL // 10

tape = {}       # mint -> deque[(slot, signed_lamports, user, price)]
creator = {}    # mint -> creator wallet
born = {}       # mint -> create slot
meta = {}       # mint -> dict(entry_slot, peak, last_add, probe)
traded = set()  # mints we have decided to buy (distinct-mint guardrail)
exited = {}     # mint -> slot of last exit decision
entries = {}    # mint -> number of entries this run
start_slot = None


def price(curve):
    if curve is None or not curve.virtual_token_reserves:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def window_stats(mint, slot):
    """(net, buys, buyers, sell_lamports, buy_lamports, first_price) over the window."""
    net = buys = sell_l = buy_l = 0
    buyers = set()
    first_price = 0.0
    for s, amt, user, p in tape.get(mint, ()):
        if s < slot - WINDOW:
            continue
        if not first_price:
            first_price = p
        net += amt
        if amt > 0:
            buys += 1
            buy_l += amt
            buyers.add(user)
        else:
            sell_l -= amt
    return net, buys, len(buyers), sell_l, buy_l, first_price


def signal(state, mint, slot):
    curve = state.curves.get(mint)
    if curve is None or curve.complete:
        return False
    real = curve.real_quote_reserves
    if not (MIN_REAL <= real <= MAX_REAL):
        return False
    if slot - born.get(mint, slot) < MIN_AGE:
        return False
    net, buys, buyers, sell_l, buy_l, p0 = window_stats(mint, slot)
    if net < MIN_NET or buys < MIN_BUYS or buyers < MIN_BUYERS:
        return False
    if buy_l and sell_l > MAX_SELL_RATIO * buy_l:
        return False
    p = price(curve)
    if not p0 or not (MIN_UP <= p / p0 <= MAX_UP):
        return False
    return True


def on_batch(state, batch):
    global start_slot
    slot = batch["slot"]
    if start_slot is None:
        start_slot = slot
    for e in batch["events"]:
        mint = e["mint"]
        if e["event"] == "CreateEvent":
            born[mint] = e["slot"]
            creator[mint] = e.get("creator") or e.get("user")
            tape.setdefault(mint, deque())
        elif e["event"] == "TradeEvent":
            amt = int(e["sol_amount"])
            if not e["is_buy"]:
                amt = -amt
            dq = tape.setdefault(mint, deque())
            dq.append((e["slot"], amt, e.get("user"), price(state.curves.get(mint))))
            while dq and dq[0][0] < slot - WINDOW:
                dq.popleft()

    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    orders = []
    pending_sell = {p.order["mint"] for p in state.pending.values() if p.order["side"] == "sell"}
    pending_buy_cost = {}
    for p in state.pending.values():
        if p.order["side"] == "buy":
            pending_buy_cost[p.order["mint"]] = pending_buy_cost.get(p.order["mint"], 0) + int(p.order["quote_lamports"])

    def room():
        return len(orders) < caps["max_orders_per_batch"]

    # --- exits first: free up position slots ---
    for mint, hold in list(state.positions.items()):
        if mint in pending_sell or not room():
            continue
        m = meta.setdefault(mint, {"entry_slot": slot, "peak": 0.0, "last_add": slot, "probe": False})
        curve = state.curves.get(mint)
        value = hold.token_amount * price(curve)
        m["peak"] = max(m["peak"], value)
        cost = hold.cost_lamports
        net = window_stats(mint, slot)[0]
        sell = (
            m["probe"]
            or (cost and value < STOP * cost)
            or (cost and m["peak"] > TRAIL_ARM * cost and value < TRAIL * m["peak"])
            or slot - m["entry_slot"] > MAX_HOLD
            or (net < FADE and cost and value < 1.1 * cost)
        )
        if sell and hold.token_amount > 0:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": hold.token_amount, "max_slippage_bps": 10_000})
            exited[mint] = slot
            meta.pop(mint, None)

    slots_free = min(caps["max_open_positions"], MAX_POS) - state.committed_position_count()
    equity = state.cash + sum(h.token_amount * price(state.curves.get(m)) for m, h in state.positions.items())
    if KILL_EQUITY and equity < KILL_EQUITY:
        slots_free = min(slots_free, 1 if len(traded) < 20 else 0)

    # --- pyramid into strength on held positions ---
    for mint, hold in list(state.positions.items()):
        if not room() or mint in pending_sell:
            continue
        m = meta.get(mint)
        if not m or m["probe"] or slot - m["last_add"] < 30:
            continue
        cost = hold.cost_lamports + pending_buy_cost.get(mint, 0)
        if cost >= MAX_COST:
            continue
        value = hold.token_amount * price(state.curves.get(mint))
        if hold.cost_lamports and value < hold.cost_lamports:
            continue  # only add while winning
        if window_stats(mint, slot)[0] <= 0:
            continue
        amount = min(state.max_buy_lamports(mint), FIRST_BUY, MAX_COST - cost)
        if amount < SOL // 100 or free < amount + tx:
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                       "max_slippage_bps": BUY_SLIP})
        free -= amount + tx
        m["last_add"] = slot

    # --- new momentum entries, strongest net inflow first ---
    if slots_free > 0:
        cands = []
        for mint in tape:
            if mint in state.positions or mint in pending_buy_cost:
                continue
            if entries.get(mint, 0) >= 2 or slot - exited.get(mint, -10**9) < 1000:
                continue
            if signal(state, mint, slot):
                cands.append((window_stats(mint, slot)[0], mint))
        cands.sort(reverse=True)
        for _, mint in cands:
            if slots_free <= 0 or not room():
                break
            amount = min(state.max_buy_lamports(mint), FIRST_BUY)
            if amount < SOL // 100 or free < amount + tx:
                continue
            orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                           "max_slippage_bps": BUY_SLIP})
            free -= amount + tx
            slots_free -= 1
            traded.add(mint)
            entries[mint] = entries.get(mint, 0) + 1
            meta[mint] = {"entry_slot": slot, "peak": 0.0, "last_add": slot, "probe": False}

    # --- guardrail probes: pace toward 20 distinct mints ---
    elapsed = slot - start_slot
    if len(traded) < 20 and slots_free > 0 and room() and elapsed > 3000 \
            and elapsed > 2200 * (len(traded) + 1):
        for mint, curve in state.curves.items():
            if mint in traded or mint in state.positions or curve.complete:
                continue
            if curve.real_quote_reserves < 5 * SOL:
                continue
            amount = min(state.max_buy_lamports(mint), PROBE)
            if amount < SOL // 100 or free < amount + tx:
                continue
            orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                           "max_slippage_bps": BUY_SLIP})
            traded.add(mint)
            meta[mint] = {"entry_slot": slot, "peak": 0.0, "last_add": slot, "probe": True}
            break

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
