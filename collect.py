#!/usr/bin/env python3
"""Coletor de histórico de preços do Beltrame Supermercados.

Fonte de verdade: data/history.json (versionado). Cada execução anexa o snapshot
do dia (idempotente) e gera os arquivos estáticos do dashboard:
  - dashboard/index.json            (lista p/ busca + variação)
  - dashboard/products/<id>.json    (histórico por produto)

Uso:
    python3 collect.py --limit 20    # teste
    python3 collect.py               # catálogo completo (~14.900 produtos)
"""

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import time
import urllib.request

BASE = "https://beltramesupermercados.com.br"
API = "https://api.beltramesupermercados.com.br/storefront/graphql"
STORE_ID = "1360"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36")

QUERY = """
query Price($storeId: ID!, $productId: ID!) {
  publicViewer(storeId: $storeId) {
    id
    product(id: $productId, storeId: $storeId, showInactive: true) {
      id name slug
      pricing(storeId: $storeId) { price promotionalPrice promotion }
    }
  }
}
"""

HERE = os.path.dirname(os.path.abspath(__file__))
HISTORY_PATH = os.path.join(HERE, "data", "history.json")
DASHBOARD_DIR = os.path.join(HERE, "dashboard")
INDEX_PATH = os.path.join(DASHBOARD_DIR, "index.json")
PRODUCTS_DIR = os.path.join(DASHBOARD_DIR, "products")


def fetch_sitemap(delays=(15, 30, 60)):
    """Baixa o sitemap; em caso de erro, espera e tenta de novo (uma vez por delay)."""
    req = urllib.request.Request(f"{BASE}/sitemap.xml", headers={"User-Agent": UA})
    for attempt in range(len(delays) + 1):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                xml = r.read().decode("utf-8", "ignore")
            products = [
                {"id": m.group(1), "slug": m.group(2)}
                for m in re.finditer(r"/produtos/(\d+)/([^<\s]+)", xml)
            ]
            if not products:
                raise ValueError("sitemap sem produtos")
            return products
        except (OSError, ValueError) as e:
            if attempt == len(delays):
                raise
            print(f"Sitemap falhou ({e}); nova tentativa em {delays[attempt]}s", flush=True)
            time.sleep(delays[attempt])


def fetch_price(product_id):
    body = json.dumps({
        "query": QUERY,
        "variables": {"storeId": STORE_ID, "productId": product_id},
    }).encode()
    headers = {
        "Content-Type": "application/json",
        "Origin": BASE,
        "Referer": BASE + "/",
        "User-Agent": UA,
        "Accept": "application/json",
    }
    req = urllib.request.Request(API, data=body, headers=headers, method="POST")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                data = json.loads(r.read().decode())
            p = data["data"]["publicViewer"]["product"]
            if not p:
                return None
            pr = p.get("pricing") or {}
            return {
                "id": p["id"], "name": p["name"], "slug": p.get("slug"),
                "price": pr.get("price"),
                "promotional_price": pr.get("promotionalPrice"),
                "promotion": 1 if pr.get("promotion") else 0,
            }
        except Exception:
            if attempt < 2:
                time.sleep(1 + attempt)
    return None


def load_history():
    if os.path.exists(HISTORY_PATH):
        with open(HISTORY_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_history(history):
    os.makedirs(os.path.dirname(HISTORY_PATH), exist_ok=True)
    with open(HISTORY_PATH, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, separators=(",", ":"))


def day_counts(history):
    """Quantidade de produtos coletados em cada dia."""
    counts = {}
    for entry in history.values():
        for h in entry["history"]:
            counts[h["t"]] = counts.get(h["t"], 0) + 1
    return counts


def full_days(counts):
    """Dias com coleta completa (>= 80% do dia anterior), em ordem."""
    days = sorted(counts)
    return [d for i, d in enumerate(days) if i == 0 or counts[d] >= 0.8 * counts[days[i - 1]]]


def effective_price(h):
    """Preço que o cliente paga: o promocional, se houver promoção; senão, o cheio."""
    if h.get("promo") and h.get("pp"):
        return h["pp"]
    return h.get("p")


PROMO_WINDOW_DAYS = 30   # janela para dizer se a promoção é uma queda real
PROMO_MIN_SAMPLES = 7    # coletas anteriores necessárias para dizer que não é


def promo_fields(h, price):
    """Compara a promoção com o que o cliente pagou nos últimos dias, não com o preço cheio."""
    start = (dt.date.fromisoformat(h[-1]["t"]) - dt.timedelta(days=PROMO_WINDOW_DAYS)).isoformat()
    recent = [p for p in (effective_price(x) for x in h[:-1] if x["t"] >= start) if p]
    if recent and max(recent) > price:
        return {"top": max(recent)}     # queda real: maior preço pago no período
    if len(recent) >= PROMO_MIN_SAMPLES:
        return {"flat": 1}              # "promoção" que nunca custou mais no período
    return {}                           # histórico curto demais para saber


def index_entry(pid, entry, latest, previous):
    """Resumo de um produto para o index.json (campos opcionais só quando se aplicam)."""
    h = entry["history"]
    last = h[-1]
    price = effective_price(last)
    item = {"id": pid, "name": entry["name"].strip(), "slug": entry["slug"], "price": price}
    if last["t"] < latest:
        item["gone"] = last["t"]        # fora do catálogo: data do último preço
        return item
    if price and last.get("p") and price < last["p"]:
        item["full"] = last["p"]        # em promoção: preço cheio
        item.update(promo_fields(h, price))
    if len(h) >= 2 and h[-2]["t"] == previous:
        before = effective_price(h[-2])
        if price and before and before != price:
            item["prev"] = before       # mudou desde a coleta anterior
    prices = [p for p in map(effective_price, h) if p]
    if price and price == min(prices) < max(prices):
        item["low"] = 1                 # menor preço registrado
    return item


def generate_dashboard(history):
    days = full_days(day_counts(history))
    latest = days[-1] if days else ""
    previous = days[-2] if len(days) >= 2 else None
    index = [index_entry(pid, e, latest, previous) for pid, e in history.items() if e["history"]]
    index.sort(key=lambda x: x["name"].lower())

    os.makedirs(DASHBOARD_DIR, exist_ok=True)
    with open(INDEX_PATH, "w", encoding="utf-8") as f:
        json.dump({
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "latest": latest,
            "previous": previous,
            "count": len(index),
            "products": index,
        }, f, ensure_ascii=False, separators=(",", ":"))

    os.makedirs(PRODUCTS_DIR, exist_ok=True)
    for pid, entry in history.items():
        with open(os.path.join(PRODUCTS_DIR, f"{pid}.json"), "w", encoding="utf-8") as f:
            json.dump(entry, f, ensure_ascii=False, separators=(",", ":"))
    valid = {pid + ".json" for pid in history}
    for fn in os.listdir(PRODUCTS_DIR):
        if fn not in valid:
            os.remove(os.path.join(PRODUCTS_DIR, fn))


def already_collected(history, stamp):
    """True se o dia já tem uma coleta completa."""
    return stamp in full_days(day_counts(history))


def trim_history(history, max_days):
    if not max_days:
        return history
    for entry in history.values():
        if len(entry["history"]) > max_days:
            entry["history"] = entry["history"][-max_days:]
    return history


def collect(limit=None, workers=15, max_days=365, skip_if_collected=False):
    history = load_history()
    stamp = time.strftime("%Y-%m-%d", time.gmtime())
    if skip_if_collected and already_collected(history, stamp):
        print(f"{stamp} já coletado; só regenerando o dashboard.")
        generate_dashboard(history)
        return

    products = fetch_sitemap()
    if limit:
        products = products[:limit]

    print(f"Coletando {len(products)} produtos (workers={workers})...")
    ok = fail = 0

    def work(p):
        return fetch_price(p["id"])

    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for r in ex.map(work, products):
            if r:
                entry = history.setdefault(
                    r["id"], {"id": r["id"], "slug": r["slug"], "name": r["name"], "history": []}
                )
                entry["name"] = r["name"]
                entry["slug"] = r["slug"]
                entry["history"] = [h for h in entry["history"] if h["t"] != stamp]
                entry["history"].append({
                    "t": stamp, "p": r["price"],
                    "pp": r["promotional_price"], "promo": r["promotion"],
                })
                ok += 1
            else:
                fail += 1
            if (ok + fail) % 500 == 0:
                print(f"  ... {ok + fail}/{len(products)} (ok={ok}, fail={fail})")

    trim_history(history, max_days)
    save_history(history)
    generate_dashboard(history)
    print(f"Concluído. ok={ok} fail={fail} | {len(history)} produtos no histórico | max_days={max_days}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="Limita a N produtos (teste)")
    ap.add_argument("--workers", type=int, default=15)
    ap.add_argument("--max-days", type=int, default=365, help="Janela de histórico em dias")
    ap.add_argument("--skip-if-collected", action="store_true",
                    help="Não coleta se o dia já está no histórico; só regenera o dashboard")
    a = ap.parse_args()
    collect(a.limit, a.workers, a.max_days, a.skip_if_collected)
