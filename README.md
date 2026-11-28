# beltrame-price-tracker

Histórico de preços do [Beltrame Supermercados](https://beltramesupermercados.com.br/)
com **dashboard web estático** (sem servidor).

Coleta diariamente o preço de **todos os produtos** do catálogo (~14.900) direto
da API GraphQL pública (não precisa de login nem de navegador) e gera um HTML
que você abre no navegador.

---

## Como funciona

```
sitemap.xml ──► catálogo (~14.900 {id, slug})
                    │
collect.py (cron) ──► API GraphQL (público, sem login)
                    │      price / promotionalPrice / promotion
                    ▼
              data/prices.db (SQLite)
                    │
                    ▼
              dashboard/data.js ──► dashboard/index.html (Chart.js)
```

- **`collect.py`**: enumera o catálogo pelo `sitemap.xml`, busca o preço de cada
  produto e grava em SQLite, gerando também o `dashboard/data.js`.
- **`dashboard/index.html`**: dashboard estático — busca por produto, gráfico de
  histórico e ranking de maiores variações.

---

## Pré-requisitos

- Python 3.8+ (usa só a biblioteca padrão — sem dependências).

## 1. Testar (25 produtos)

```bash
cd beltrame-price-tracker
python3 collect.py --limit 25
```

## 2. Coletar o catálogo completo

```bash
python3 collect.py
```

(~14.900 produtos; leva alguns minutos. Use `--workers 20` para acelerar.)

## 3. Ver o dashboard

Abra no navegador:

```
dashboard/index.html
```

Ou, se tiver o navegador em linha de comando:

```bash
xdg-open dashboard/index.html
```

> O gráfico usa Chart.js via CDN (precisa de internet).

## 4. Agendar coleta diária (cron)

```cron
# todo dia às 04:00
0 4 * * * cd /home/mohr/git/camobi.top/beltrame-price-tracker && /usr/bin/python3 collect.py >> collect.log 2>&1
```

O histórico acumula no SQLite (`data/prices.db`); cada execução adiciona um
snapshot com a data/hora, então o gráfico cresce dia a dia.

---

## Estrutura

| Arquivo | Papel |
|---|---|
| `collect.py` | Coletor (sitemap → API → SQLite → data.js) |
| `dashboard/index.html` | Dashboard estático (Chart.js) |
| `dashboard/data.js` | Dados gerados (não versionado) |
| `data/prices.db` | SQLite com o histórico (não versionado) |

## Notas

- A API é a mesma usada pelo site (`/storefront/graphql`), loja `storeId=1360`
  (Camobi). Preços e promoções são os exibidos no e-commerce.
- O `data.js` e o SQLite são ignorados no git; basta rodar `collect.py` após
  clonar para gerar o primeiro snapshot.
