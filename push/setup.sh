#!/usr/bin/env bash
# Configuração única das notificações. Antes: npx wrangler login && gh auth login
# Os segredos vão direto para a Cloudflare e o GitHub; nada é mostrado nem salvo em disco.
set -euo pipefail
cd "$(dirname "$0")"
CONFIG=../dashboard/push.json
if grep -q '"api": *"http' "$CONFIG"; then
  echo "Já configurado. Gerar chaves novas invalidaria todas as inscrições."; exit 1
fi

if grep -q PREENCHIDO_PELO_SETUP wrangler.toml; then
  find_db() { npx wrangler d1 list --json | node -e '
    const t = require("fs").readFileSync(0, "utf8");
    const db = JSON.parse(t.slice(t.indexOf("["))).find(d => d.name === "beltrame-push");
    console.log(db ? db.uuid : "")'; }
  ID=$(find_db)
  if [ -z "$ID" ]; then npx wrangler d1 create beltrame-push </dev/null; ID=$(find_db); fi
  [ -n "$ID" ] || { echo "Banco não encontrado."; exit 1; }
  sed -i "s/PREENCHIDO_PELO_SETUP/$ID/" wrangler.toml
fi
npx wrangler d1 execute beltrame-push --remote --yes --file schema.sql
npx wrangler deploy
read -rp "Cole o endereço https://….workers.dev mostrado acima: " API
API=$(printf '%s' "$API" | tr -d '[:space:]'); API=$(printf '%s' "$API" | sed 's:/*$::')
[[ $API == https://* ]] || { echo "Endereço inválido."; exit 1; }

TOKEN=$(openssl rand -hex 32)
printf '%s' "$TOKEN" | npx wrangler secret put ADMIN_TOKEN
printf '%s' "$TOKEN" | gh secret set PUSH_TOKEN

read -r PRIVATE PUBLIC < <(node -e '
  const e = require("crypto").createECDH("prime256v1"); e.generateKeys();
  const k = Buffer.alloc(32); const p = e.getPrivateKey(); p.copy(k, 32 - p.length);
  console.log(k.toString("base64url"), e.getPublicKey("base64url"))')
printf '%s' "$PRIVATE" | gh secret set VAPID_PRIVATE_KEY
gh variable set PUSH_API --body "$API"
printf '{"api": "%s", "vapid": "%s"}\n' "$API" "$PUBLIC" > "$CONFIG"
echo "Pronto. Falta commitar dashboard/push.json e push/wrangler.toml."
