#!/usr/bin/env python3
"""Coletor de histórico de preços do Beltrame Supermercados.

Enumera o catálogo pelo sitemap.xml e busca o preço de cada produto na API
GraphQL pública (sem login). Grava em SQLite e gera o data.js do dashboard.

Uso:
    python collect.py --limit 20       # teste (20 produtos)
    python collect.py                  # catálogo completo (~14.900 produtos)
"""

import argparse
import concurrent.futures as cf
import json
import os
import re
import sqlite3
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
DATA_DIR = os.path.join(HERE, "data")
DB_PATH = os.path.join(DATA_DIR, "prices.db")
DASHBOARD_DIR = os.path.join(HERE, "dashboard")


def fetch_sitemap():
    req = urllib.request.Request(f"{BASE}/sitemap.xml", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        xml = r.read().decode("utf-8", "ignore")
    out = []
    for m in re.finditer(r"/produtos/(\d+)/([^<\s]+)", xml):
        out.append({"id": m.group(1), "slug": m.group(2)})
    return out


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
                "id": p["id"],
                "name": p["name"],
                "slug": p.get("slug"),
                "price": pr.get("price"),
                "promotional_price": pr.get("promotionalPrice"),
                "promotion": 1 if pr.get("promotion") else 0,
            }
        except Exception:
            if attempt < 2:
                time.sleep(1 + attempt)
    return None


def init_db():
    os.makedirs(DATA_DIR, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id TEXT PRIMARY KEY, slug TEXT, name TEXT
        )""")
    con.execute("""
        CREATE TABLE IF NOT EXISTS prices (
            product_id TEXT, price REAL, promotional_price REAL, promotion INTEGER,
            collected_at TEXT,
            PRIMARY KEY (product_id, collected_at)
        )""")
    con.commit()
    return con


def generate_dashboard(con):
    rows = con.execute("""
        SELECT p.id, p.slug, p.name, pr.price, pr.promotional_price, pr.promotion, pr.collected_at
        FROM products p JOIN prices pr ON pr.product_id = p.id
        ORDER BY p.name, pr.collected_at
    """).fetchall()
    by_product = {}
    for pid, slug, name, price, promo_price, promotion, ts in rows:
        by_product.setdefault(pid, {"id": pid, "slug": slug, "name": name, "history": []})
        by_product[pid]["history"].append(
            {"t": ts, "p": price, "pp": promo_price, "promo": promotion}
        )
    data = list(by_product.values())
    js = "window.PRICE_DATA = " + json.dumps(data, ensure_ascii=False) + ";\n"
    os.makedirs(DASHBOARD_DIR, exist_ok=True)
    with open(os.path.join(DASHBOARD_DIR, "data.js"), "w", encoding="utf-8") as f:
        f.write(js)
    print(f"data.js gerado com {len(data)} produtos.")


def collect(limit=None, workers=15):
    products = fetch_sitemap()
    if limit:
        products = products[:limit]
    con = init_db()
    collected_at = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
    print(f"Coletando {len(products)} produtos (workers={workers})...")

    ok = fail = 0

    def work(p):
        return p["id"], fetch_price(p["id"])

    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for pid, r in ex.map(work, products):
            if r:
                con.execute(
                    "INSERT OR REPLACE INTO products(id,slug,name) VALUES(?,?,?)",
                    (r["id"], r["slug"], r["name"]),
                )
                con.execute(
                    "INSERT OR IGNORE INTO prices(product_id,price,promotional_price,promotion,collected_at) "
                    "VALUES(?,?,?,?,?)",
                    (r["id"], r["price"], r["promotional_price"], r["promotion"], collected_at),
                )
                ok += 1
            else:
                fail += 1
            if (ok + fail) % 500 == 0:
                print(f"  ... {ok + fail}/{len(products)} (ok={ok}, fail={fail})")

    con.commit()
    print(f"Concluído. ok={ok} fail={fail}")
    generate_dashboard(con)
    con.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="Limita a N produtos (para teste)")
    ap.add_argument("--workers", type=int, default=15, help="Número de workers paralelos")
    a = ap.parse_args()
    collect(a.limit, a.workers)
