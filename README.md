# TokoPay Agent

Escrow payments for small merchants (konter, warung, online sellers in
Indonesia), operated by an AI agent and settled on Stellar.

**Problem.** Small Indonesian merchants sell digital goods (pulsa, tokens,
game top-ups) over chat. Buyers fear paying first; merchants fear delivering
first. Existing escrow (rekening bersama) is manual, slow, and expensive
relative to a Rp25.000 sale.

**How it works.** The merchant's agent issues an invoice priced in rupiah.
The buyer pays an agent-operated escrow account on Stellar with the invoice
ID as memo. The agent verifies the payment on Horizon, and once delivery is
confirmed it releases the funds to the merchant minus a 0.5% fee — or
refunds the buyer in full if the sale falls through. Settlement takes
seconds and costs a fraction of a cent, which is what makes micro-escrow
viable at all.

## Status (honest)

Working today, on **Stellar testnet** with friendbot funds:

- **Web UI** (`webapp.py`, stdlib only): create IDR invoices, invoice page
  with escrow address + memo, status lookup by invoice ID, demo
  pay/release/refund buttons, JSON status API
- **IDR quotes**: invoice priced in rupiah, converted to XLM at the
  CoinGecko public spot rate; rate + timestamp locked onto the invoice.
  If the price API is offline, the last cached rate is used and labelled
  "cached" — never silently
- Account setup for buyer / merchant / escrow (`setup`)
- Invoice creation with memo-based payment matching (`invoice --idr` or
  `--amount`)
- Buyer payment into escrow (`pay`), on-chain verification via Horizon
  (`status`), release with fee (`release`), full refund (`refund`)

Not yet built: WhatsApp/Telegram front-end, USDC trustlines (IDR quotes
settle in XLM today), automated delivery confirmation, mainnet hardening.
The escrow account is agent-operated (custodial); a Soroban/claimable-
balance version that removes custody is the roadmap item, not a claim
about today. In the web UI the pay/release/refund buttons act with demo
testnet accounts so judges can run the whole flow; in production the buyer
pays from their own wallet to the escrow address + memo on the invoice page.

## Proof on testnet

Demo runs, 19 Dec 2026. Verify at
`https://stellar.expert/explorer/testnet/tx/<hash>`.

IDR-priced flow (web UI + CLI):

| Step | Transaction |
|---|---|
| Invoice INV-74049 "Token listrik 50rb": Rp50.000 → 22.4347038 XLM @ 1 XLM = Rp2.229 (CoinGecko) | — |
| Buyer pays 22.4347038 XLM into escrow | `daf98217ba149e791c2c365573c20bacdb909f2835caec225439c40202fdbb17` |
| Escrow releases 22.3225303 XLM to merchant (−0.5%) | `254680236c077b08ee392be576a85547e62d2c75eaa0bf739839bb0484260a12` |
| Invoice INV-74062 "Pulsa 10rb": Rp10.000 → 4.4869408 XLM, buyer pays escrow | `1750e9d75b32bb2dac4e1ab377ce66d806f05cba27a9789559712d6c3064b880` |
| Escrow refunds 4.4869408 XLM to buyer in full | `c29d5143d3e7336d2e779e472b38400854006db79a57ea022ff7469459ab1429` |

Earlier XLM-priced flow:

| Step | Transaction |
|---|---|
| Buyer pays 25 XLM into escrow (INV-70658) | `bc68b78bb5f6209bd0b78d0fc290887a78104efb109db82425c1acf8619b4679` |
| Escrow releases 24.875 XLM to merchant | `a522b7250e18903369e8358d473ff7c9261670ca5603745ad1586fb0ac03faf7` |
| Buyer pays 10 XLM into escrow (INV-70732) | `1eaeed504be49c49454c1239c4af2a7d696870a42c9d4060eb7d82a36da5a3aa` |
| Escrow refunds 10 XLM to buyer | `ab14c0fa4dec246df5e04446a6d804c0e92ee91ff979c84f74917513d911672d` |

Accounts: buyer `GB7NKRXDLBKLLSAKWAXHBED3HTMKKRVPUGKTFF6SA6OXHHEVRCDXJOTN`,
merchant `GBQ4PD5LUVXEZQU66H3Q6FUZG4F3LPGFTFXAPILS54ZDS36GC2ARPQ6I`,
escrow `GA2LZJMRIJQOUQ7MX3EO2WABYTV6Q7TFO6COZHNNPOTXRDF2AOPII6IM`.

## How to run

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python tokopay.py setup        # fresh testnet accounts via friendbot
.venv/bin/python webapp.py               # web UI at http://localhost:8000
```

Or the same flow from the CLI:

```bash
.venv/bin/python tokopay.py rate
.venv/bin/python tokopay.py invoice --idr 25000 --item "Pulsa 25rb"
.venv/bin/python tokopay.py pay     --invoice INV-xxxxx
.venv/bin/python tokopay.py status  --invoice INV-xxxxx
.venv/bin/python tokopay.py release --invoice INV-xxxxx   # or: refund
```

No secrets needed: `setup` creates fresh testnet accounts and funds them
via friendbot. Keys land in `.state.json`, which is gitignored and holds
testnet keys only. Never reuse this pattern with mainnet keys.
`demo.mp4` is an 84-second storyboard of the flow above; see `DEMO.md`.

## Architecture

```
merchant ──invoice Rp50.000──▶ agent (web UI / CLI, IDR→XLM quote)
buyer ──pay XLM + memo INV-id──▶ escrow account (agent-operated)
                                      │  agent watches Horizon,
                                      │  matches memo → invoice
                    delivery OK ──────┼──▶ release to merchant (−0.5%)
                    sale failed ──────┴──▶ refund to buyer (100%)
```

Python + `stellar-sdk`, Horizon testnet, stdlib `http.server` web UI.
No database: invoice state is a local JSON file, payment truth is on-chain.

## Roadmap

1. Chat front-end (WhatsApp/Telegram) so a konter can issue invoices by message
2. IDR-denominated quotes settled in USDC on Stellar (trustlines)
3. Non-custodial escrow via claimable balances / Soroban contract
4. Merchant dashboard + receipts
