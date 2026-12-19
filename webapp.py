#!/usr/bin/env python3
"""TokoPay Agent web UI — merchant invoice page + status lookup.

Stdlib only (http.server), reuses tokopay.py for all Stellar logic.
Testnet demo: the "buyer pays" / release / refund buttons act with the
demo accounts from .state.json so judges can run the whole escrow flow
in a browser. In production the buyer would pay from their own wallet
to the escrow address + memo shown on the invoice page.

Run:  .venv/bin/python webapp.py [--port 8000]
Then: http://localhost:8000
"""
import argparse
import html
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import tokopay

CSS = """
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,
'Segoe UI',Roboto,sans-serif;background:#0b1220;color:#e8edf7}
.wrap{max-width:720px;margin:0 auto;padding:28px 18px 48px}
header{display:flex;align-items:center;gap:12px;margin-bottom:6px}
.logo{width:42px;height:42px;border-radius:11px;background:linear-gradient(
135deg,#ffd23f,#ff8a00);display:flex;align-items:center;justify-content:
center;font-size:22px;font-weight:800;color:#1a1200}
h1{font-size:24px;margin:0}.sub{color:#9fb0cc;margin:2px 0 22px;font-size:14px}
.card{background:#131c30;border:1px solid #22314f;border-radius:16px;
padding:20px;margin-bottom:16px}
.card h2{margin:0 0 14px;font-size:16px}
label{display:block;font-size:13px;color:#9fb0cc;margin:10px 0 4px}
input{width:100%;padding:11px 12px;border-radius:10px;border:1px solid
#2c3d5f;background:#0b1220;color:#e8edf7;font-size:15px}
button{margin-top:14px;padding:11px 18px;border:0;border-radius:10px;
background:#ffd23f;color:#1a1200;font-weight:700;font-size:15px;cursor:pointer}
button.ghost{background:#22314f;color:#e8edf7}
button.danger{background:#3a1f2b;color:#ff9db1}
.row{display:flex;justify-content:space-between;gap:12px;padding:7px 0;
border-bottom:1px dashed #22314f;font-size:14px}
.row:last-child{border-bottom:0}.k{color:#9fb0cc}.v{text-align:right;
word-break:break-all}
.big{font-size:30px;font-weight:800}
.badge{display:inline-block;padding:3px 10px;border-radius:999px;
font-size:12px;font-weight:700}
.awaiting_payment{background:#3a3416;color:#ffd23f}
.paid_in_escrow{background:#123a2a;color:#4ade80}
.released{background:#12303a;color:#38bdf8}
.refunded{background:#3a1f2b;color:#ff9db1}
a{color:#7cc4ff}code{background:#0b1220;padding:2px 6px;border-radius:6px;
font-size:12px;word-break:break-all}
.note{font-size:13px;color:#9fb0cc;line-height:1.55}
.err{background:#3a1f2b;color:#ffb3c2;border-radius:12px;padding:12px 16px;
margin-bottom:16px;font-size:14px}
table{width:100%;border-collapse:collapse;font-size:14px}
td,th{padding:8px 4px;border-bottom:1px solid #22314f;text-align:left}
th{color:#9fb0cc;font-size:12px;text-transform:uppercase;letter-spacing:.05em}
footer{color:#62748f;font-size:12px;text-align:center;margin-top:24px}
"""


def rp(n):
    return "Rp" + f"{n:,.0f}".replace(",", ".")


def page(title, body):
    return f"""<!doctype html><html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} — TokoPay Agent</title><style>{CSS}</style></head>
<body><div class="wrap">
<header><div class="logo">T</div><div><h1>TokoPay Agent</h1></div></header>
<p class="sub">Escrow buat merchant kecil, settle di Stellar testnet.
Buyer bayar ke escrow, agent verifikasi on-chain, dana release setelah
barang terkirim — atau refund penuh kalau batal.</p>
{body}
<footer>Demo testnet — friendbot funds, no real money. Escrow account is
agent-operated (custodial); see README for honest limitations.</footer>
</div></body></html>"""


def badge(status):
    label = {"awaiting_payment": "Menunggu pembayaran",
             "paid_in_escrow": "Dana di escrow",
             "released": "Release ke merchant",
             "refunded": "Refund ke buyer"}.get(status, status)
    return f'<span class="badge {status}">{label}</span>'


def invoice_rows(inv_id, inv, state):
    rows = [("Invoice", f"<code>{inv_id}</code>"),
            ("Item", html.escape(str(inv["item"]))),
            ("Status", badge(inv["status"]))]
    if inv.get("amount_idr"):
        when = time.strftime("%d %b %Y %H:%M:%S",
                             time.localtime(inv["rate_fetched_at"]))
        src = ("CoinGecko" if inv["rate_source"] == "coingecko"
               else "cached rate (price API offline)")
        rows += [("Harga", f'<span class="big">{rp(inv["amount_idr"])}</span>'),
                 ("Setara", f'{inv["amount_xlm"]:.7f} XLM'),
                 ("Kurs", f'1 XLM = {rp(inv["rate_idr_per_xlm"])} '
                          f'({src}, {when})')]
    else:
        rows.append(("Harga", f'<span class="big">{inv["amount_xlm"]} XLM</span>'))
    rows += [("Bayar ke (escrow)",
              f'<code>{state["accounts"]["escrow"]["public"]}</code>'),
             ("Memo (wajib)", f"<code>{inv_id}</code>")]
    for key, label in (("pay_tx", "Tx pembayaran"),
                       ("release_tx", "Tx release"),
                       ("refund_tx", "Tx refund")):
        if inv.get(key):
            rows.append((label, f'<a href="https://stellar.expert/explorer/'
                                f'testnet/tx/{inv[key]}"><code>{inv[key][:16]}…'
                                f'</code></a>'))
    if inv.get("merchant_received_xlm"):
        rows.append(("Merchant terima",
                     f'{inv["merchant_received_xlm"]} XLM (fee 0,5%)'))
    return "".join(f'<div class="row"><span class="k">{k}</span>'
                   f'<span class="v">{v}</span></div>' for k, v in rows)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_html(self, body, code=200):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, obj, code=200):
        data = json.dumps(obj, indent=2).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, to):
        self.send_response(303)
        self.send_header("Location", to)
        self.end_headers()

    # ------------------------------------------------------------ GET
    def do_GET(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        state = tokopay.load_state()
        if path == "/":
            return self.home(state)
        if path == "/lookup":
            inv_id = parse_qs(urlparse(self.path).query).get("id", [""])[0]
            return self.redirect(f"/invoice/{inv_id.strip()}")
        if path.startswith("/invoice/"):
            return self.invoice_page(state, path.split("/", 2)[2])
        if path.startswith("/api/invoice/"):
            inv_id = path.split("/", 3)[3]
            if inv_id not in state["invoices"]:
                return self.send_json({"error": "unknown invoice"}, 404)
            return self.send_json(tokopay.check_status(state, inv_id))
        if path == "/api/rate":
            rate, source, fetched_at = tokopay.fetch_rate(state)
            return self.send_json({"idr_per_xlm": rate, "source": source,
                                   "fetched_at": fetched_at})
        self.send_html(page("404", '<div class="card">Not found.</div>'), 404)

    def home(self, state, error=None):
        try:
            rate, source, _ = tokopay.fetch_rate(state)
            rate_line = (f'Kurs sekarang: <b>1 XLM = {rp(rate)}</b> '
                         f'({"CoinGecko" if source == "coingecko" else "cached"})')
        except Exception as e:
            rate_line = f"Kurs tidak tersedia: {html.escape(str(e))}"
        rows = ""
        for inv_id, inv in sorted(state["invoices"].items(),
                                  key=lambda kv: -kv[1]["created"])[:10]:
            price = (rp(inv["amount_idr"]) if inv.get("amount_idr")
                     else f'{inv["amount_xlm"]} XLM')
            rows += (f'<tr><td><a href="/invoice/{inv_id}">{inv_id}</a></td>'
                     f'<td>{html.escape(str(inv["item"]))}</td>'
                     f'<td>{price}</td><td>{badge(inv["status"])}</td></tr>')
        body = f"""
{('<div class="err">' + html.escape(error) + '</div>') if error else ''}
<div class="card"><h2>Buat invoice (harga rupiah)</h2>
<p class="note">{rate_line}. Buyer bayar setara XLM-nya ke escrow;
kurs dikunci di invoice saat dibuat.</p>
<form method="post" action="/invoice">
<label>Item</label><input name="item" value="Pulsa 25rb" required>
<label>Harga (IDR)</label><input name="idr" type="number" min="1000"
step="500" value="25000" required>
<button type="submit">Buat invoice</button></form></div>
<div class="card"><h2>Cek status invoice</h2>
<form method="get" action="/lookup">
<label>ID invoice</label><input name="id" placeholder="INV-xxxxx" required>
<button class="ghost" type="submit">Cek status</button></form></div>
<div class="card"><h2>Invoice terakhir</h2>
<table><tr><th>ID</th><th>Item</th><th>Harga</th><th>Status</th></tr>
{rows or '<tr><td colspan="4">Belum ada invoice.</td></tr>'}</table></div>"""
        self.send_html(page("Invoice", body))

    def invoice_page(self, state, inv_id, error=None):
        inv = state["invoices"].get(inv_id)
        if not inv:
            return self.send_html(
                page("Tidak ketemu",
                     f'<div class="card">Invoice <code>{html.escape(inv_id)}'
                     f'</code> tidak ditemukan. <a href="/">Kembali</a></div>'),
                404)
        actions = ""
        if inv["status"] == "awaiting_payment":
            actions = f"""<form method="post" action="/invoice/{inv_id}/pay">
<button type="submit">Buyer bayar ke escrow (demo)</button></form>
<p class="note">Di produksi buyer bayar dari wallet sendiri ke alamat
escrow + memo di atas. Tombol ini memakai akun buyer demo testnet.</p>"""
        elif inv["status"] == "paid_in_escrow":
            actions = f"""<form method="post" action="/invoice/{inv_id}/release"
style="display:inline"><button type="submit">Barang terkirim →
release ke merchant</button></form>
<form method="post" action="/invoice/{inv_id}/refund" style="display:inline">
<button class="danger" type="submit">Batal → refund buyer</button></form>"""
        body = f"""
{('<div class="err">' + html.escape(error) + '</div>') if error else ''}
<div class="card"><h2>Invoice {inv_id}</h2>
{invoice_rows(inv_id, inv, state)}{actions}
<p class="note">Status diverifikasi on-chain via Horizon:
<a href="/api/invoice/{inv_id}">/api/invoice/{inv_id}</a> ·
<a href="/">← semua invoice</a></p></div>"""
        self.send_html(page(f"Invoice {inv_id}", body))

    # ----------------------------------------------------------- POST
    def do_POST(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        length = int(self.headers.get("Content-Length", 0))
        form = parse_qs(self.rfile.read(length).decode())
        state = tokopay.load_state()
        try:
            if path == "/invoice":
                inv_id, _ = tokopay.create_invoice(
                    state, form["item"][0],
                    amount_idr=float(form["idr"][0]))
                return self.redirect(f"/invoice/{inv_id}")
            parts = path.split("/")          # /invoice/<id>/<action>
            if len(parts) == 4 and parts[1] == "invoice":
                inv_id, action = parts[2], parts[3]
                {"pay": tokopay.pay_invoice,
                 "release": lambda s, i: tokopay.release_invoice(s, i),
                 "refund": tokopay.refund_invoice}[action](state, inv_id)
                return self.redirect(f"/invoice/{inv_id}")
        except Exception as e:
            return self.home(state, error=str(e))
        self.send_html(page("404", '<div class="card">Not found.</div>'), 404)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    tokopay.load_state()  # fail early with a clear message if no setup yet
    print(f"TokoPay Agent web UI: http://localhost:{args.port}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
