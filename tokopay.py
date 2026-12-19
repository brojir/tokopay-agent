#!/usr/bin/env python3
"""TokoPay Agent — escrow payments for small merchants, on Stellar testnet.

A buyer pays an agent-operated escrow account with an invoice memo.
The agent verifies the payment on Horizon, then either releases the
funds to the merchant (minus a small fee) once delivery is confirmed,
or refunds the buyer after a timeout. Every step is a real Stellar
transaction; this demo runs entirely on testnet with friendbot funds.

Commands:
  setup                      create buyer/merchant/escrow testnet accounts
  invoice --amount 25 --item "Pulsa 25rb"   create an invoice (JSON)
  pay --invoice INV-xxxx     buyer pays escrow (testnet XLM)
  status --invoice INV-xxxx  check Horizon for the payment
  release --invoice INV-xxxx escrow pays merchant minus fee
  refund --invoice INV-xxxx  escrow refunds buyer in full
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


def load_state():
    if not os.path.exists(STATE):
        sys.exit("No state yet. Run: python tokopay.py setup")
    with open(STATE) as f:
        return json.load(f)


def save_state(state):
    with open(STATE, "w") as f:
        json.dump(state, f, indent=2)


def fund(public_key):
    url = f"{FRIENDBOT}/?addr={public_key}"
    req = urllib.request.Request(url, headers={"User-Agent": "tokopay-agent/0.1"})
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
    inv_id = f"INV-{int(time.time()) % 100000:05d}"
    state["invoices"][inv_id] = {
        "item": args.item,
        "amount_xlm": args.amount,
        "status": "awaiting_payment",
        "created": int(time.time()),
    }
    save_state(state)
    print(json.dumps({"invoice": inv_id, **state["invoices"][inv_id],
                      "pay_to": state["accounts"]["escrow"]["public"],
                      "memo": inv_id}, indent=2))


def get_invoice(state, inv_id):
    inv = state["invoices"].get(inv_id)
    if not inv:
        sys.exit(f"Unknown invoice {inv_id}")
    return inv


def cmd_pay(args):
    state = load_state()
    inv = get_invoice(state, args.invoice)
    server = Server(HORIZON)
    buyer = Keypair.from_secret(state["accounts"]["buyer"]["secret"])
    tx_hash = send(server, buyer, state["accounts"]["escrow"]["public"],
                   inv["amount_xlm"], args.invoice)
    inv["status"] = "paid_in_escrow"
    inv["pay_tx"] = tx_hash
    save_state(state)
    print(f"Paid {inv['amount_xlm']} XLM to escrow. tx={tx_hash}")
    print(f"https://stellar.expert/explorer/testnet/tx/{tx_hash}")


def cmd_status(args):
    state = load_state()
    inv = get_invoice(state, args.invoice)
    server = Server(HORIZON)
    escrow_pub = state["accounts"]["escrow"]["public"]
    payments = server.payments().for_account(escrow_pub).order(desc=True).limit(20).call()
    found = None
    for rec in payments["_embedded"]["records"]:
        if rec.get("type") == "payment" and rec.get("to") == escrow_pub:
            tx = server.transactions().transaction(rec["transaction_hash"]).call()
            if tx.get("memo") == args.invoice:
                found = rec
                break
    print(json.dumps({"invoice": args.invoice, "local_status": inv["status"],
                      "onchain_payment_found": bool(found),
                      "amount": found["amount"] if found else None,
                      "from": found["from"] if found else None}, indent=2))


def cmd_release(args):
    state = load_state()
    inv = get_invoice(state, args.invoice)
    if inv["status"] != "paid_in_escrow":
        sys.exit(f"Invoice status is {inv['status']}, cannot release.")
    server = Server(HORIZON)
    escrow = Keypair.from_secret(state["accounts"]["escrow"]["secret"])
    payout = round(inv["amount_xlm"] * (1 - FEE_RATE), 7)
    tx_hash = send(server, escrow, state["accounts"]["merchant"]["public"],
                   payout, args.invoice)
    inv["status"] = "released"
    inv["release_tx"] = tx_hash
    inv["merchant_received_xlm"] = payout
    save_state(state)
    print(f"Released {payout} XLM to merchant (fee {FEE_RATE:.1%}). tx={tx_hash}")
    print(f"https://stellar.expert/explorer/testnet/tx/{tx_hash}")


def cmd_refund(args):
    state = load_state()
    inv = get_invoice(state, args.invoice)
    if inv["status"] != "paid_in_escrow":
        sys.exit(f"Invoice status is {inv['status']}, cannot refund.")
    server = Server(HORIZON)
    escrow = Keypair.from_secret(state["accounts"]["escrow"]["secret"])
    tx_hash = send(server, escrow, state["accounts"]["buyer"]["public"],
                   inv["amount_xlm"], args.invoice)
    inv["status"] = "refunded"
    inv["refund_tx"] = tx_hash
    save_state(state)
    print(f"Refunded {inv['amount_xlm']} XLM to buyer. tx={tx_hash}")
    print(f"https://stellar.expert/explorer/testnet/tx/{tx_hash}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup")
    pi = sub.add_parser("invoice")
    pi.add_argument("--amount", type=float, required=True, help="amount in XLM (testnet)")
    pi.add_argument("--item", default="item")
    for name in ("pay", "status", "release", "refund"):
        sp = sub.add_parser(name)
        sp.add_argument("--invoice", required=True)
    args = p.parse_args()
    {"setup": cmd_setup, "invoice": cmd_invoice, "pay": cmd_pay,
     "status": cmd_status, "release": cmd_release, "refund": cmd_refund}[args.cmd](args)


if __name__ == "__main__":
    main()
