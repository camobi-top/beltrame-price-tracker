# beltrame-price-tracker

Histórico de preços do [Beltrame Supermercados](https://beltramesupermercados.com.br/)
com dashboard web estático, publicado via **GitHub Pages**.

🔗 **https://camobi-top.github.io/beltrame-price-tracker/**

## Como funciona

- Um **GitHub Actions** roda `collect.py` diariamente (04:17 BRT, com novas chances às
  09:17 e 14:17 se o dia ainda não foi coletado) e também sob demanda.
- O coletor lê o `sitemap.xml` (~14.900 produtos), busca o preço de cada um na
  API GraphQL pública (sem login) e atualiza `data/history.json`.
- Gera os arquivos estáticos do dashboard (`index.json` + `products/<id>.json`)
  e publica no GitHub Pages.

## Rodar localmente

```bash
python3 collect.py --limit 20             # teste (20 produtos)
python3 collect.py                        # catálogo completo
python3 -m http.server -d dashboard 8000  # servidor local
# abra http://localhost:8000
```

## Notificações

Quem ativa os avisos recebe uma notificação do navegador quando um favorito baixa
3% ou mais, no máximo uma vez por dia. Um Cloudflare Worker (`push/`) guarda as
inscrições (endereço de push + ids dos favoritos), e o `notify.py` envia os avisos
depois do deploy. Enquanto `dashboard/push.json` estiver vazio, o recurso fica oculto.

Configuração (uma vez só, com Node 22+):

```bash
cd push
npx wrangler login
./setup.sh
```

## Estrutura

| Arquivo | Papel |
|---|---|
| `collect.py` | Coletor (sitemap → API → `history.json` → arquivos do dashboard) |
| `notify.py` | Envia as notificações de queda de preço |
| `push/` | Servidor de inscrições (Cloudflare Worker + D1) |
| `data/history.json` | Histórico (fonte de verdade, versionado) |
| `dashboard/index.html` | Dashboard (promoções, quedas e altas, busca, favoritos e histórico por produto) |
| `.github/workflows/deploy.yml` | Coleta diária + deploy no Pages |

## Notas

- O repositório é **público** — o GitHub Pages em plano free exige repositório
  público. Os dados são apenas preços públicos do supermercado.
- Histórico limitado a **365 dias** por padrão (`--max-days`).
- Loja monitorada: Camobi (`storeId=1360`).
