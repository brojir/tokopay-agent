# TokoPay Agent

Escrow payments for small merchants (konter, warung, online sellers in
Indonesia), operated by an AI agent and settled on Stellar.

**Problem.** Small Indonesian merchants sell digital goods (pulsa, tokens,
game top-ups) over chat. Buyers fear paying first; merchants fear delivering
first. Existing escrow (rekening bersama) is manual, slow, and expensive
relative to a Rp25.000 sale.

**How it works.** The merchant's agent issues an invoice. The buyer pays an
agent-operated escrow account on Stellar with the invoice ID as memo. The
agent verifies the payment on Horizon, and once delivery is confirmed it
releases the funds to the merchant minus a 0.5% fee — or refunds the buyer
in full if the sale falls through. Settlement takes seconds and costs a
fraction of a cent, which is what makes micro-escrow viable at all.

## Status (honest)

Working today, on **Stellar testnet** with friendbot funds:

- Account setup for buyer / merchant / escrow (`setup`)
- Invoice creation with memo-based payment matching (`invoice`)
- Buyer payment into escrow (`pay`)
- On-chain payment verification via Horizon (`status`)
- Release to merchant with fee (`release`) and full refund (`refund`)

Not yet built: web/WhatsApp front-end, IDR price quotes, USDC trustlines,
delivery-confirmation flow, mainnet hardening. The escrow account is
agent-operated (custodial); a Soroban/claimable-balance version that
removes custody is the roadmap item, not a claim about today.

## Proof on testnet

Demo run, 19 Dec 2026:

| Step | Transaction |
|---|---|
| Buyer pays 25 XLM into escrow (INV-70658) | `bc68b78bb5f6209bd0b78d0fc290887a78104efb109db82425c1acf8619b4679` |
| Escrow releases 24.875 XLM to merchant | `a522b7250e18903369e8358d473ff7c9261670ca5603745ad1586fb0ac03faf7` |
| Buyer pays 10 XLM into escrow (INV-70732) | `1eaeed504be49c49454c1239c4af2a7d696870a42c9d4060eb7d82a36da5a3aa` |
| Escrow refunds 10 XLM to buyer | `ab14c0fa4dec246df5e04446a6d804c0e92ee91ff979c84f74917513d911672d` |

Verify at `https://stellar.expert/explorer/testnet/tx/<hash>`.
Accounts: buyer `GB7NKRXDLBKLLSAKWAXHBED3HTMKKRVPUGKTFF6SA6OXHHEVRCDXJOTN`,
merchant `GBQ4PD5LUVXEZQU66H3Q6FUZG4F3LPGFTFXAPILS54ZDS36GC2ARPQ6I`,
escrow `GA2LZJMRIJQOUQ7MX3EO2WABYTV6Q7TFO6COZHNNPOTXRDF2AOPII6IM`.

## How to run

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python tokopay.py setup
.venv/bin/python tokopay.py invoice --amount 25 --item "Pulsa 25rb"
.venv/bin/python tokopay.py pay --invoice INV-xxxxx
.venv/bin/python tokopay.py status --invoice INV-xxxxx
.venv/bin/python tokopay.py release --invoice INV-xxxxx   # or: refund
```

No secrets needed: `setup` creates fresh testnet accounts and funds them
via friendbot. Keys land in `.state.json`, which is gitignored and holds
testnet keys only. Never reuse this pattern with mainnet keys.

## Architecture

```
buyer ──pay XLM + memo INV-id──▶ escrow account (agent-operated)
                                      │  agent watches Horizon,
                                      │  matches memo → invoice
                    delivery OK ──────┼──▶ release to merchant (−0.5%)
                    sale failed ──────┴──▶ refund to buyer (100%)
```

Python + `stellar-sdk`, Horizon testnet. One file, no database: invoice
state is a local JSON file, payment truth is on-chain.

## Roadmap

1. Chat front-end (WhatsApp/Telegram) so a konter can issue invoices by message
2. IDR-denominated quotes settled in USDC on Stellar
3. Non-custodial escrow via claimable balances / Soroban contract
4. Merchant dashboard + receipts
