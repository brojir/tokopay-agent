# TokoPay Agent — Demo (60–90 seconds)

Two ways to see it: watch `demo.mp4` (84s storyboard with the real
testnet numbers), or run the flow yourself in about two minutes.
Everything is Stellar **testnet** with friendbot funds — no real money,
no wallet, no keys to paste.

## Run it yourself (exact commands)

```bash
git clone https://github.com/brojir/tokopay-agent && cd tokopay-agent
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python tokopay.py setup          # buyer/merchant/escrow testnet accounts
.venv/bin/python webapp.py                 # http://localhost:8000
```

In the browser: create an invoice priced in rupiah (e.g. "Token listrik
50rb", Rp50.000 — the XLM equivalent and the CoinGecko rate are locked
onto the invoice), click **Buyer bayar ke escrow**, watch the status flip
to *Dana di escrow*, then **release** to the merchant (−0.5% fee) or
**refund** the buyer in full. Every step links to the transaction on
stellar.expert.

Same flow from the CLI:

```bash
.venv/bin/python tokopay.py rate
.venv/bin/python tokopay.py invoice --idr 25000 --item "Pulsa 25rb"
.venv/bin/python tokopay.py pay     --invoice INV-xxxxx
.venv/bin/python tokopay.py status  --invoice INV-xxxxx   # verified on Horizon
.venv/bin/python tokopay.py release --invoice INV-xxxxx   # or: refund
```

## Walkthrough script (for a recorded demo)

1. **0:00 — Problem.** "I sell pulsa from a small konter in Aceh. Every
   chat sale starts with the same standoff: the buyer won't transfer
   first, I won't deliver first. Manual escrow costs more than the sale."
2. **0:15 — Invoice.** Merchant agent issues an IDR invoice in the web
   UI: Rp50.000 → 22.4347038 XLM at 1 XLM = Rp2.229 (CoinGecko rate
   shown and locked on the invoice).
3. **0:30 — Pay.** Buyer pays the escrow account with memo `INV-74049`.
   ~5 seconds later the status reads *Dana di escrow*; the payment is
   verified on Horizon by memo, not by screenshot.
4. **0:50 — Release.** Token delivered → agent releases 22.3225303 XLM
   to the merchant (0.5% fee). Show the tx on stellar.expert.
5. **1:05 — Refund path.** Second invoice (Rp10.000) falls through →
   buyer refunded in full, on-chain.
6. **1:20 — Close.** "Escrow for a Rp25.000 sale, settled in five
   seconds for a fraction of a cent. That only makes sense on Stellar."

## Honest limitations (say them out loud)

- Testnet only; the escrow account is agent-operated (custodial).
  Non-custodial claimable-balance/Soroban escrow is the roadmap.
- The web UI's pay/release/refund buttons act with demo accounts so
  judges can run the whole flow; in production the buyer pays from
  their own wallet to the escrow address + memo on the invoice page.
- IDR quotes settle in XLM today; USDC trustlines are next. If the
  price API is offline, the last cached rate is used and labelled
  "cached" on the invoice — never silently.
- Delivery confirmation is a manual button/command, not yet wired to
  a chat front-end (WhatsApp is roadmap item 1).

## Rebuild the storyboard video

```bash
python3 demo/make_demo.py    # needs Pillow; writes demo/frame1..6.png
for i in 1 2 3 4 5 6; do echo "file 'frame$i.png'"; echo "duration 12"; done > demo/concat.txt
echo "file 'frame6.png'" >> demo/concat.txt
ffmpeg -y -f concat -safe 0 -i demo/concat.txt -vf "fps=30,format=yuv420p" \
  -c:v libx264 -preset medium -crf 20 demo.mp4
rm demo/concat.txt
```
