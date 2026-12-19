#!/usr/bin/env python3
"""TokoPay Agent — escrow payments for small merchants, on Stellar testnet.

A buyer pays an agent-operated escrow account with an invoice memo.
The agent verifies the payment on Horizon, then either releases the
funds to the merchant (minus a small fee) once delivery is confirmed,
or refunds the buyer in full. Invoices can be priced in Indonesian
rupiah (IDR) and converted to XLM at a public spot rate. Every step is
a real Stellar transaction; this demo runs entirely on testnet with
friendbot funds. No mainnet, no real money.

Commands:
  setup                                   create buyer/merchant/escrow testnet accounts
  invoice --idr 25000 --item "Pulsa 25rb" create an IDR-priced invoice (JSON)
  invoice --amount 25 --item "Pulsa 25rb" create an XLM-priced invoice (JSON)
  pay --invoice INV-xxxx                  buyer pays escrow (testnet XLM)
  status --invoice INV-xxxx               check Horizon for the payment
  release --invoice INV-xxxx              escrow pays merchant minus fee
  refund --invoice INV-xxxx               escrow refunds buyer in full
  rate                                    print current XLM/IDR spot rate

The same functions power the web UI in webapp.py.
"""
import argparse
import json
import os
import sys
import time
import urllib.request

from stellar_sdk import Asset, Keypair, Network, Server, TransactionBuilder

HORIZON = "https://horizon-testnet.stellar.org"
FRIENDBOT = "https://friendbot.stellar.org"
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".state.json")
FEE_RATE = 0.005  # 0.5% agent fee on release
PRICE_API = ("https://api.coingecko.com/api/v3/simple/price"
             "?ids=stellar&vs_currencies=idr")


# ---------------------------------------------------------------- state
def load_state():
    if not os.path.exists(STATE):
        sys.exit("No state yet. Run: python tokopay.py setup")
    with open(STATE) as f:
        return json.load(f)


def save_state(state):
    with open(STATE, "w") as f:
        json.dump(state, f, indent=2)


def get_invoice(state, inv_id):
    inv = state["invoices"].get(inv_id)
    if not inv:
        sys.exit(f"Unknown invoice {inv_id}")
    return inv


# ---------------------------------------------------------------- price
def fetch_rate(state=None):
    """XLM price in IDR from CoinGecko's public API.

    Returns (idr_per_xlm, source, fetched_at_epoch). On network failure
    falls back to the last rate cached in state, clearly labelled
    "cached", so an invoice never silently uses a stale price.
    """
    try:
        req = urllib.request.Request(
            PRICE_API, headers={"User-Agent": "tokopay-agent/0.2"})
        with urllib.request.urlopen(req, timeout=10) as r:
            rate = float(json.loads(r.read())["stellar"]["idr"])
        now = int(time.time())
        if state is not None:
            state["last_rate"] = {"idr_per_xlm": rate, "fetched_at": now}
            save_state(state)
        return rate, "coingecko", now
    except Exception:
        cached = (state or {}).get("last_rate")
        if cached:
            return cached["idr_per_xlm"], "cached", cached["fetched_at"]
        raise RuntimeError(
            "Price API unreachable and no cached rate yet. "
            "Check connection, or price the invoice with --amount (XLM).")


# ---------------------------------------------------------------- chain
def fund(public_key):
    url = f"{FRIENDBOT}/?addr={public_key}"
    req = urllib.request.Request(url, headers={"User-Agent": "tokopay-agent/0.2"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def balance(server, public_key):
    acct = server.accounts().account_id(public_key).call()
    for b in acct["balances"]:
        if b["asset_type"] == "native":
            return float(b["balance"])
    return 0.0


def send(server, source_kp, destination, amount, memo):
    source = server.load_account(source_kp.public_key)
    tx = (
        TransactionBuilder(source, Network.TESTNET_NETWORK_PASSPHRASE, base_fee=100)
        .append_payment_op(destination, Asset.native(), f"{amount:.7f}")
        .add_text_memo(memo[:28])
        .set_timeout(300)
        .build()
    )
    tx.sign(source_kp)
    resp = server.submit_transaction(tx)
    return resp["hash"]


# ---------------------------------------------------------------- core
def create_invoice(state, item, amount_xlm=None, amount_idr=None):
    """Create an invoice priced in XLM or IDR. Returns (invoice_id, invoice)."""
    inv = {"item": item, "status": "awaiting_payment",
           "created": int(time.time())}
    if amount_idr is not None:
        rate, source, fetched_at = fetch_rate(state)
        inv.update({
            "amount_idr": amount_idr,
            "amount_xlm": round(amount_idr / rate, 7),
            "rate_idr_per_xlm": rate,
            "rate_source": source,          # "coingecko" or "cached"
            "rate_fetched_at": fetched_at,
        })
    elif amount_xlm is not None:
        inv["amount_xlm"] = amount_xlm
    else:
        raise ValueError("invoice needs amount_xlm or amount_idr")
    inv_id = f"INV-{int(time.time()) % 100000:05d}"
    while inv_id in state["invoices"]:      # same-second collision guard
        inv_id = f"INV-{int(time.time()) % 100000:05d}-{len(state['invoices'])}"
    state["invoices"][inv_id] = inv
    save_state(state)
    return inv_id, inv


def pay_invoice(state, inv_id):
    inv = get_invoice(state, inv_id)
    if inv["status"] != "awaiting_payment":
        raise RuntimeError(f"Invoice status is {inv['status']}, cannot pay.")
    server = Server(HORIZON)
    buyer = Keypair.from_secret(state["accounts"]["buyer"]["secret"])
    tx_hash = send(server, buyer, state["accounts"]["escrow"]["public"],
                   inv["amount_xlm"], inv_id)
    inv["status"] = "paid_in_escrow"
    inv["pay_tx"] = tx_hash
    save_state(state)
    return tx_hash


def check_status(state, inv_id):
    """Verify the escrow payment on Horizon by memo. Returns a dict."""
    inv = get_invoice(state, inv_id)
    server = Server(HORIZON)
    escrow_pub = state["accounts"]["escrow"]["public"]
    payments = (server.payments().for_account(escrow_pub)
                .order(desc=True).limit(20).call())
    found = None
    for rec in payments["_embedded"]["records"]:
        if rec.get("type") == "payment" and rec.get("to") == escrow_pub:
            tx = server.transactions().transaction(rec["transaction_hash"]).call()
            if tx.get("memo") == inv_id:
                found = rec
                break
    return {"invoice": inv_id, "local_status": inv["status"],
            "onchain_payment_found": bool(found),
            "amount": found["amount"] if found else None,
            "from": found["from"] if found else None,
            "pay_tx": inv.get("pay_tx")}


def release_invoice(state, inv_id):
    inv = get_invoice(state, inv_id)
    if inv["status"] != "paid_in_escrow":
        raise RuntimeError(f"Invoice status is {inv['status']}, cannot release.")
    server = Server(HORIZON)
    escrow = Keypair.from_secret(state["accounts"]["escrow"]["secret"])
    payout = round(inv["amount_xlm"] * (1 - FEE_RATE), 7)
    tx_hash = send(server, escrow, state["accounts"]["merchant"]["public"],
                   payout, inv_id)
    inv["status"] = "released"
    inv["release_tx"] = tx_hash
    inv["merchant_received_xlm"] = payout
    save_state(state)
    return tx_hash, payout


def refund_invoice(state, inv_id):
    inv = get_invoice(state, inv_id)
    if inv["status"] != "paid_in_escrow":
        raise RuntimeError(f"Invoice status is {inv['status']}, cannot refund.")
    server = Server(HORIZON)
    escrow = Keypair.from_secret(state["accounts"]["escrow"]["secret"])
    tx_hash = send(server, escrow, state["accounts"]["buyer"]["public"],
                   inv["amount_xlm"], inv_id)
    inv["status"] = "refunded"
    inv["refund_tx"] = tx_hash
    save_state(state)
    return tx_hash


# ---------------------------------------------------------------- CLI
def cmd_setup(_args):
    server = Server(HORIZON)
    state = {"accounts": {}, "invoices": {}}
    for role in ("buyer", "merchant", "escrow"):
        kp = Keypair.random()
        fund(kp.public_key)
        state["accounts"][role] = {"public": kp.public_key, "secret": kp.secret}
        print(f"{role:9s} {kp.public_key}  balance={balance(server, kp.public_key):.2f} XLM (testnet)")
    save_state(state)
    print("State saved to .state.json (gitignored, testnet keys only).")


def cmd_invoice(args):
    state = load_state()
    inv_id, inv = create_invoice(state, args.item,
                                 amount_xlm=args.amount, amount_idr=args.idr)
    print(json.dumps({"invoice": inv_id, **inv,
                      "pay_to": state["accounts"]["escrow"]["public"],
                      "memo": inv_id}, indent=2))


def cmd_pay(args):
    state = load_state()
    tx_hash = pay_invoice(state, args.invoice)
    inv = state["invoices"][args.invoice]
    print(f"Paid {inv['amount_xlm']} XLM to escrow. tx={tx_hash}")
    print(f"https://stellar.expert/explorer/testnet/tx/{tx_hash}")


def cmd_status(args):
    print(json.dumps(check_status(load_state(), args.invoice), indent=2))


def cmd_release(args):
    state = load_state()
    tx_hash, payout = release_invoice(state, args.invoice)
    print(f"Released {payout} XLM to merchant (fee {FEE_RATE:.1%}). tx={tx_hash}")
    print(f"https://stellar.expert/explorer/testnet/tx/{tx_hash}")


def cmd_refund(args):
    state = load_state()
    tx_hash = refund_invoice(state, args.invoice)
    inv = state["invoices"][args.invoice]
    print(f"Refunded {inv['amount_xlm']} XLM to buyer. tx={tx_hash}")
    print(f"https://stellar.expert/explorer/testnet/tx/{tx_hash}")


def cmd_rate(_args):
    state = load_state() if os.path.exists(STATE) else None
    rate, source, fetched_at = fetch_rate(state)
    when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(fetched_at))
    print(f"1 XLM = Rp{rate:,.2f}  (source: {source}, {when})")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup")
    pi = sub.add_parser("invoice")
    pi.add_argument("--amount", type=float, help="amount in XLM (testnet)")
    pi.add_argument("--idr", type=float, help="amount in IDR, converted at spot rate")
    pi.add_argument("--item", default="item")
    for name in ("pay", "status", "release", "refund"):
        sp = sub.add_parser(name)
        sp.add_argument("--invoice", required=True)
    sub.add_parser("rate")
    args = p.parse_args()
    if args.cmd == "invoice" and args.amount is None and args.idr is None:
        p.error("invoice needs --idr or --amount")
    {"setup": cmd_setup, "invoice": cmd_invoice, "pay": cmd_pay,
     "status": cmd_status, "release": cmd_release, "refund": cmd_refund,
     "rate": cmd_rate}[args.cmd](args)


if __name__ == "__main__":
    main()
