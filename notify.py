#!/usr/bin/env python3
"""Avisa, por Web Push, quem tem favoritos que baixaram na última coleta.

Cada inscrição é avisada no máximo uma vez por coleta: o servidor (push/worker.js)
guarda o último dia processado, então rodar de novo no mesmo dia não repete avisos.

Variáveis de ambiente: PUSH_API, PUSH_TOKEN, VAPID_PRIVATE_KEY
"""

import json
import os
import re
import sys
import urllib.request

import collect

CONTACT = "https://camobi-top.github.io"     # py-vapid só aceita o domínio, sem caminho
MIN_DROP = 0.03     # quedas menores que 3% não geram aviso
MAX_LINES = 4
SMALL = set("de da do das dos e em com sem para por a o ao no na kg".split())


def pretty(name):
    def word(i, w):
        if re.search(r"\d", w):
            return re.sub(r"(\d)l\b", r"\1L", w.lower())
        return w.lower() if w.lower() in SMALL and i else w.capitalize()
    return " ".join(word(i, w) for i, w in enumerate(name.split()))


def money(v):
    return "R$ " + f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def find_drops(history):
    """(dia da coleta, {id: produto}) com o que baixou desde a coleta anterior."""
    days = collect.full_days(collect.day_counts(history))
    if len(days) < 2:
        return None, {}
    drops = {}
    for pid, entry in history.items():
        if not entry["history"]:
            continue
        p = collect.index_entry(pid, entry, days[-1], days[-2])
        if p.get("prev") and p["price"] <= p["prev"] * (1 - MIN_DROP):
            drops[pid] = p
    return days[-1], drops


def message(items):
    items = sorted(items, key=lambda p: p["price"] / p["prev"])
    if len(items) == 1:
        p = items[0]
        return {"title": f"{pretty(p['name'])} baixou {round((1 - p['price'] / p['prev']) * 100)}%",
                "body": f"De {money(p['prev'])} por {money(p['price'])}", "hash": f"#p={p['id']}"}
    lines = [f"{pretty(p['name'])}: {money(p['prev'])} → {money(p['price'])}" for p in items[:MAX_LINES]]
    if len(items) > MAX_LINES:
        lines.append(f"e mais {len(items) - MAX_LINES}")
    return {"title": f"{len(items)} favoritos baixaram de preço", "body": "\n".join(lines), "hash": "#favoritos"}


def api(path, body=None):
    req = urllib.request.Request(
        os.environ["PUSH_API"].rstrip("/") + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + os.environ["PUSH_TOKEN"],
                 "Content-Type": "application/json", "User-Agent": "price-tracker"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def send(sub, payload):
    """'ok', 'gone' (inscrição cancelada) ou 'error'."""
    from pywebpush import WebPushException, webpush
    try:
        webpush({"endpoint": sub["endpoint"], "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}},
                json.dumps(payload, ensure_ascii=False), vapid_private_key=os.environ["VAPID_PRIVATE_KEY"],
                vapid_claims={"sub": CONTACT}, ttl=86400, timeout=20)
        return "ok"
    except WebPushException as e:
        status = getattr(e.response, "status_code", None)
        if status in (404, 410):
            return "gone"
        print(f"Falha no envio: HTTP {status}")
    except Exception as e:  # uma inscrição com problema não pode impedir as outras
        print(f"Falha no envio: {type(e).__name__}")
    return "error"


def test():
    """Envia uma notificação de teste. Só roda com até 3 inscritos, para não incomodar visitantes."""
    subs = api("/pending?day=9999-12-31")
    print(f"{len(subs)} inscrição(ões)")
    if not 1 <= len(subs) <= 3:
        sys.exit("O teste só roda com 1 a 3 inscrições.")
    payload = {"title": "Teste: avisos funcionando", "body": "Você será avisado quando um favorito baixar.",
               "hash": "#favoritos"}
    results = [send(s, payload) for s in subs]
    print("Resultado:", results)
    if "ok" not in results:
        sys.exit(1)


def main():
    day, drops = find_drops(collect.load_history())
    if not day:
        return
    total = {"ok": 0, "gone": 0, "error": 0, "sem queda": 0}
    failed = set()      # continuam pendentes: a próxima execução do dia tenta de novo
    while True:
        batch = [s for s in api("/pending?day=" + day) if s["endpoint"] not in failed]
        if not batch:
            break
        done, gone = [], []
        for sub in batch:
            items = [drops[i] for i in sub["ids"] if i in drops]
            result = send(sub, message(items)) if items else "sem queda"
            total[result] += 1
            if result == "error":
                failed.add(sub["endpoint"])
            else:
                (gone if result == "gone" else done).append(sub["endpoint"])
        api("/done", {"day": day, "done": done, "gone": gone})
    print(f"Coleta de {day}: {len(drops)} quedas | envios: {total}")
    if total["error"] and not total["ok"]:
        sys.exit("Nenhum aviso foi entregue.")


if __name__ == "__main__":
    test() if "--test" in sys.argv else main()
