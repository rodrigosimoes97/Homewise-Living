# Homewise Living — Editorial Home & Lifestyle Platform

Plataforma editorial e guia de compras de afiliados voltada para o mercado dos Estados Unidos, focada em organização da casa, cozinha, decoração de interiores, jardinagem, home office, casa inteligente e convivência com pets.

O projeto combina uma estética editorial minimalista (**Architectural Editorial / Scandinavian Minimalism**) com um pipeline automatizado de ponta a ponta em Python: pesquisa de tendências, geração de artigos com **Gemini AI**, deduplicação semântica, curadoria de imagens e geração de Pins verticais (**Pexels + Pillow**), feeds **RSS 2.0** segmentados para o Pinterest, validação técnica de SEO/links e publicação estática no **Cloudflare Pages** (`https://homewise-living.pages.dev`).

---

## 📌 Sumário
- [Visão Geral e Pilares](#-visão-geral-e-pilares)
- [Identidade Visual e Design System](#-identidade-visual-e-design-system)
- [Arquitetura do Pipeline](#-arquitetura-do-pipeline)
- [Categorias, Editorias e Boards](#-categorias-editorias-e-boards)
- [Sistema de Afiliados e Monetização](#-sistema-de-afiliados-e-monetização)
- [Automação de Pinterest, RSS e Performance](#-automação-de-pinterest-rss-e-performance)
- [Configuração e Variáveis de Ambiente](#-configuração-e-variáveis-de-ambiente)
- [Estrutura do Repositório](#-estrutura-do-repositório)
- [Execução Local, Manutenção e Testes](#-execução-local-manutenção-e-testes)
- [Workflows e Deploy (GitHub Actions + Cloudflare)](#-workflows-e-deploy-github-actions--cloudflare)

---

## 🏡 Visão Geral e Pilares

O **Homewise Living** (*"Smart ideas for a better home"*) é um portal estático de conteúdo prático e inspirador para o público norte-americano interessado em organização, design funcional e melhoria contínua do lar.

### Pilares da Plataforma
1. **Design System Editorial & Galeria Bento**: Layout minimalista com tipografia editorial, tabela de conteúdo automática (*TOC*), blocos de dilema/solução, *quick wins*, galeria multi-imagem em estilo *Bento* com carrossel horizontal e *lightbox* interativo.
2. **Arquitetura Estática com Clean URLs**: Páginas HTML pré-renderizadas em `docs/` sem dependência de banco de dados ou CMS, configuradas com `wrangler.jsonc` e `_headers` para segurança e MIME types corretos no Cloudflare Pages.
3. **SEO Técnico e Dados Estruturados**: URLs canônicas sem `.html`, `sitemap.xml` automatizado, `robots.txt`, Open Graph, Twitter Cards e Schema.org (`Article`, `FAQPage`, `BreadcrumbList`, além de suporte a `Recipe`).
4. **Deduplicação Semântica e Controle de Qualidade**: Embeddings via `sentence-transformers` (`all-MiniLM-L6-v2`) comparados por similaridade de cosseno para evitar conteúdo repetido (`BLOCK` > 0.85, `REWRITE` > 0.70), somados à validação editorial (mínimo de 600 palavras, blocos estruturais obrigatórios e fontes externas confiáveis).
5. **Motor Triplo para Pinterest + Feeds RSS 2.0**: Geração de 3 Pins verticais 2:3 (`1000×1500` JPEG) por artigo com fontes *portrait* nativas, colagem multi-foto, *preview bullets* reais do artigo e botões/CTAs duplos de clique e save, exportação para Bulk Upload (CSV/JSON) com parâmetros UTM e atualização automática dos feeds RSS (`docs/feed.xml` e `docs/feeds/{tag}.xml`).

---

## 🎨 Identidade Visual e Design System

### 1. Site Editorial (`src/app/style.css` e `src/app/site.py`)
O site adota uma paleta inspirada no minimalismo escandinavo (*Alabaster & Charcoal*):
- **Primary Background (`--bg-primary`)**: `#F4F4F0`
- **Secondary Background (`--bg-secondary`)**: `#EAEAE4`
- **Card Surface (`--bg-card`)**: `#FFFFFF`
- **Subtle Surface (`--bg-subtle`)**: `#EEEEE9`
- **Footer Surface (`--bg-footer`)**: `#1E1E1C`
- **Primary Brand / Text (`--brand-forest` / `--text-primary`)**: `#1A1A18`
- **Secondary Brand (`--brand-sage`)**: `#E6E5DF`
- **Accent (`--accent-terracotta`)**: `#7B776D`
- **Secondary Text (`--text-secondary`)**: `#3E3E39` | **Muted (`--text-muted`)**: `#82827A`
- **Borders (`--border-color` / `--border-strong`)**: `#E2E2DA` / `#C9C9BF`

### 2. Tipografia Editorial
- **Títulos e Headings (`--font-serif`)**: `Instrument Serif` (via Google Fonts)
- **Corpo e Interface (`--font-sans`)**: `Plus Jakarta Sans` (pesos 400–800)

### 3. Paleta e Tipografia dos Pins Verticais (`src/app/images.py`)
Para máximo contraste, legibilidade mobile e taxa de cliques/saves no feed do Pinterest, as artes geradas pelo Pillow adotam a paleta *Modern Organic Living* atualizada: Forest Green (`#2A4033`), Warm Ivory (`#F8F5EF`), Warm Terracotta (`#BC8052`), Charcoal (`#1C201D`) e Slate Muted (`#4C564F`), combinando headings em **Serif Bold** (`Georgia` / `Liberation Serif` / `DejaVu Serif`) com badges, subtítulos e botões CTA vetoriais em **Sans Bold**.

---

## 🏗️ Arquitetura do Pipeline

O fluxo principal (`python -m src.app.run_daily`) executa as etapas abaixo com tolerância a falhas e até `max(6, posts_per_day * 5)` tentativas para cumprir a meta diária:

```mermaid
flowchart TD
    A["1. Sync Analytics CSV + Pesquisa de Tendências (Trends, RSS, Reddit)"] --> B["2. Seleção de Tópico, Modo (info/offer) e Editorial Brief"]
    B --> C["3. Geração Estruturada via Gemini AI (failover de chaves/modelos)"]
    C --> D["4. Auditoria Título-Conteúdo + Segurança Factual + Deduplicação Semântica (até 2 reescritas)"]
    D --> E["5. Injeção de Links Internos (internal_links.py)"]
    E --> F["6. Download Pexels: Hero (.jpeg) + Galeria (4 fotos) + Portrait (3 fotos) + 3 Pins 1000x1500"]
    F --> G["7. Publicação HTML, Bento/Carousel, Schema.org, Sitemap e Indexes"]
    G --> H["8. Exportação Pinterest (CSV/JSON + RSS feed.xml / feeds/*.xml + API opcional)"]
```

### Detalhes dos Módulos Principais
- **Pesquisa de Tendências e Oportunidades (`trend_research.py`)**: Coleta sinais reais dos EUA via `pytrends` (Google Trends), feeds RSS (Apartment Therapy, The Spruce, Architectural Digest, Better Homes & Gardens, Bob Vila) e Reddit, organiza por *search intent*, sazonalidade e lacunas de conteúdo em `generated/keyword_opportunities.json` (com cache de 24h) e evita gerar artigos redundantes para intenções já satisfeitas.
- **Editorial Brief e Auditoria Título-Conteúdo (`editorial_brief.py`, `title_content_audit.py`)**: Gera um brief estruturado antes da redação, verifica canibalização de palavras-chave, audita consistência entre título, promessa numérica, introdução, H2s e segurança doméstica/afiliados, disparando até `MAX_REWRITE_ATTEMPTS=2` reescritas direcionadas antes de publicar ou descartar.
- **Auditoria Editorial & Inteligência Comercial (`editorial_audit.py`, `commercial_opportunities.py`, `google_search_performance.py`)**: Módulos desacoplados (*review-first*) para auditar promessas numéricas e qualidade editorial (`0–100`), cruzar dados reais do Google Search Console e classificar potencial comercial sem forçar afiliados em conteúdos informacionais.
- **Balanceamento de Categorias (`topics.py`)**: Alterna entre 24 tópicos distribuídos nas 6 editorias prioritárias, evitando repetição consecutiva de tags e equilibrando `tag_counts`.
- **Cliente Gemini (`gemini_client.py`)**: Rotaciona até 4 chaves (`GEMINI_API_KEY_1..4`), trata rate limits (`429` com `Retry-After`) e erros transitórios `5xx`, com fallback automático entre os modelos `gemini-3.6-flash` e `gemini-3.8-flash`.
- **Links Internos (`internal_links.py` e `site.py`)**: Substitui os 5 placeholders `#recent-1..5` e adiciona recomendações contextuais com base na sobreposição de termos e categoria.

---

## 📂 Categorias, Editorias e Boards

O conteúdo do **Homewise Living** é organizado em 6 categorias principais (24 tópicos fixos + tópicos dinâmicos de tendências), cada uma com seu hub físico em `docs/tag/`, feed RSS dedicado e board correspondente no Pinterest:

| Categoria (`tag`) | Hub no Site | Board no Pinterest (`US_PINTEREST_BOARDS`) | Feed RSS Dedicado |
|-------------------|-------------|---------------------------------------------|-------------------|
| `home-organization` | `/tag/home-organization` | *Home Organization & Storage Solutions* | `/feeds/home-organization.xml` |
| `kitchen` | `/tag/kitchen` | *Kitchen Essentials & Organization* | `/feeds/kitchen.xml` |
| `decor` | `/tag/decor` | *Home Decor & Interior Styling* | `/feeds/decor.xml` |
| `garden` | `/tag/garden` | *Gardening & Outdoor Living* | `/feeds/garden.xml` |
| `home-office` | `/tag/home-office` | *Home Office & Smart Living* | `/feeds/home-office.xml` |
| `pets` | `/tag/pets` | *Pet-Friendly Home Ideas* | `/feeds/pets.xml` |

*(Nota: os arquivos em `docs/feeds/{tag}.xml` são gerados conforme existem posts publicados e pins registrados na respectiva tag.)*

---

## 💎 Sistema de Afiliados e Monetização

O pipeline alterna entre artigos informativos (`mode="info"`) e artigos com recomendação de produtos (`mode="offer"`), buscando atingir uma proporção alvo próxima de 30% de artigos com oferta.

- **Catálogo Estruturado (`offers.json` + `src/app/product_catalog.py`)**: Contém 36 produtos evergreen distribuídos nas 6 categorias (6 por categoria), com marca, subcategoria, URL do comerciante, preço verificado (`null` até verificação oficial), recursos, vantagens, limitações e status de verificação. Produtos não verificados ficam estritamente separados (`generated/unverified_products.json`), e o `run_daily.py` utiliza apenas itens `verified` (revertendo para `mode="info"` quando não há produtos verificados disponíveis).
- **Integração Amazon Associates (Opcional)**: Suporte à tag de afiliado via `AMAZON_ASSOCIATES_TAG` aplicada somente sobre produtos verificados com URL da Amazon, sem geração de links falsos.
- **Conformidade FTC**: Artigos gerados no modo `offer` exigem a inclusão da declaração explícita `"Disclosure: This page may contain affiliate links."` além da página institucional `/about`.

---

## 📌 Automação de Pinterest, RSS e Performance

Para cada artigo publicado, o sistema gera **3 Pins estratégicos** (`generate_triple_pins` em `src/app/pinterest_seo.py`), priorizando fotos verticais nativas (`fetch_pin_portrait_images`, salvas em `generated/pinterest/sources/`) combinadas com o pool de hero e galeria, com copy de overlay separada do título SEO (`build_overlay_copy`) e layouts focados em conversão em `docs/assets/pins/`:

1. **`educational`** (*layout `editorial_split`*, crop `center`): Cabeçalho editorial dinâmico sem espaço morto, título em Serif Bold, subtítulo de benefício, até 2 *preview bullets* reais extraídos dos H2 do artigo (`extract_article_highlights`) e botão CTA vetorial (`READ FULL GUIDE ->`) + `SAVE FOR LATER`.
2. **`problem_solution`** (*layout `clean_top_card`*, crop `left`): Mantém os 56% superiores da fotografia limpos, ancora um cartão de dor/solução no terço inferior com borda dupla e botão de saída (`SEE ALL X FIXES ->`) + `SAVE THIS FIX`.
3. **`seo_search`** (*layout `collage_or_magazine`*, crop `right`): Gera uma **colagem multi-foto (2 ou 3 imagens)** quando há fotos secundárias disponíveis (com fallback para *Magazine Hero* aprimorado com 1 imagem), banner flutuante com termo de busca e botão `VIEW ALL X IDEAS ->` + `SAVE THESE IDEAS`.

### Copy Orientada a Cliques e Saves, Bulk Upload e RSS
- **CTAs duplos obrigatórios (`ensure_click_save_cta`)**: Todas as descrições de Pins (inclusive as retornadas pelo Gemini) passam por validação e normalização para manter entre `140–260` caracteres com gancho inicial e CTA explícito tanto de **clique/leitura** quanto de **save**.
- **Arquivos diários**: `generated/pinterest/YYYY-MM-DD_pins.csv` e `.json`, com agendamento distribuído nos horários de pico nos EUA (Eastern Time): `10:00`, `13:00`, `15:30`, `18:00` e `20:30` e rastreamento via `utm_content`.
- **Feeds RSS 2.0 (`src/app/rss_feed.py`)**: Atualiza `docs/feed.xml` (consolidado, até 600 itens) e `docs/feeds/{tag}.xml` (até 200 itens por categoria) com tags `<enclosure>`, `<media:content>`, `<dc:date>` e ajuste automático para não emitir datas futuras.
- **Publicação direta via API (`src/app/pinterest_api.py`)**: Opcional via `https://api.pinterest.com/v5/pins` quando `PINTEREST_ENABLE_PUBLISH=1`.
- **Rastreamento de Performance (`src/app/pinterest_performance.py`)**: Registra os pins em `generated/pinterest_performance.json`, sincroniza automaticamente o CSV mais recente de *Pinterest Analytics Overview* na raiz do repositório (`sync_latest_analytics_csv`), calcula `engagement_rate`, `pin_click_rate`, `save_rate`, `outbound_ctr` e `click_to_outbound_rate`, identifica gargalos (`bottlenecks`) e ranqueia *intents*, *tags* e tópicos por pontuação ponderada (`saves*3.0 + outbound_clicks*2.5 + engagements*1.0 + impressions*0.005`).

---

## ⚙️ Configuração e Variáveis de Ambiente

Configure as variáveis localmente (no shell ou `.env`) e nos *Secrets/Variables* do GitHub Actions:

| Variável | Obrigatória | Padrão | Descrição |
|----------|-------------|--------|-----------|
| `GEMINI_API_KEY_1` | **Sim** | — | Chave principal da API do Google Gemini. |
| `GEMINI_API_KEY_2..4` | Não | — | Chaves reserva para failover automático em caso de limite de cota (`429`) ou erro. |
| `GEMINI_MODEL` | Não | `gemini-3.6-flash` | Modelo Gemini primário (`gemini-3.8-flash` é usado como fallback). |
| `PEXELS_API_KEY` | **Sim** | — | Chave da API do Pexels para download das imagens hero e galeria. |
| `BASE_URL` | Não | `https://homewise-living.pages.dev` | Domínio canônico público do site. |
| `SITE_TITLE` | Não | `Homewise Living` | Nome exibido no site, feeds RSS e marca dos Pins. |
| `CONTACT_EMAIL` | Não | `contact.homewiseliving@gmail.com` | E-mail exibido nas páginas `/contact`, `/about`, `/privacy-policy` e `/terms`. |
| `POSTS_PER_DAY` | Não | `1` | Meta de artigos publicados por execução diária. |
| `POSTS_PER_WEEK` | Não | `7` | Limite semanal de dias com geração ativa. |
| `TZ` | Não | `UTC` | Timezone base das configurações. |
| `PINTEREST_ACCESS_TOKEN` | Não | — | Token OAuth para publicação direta via API v5 do Pinterest. |
| `PINTEREST_BOARD_ID` | Não | — | ID do board padrão para publicação direta via API. |
| `PINTEREST_ENABLE_PUBLISH` | Não | `0` | Habilita (`1`/`true`) ou desabilita (`0`) publicação direta via API do Pinterest. |
| `INDEXNOW_KEY` | Não | — | Chave usada pelo workflow `daily.yml` para notificar o IndexNow após o push. |
| `PREVIEW_TOKEN` | Não | — | Token usado pelo workflow `preview.yml` para publicar previews no repositório `Pin-preview`. |
| `GSC_CLIENT_ID` | Não | — | Client ID OAuth2 para acesso à Google Search Console API. |
| `GSC_CLIENT_SECRET` | Não | — | Client Secret OAuth2 para acesso à Google Search Console API. |
| `GSC_REFRESH_TOKEN` | Não | — | Refresh Token OAuth2 para acesso à Google Search Console API. |
| `GSC_CREDENTIALS_JSON` | Não | — | Caminho local para JSON OAuth (*authorized user*) ou *service account* do GSC (alternativa às variáveis acima). |
| `GSC_SITE_URL` | Não | `BASE_URL` | Propriedade configurada no Google Search Console (ex.: `https://homewise-living.pages.dev/` ou `sc-domain:...`). |
| `AMAZON_ASSOCIATES_TAG` | Não | — | Tag de afiliado da Amazon Associates aplicada apenas em produtos verificados. |

### Configuração da Google Search Console API
1. Habilite a **Google Search Console API** no Google Cloud Console e gere credenciais OAuth2 (escopo `https://www.googleapis.com/auth/webmasters.readonly`) ou *Service Account* adicionada como usuária da propriedade no Search Console.
2. Configure `GSC_CLIENT_ID`, `GSC_CLIENT_SECRET` e `GSC_REFRESH_TOKEN` (ou `GSC_CREDENTIALS_JSON` apontando para arquivo fora do Git) e `GSC_SITE_URL`.
3. Caso as credenciais não estejam configuradas, `google_search_performance.py` grava um fallback com `"status": "unavailable"` sem interromper o pipeline e nunca registra segredos nos logs.

---

## 📁 Estrutura do Repositório

```text
Homewise Living/
├── .github/
│   └── workflows/
│       ├── daily.yml               # Execução agendada (07:10 UTC), validação, commit e ping sitemap/IndexNow
│       ├── delete_post.yml         # Remoção manual de post por slug (+ opção --delete-hero)
│       └── preview.yml             # Publicação automática da branch dev para rodrigosimoes97/Pin-preview
├── docs/                           # Raiz estática publicada no Cloudflare Pages
│   ├── assets/                     # Imagens hero/galeria (.jpeg), pins/ (2:3) e style.css
│   ├── feeds/                      # Feeds RSS 2.0 segmentados por categoria ({tag}.xml)
│   ├── tag/                        # Páginas de hub por categoria (decor.html, kitchen.html, etc.)
│   ├── index.html                  # Homepage editorial
│   ├── about.html                  # Página institucional e política de afiliados
│   ├── 404.html                    # Página de erro customizada
│   ├── posts.json                  # Índice JSON dos artigos publicados
│   ├── feed.xml                    # Feed RSS 2.0 consolidado de Pins/artigos
│   ├── sitemap.xml                 # Sitemap XML canônico (sem .html)
│   ├── robots.txt                  # Regras de rastreamento e declaração do sitemap
│   └── _headers                    # Headers HTTP (Content-Type de XML/RSS e segurança)
├── generated/                      # Estado, índices e saídas de automação
│   ├── logs/                       # Logs do sistema, trends, duplicatas e Pinterest API
│   ├── pinterest/                  # Pacotes diários YYYY-MM-DD_pins.csv, .json e sources/ (portrait)
│   ├── reports/                    # Relatórios editoriais e comerciais (editorial_audit.json, commercial_opportunities.json)
│   ├── content_index.json          # Embeddings semânticos dos artigos publicados
│   ├── google_search_performance.json # Métricas e oportunidades orgânicas do Google Search Console
│   ├── keyword_opportunities.json  # Banco estruturado de keywords por intenção de busca
│   ├── pinterest_performance.json  # Histórico de Pins e métricas de performance
│   ├── state.json                  # Estado de execução, contadores de tags e rotação de tópicos
│   └── unverified_products.json    # Produtos do catálogo ainda pendentes de verificação de preço/fonte
├── src/
│   └── app/
│       ├── commercial_opportunities.py # Classificação comercial dos artigos e aderência ao catálogo
│       ├── config.py               # Leitura e validação de variáveis de ambiente
│       ├── content.py              # Prompt editorial, normalização de tags e validação de qualidade
│       ├── content_cleanup.py      # Limpeza de duplicatas por slug, sync de posts.json e assets órfãos
│       ├── delete_post.py          # CLI para excluir artigo e reconstruir índices do site
│       ├── duplicate_checker.py    # Detector de similaridade semântica (all-MiniLM-L6-v2)
│       ├── editorial_audit.py      # Auditoria editorial review-first (promessas numéricas, lacunas e score 0–100)
│       ├── editorial_brief.py      # Planejamento estruturado de tópico, keyword primária e intenção editorial
│       ├── gemini_client.py        # Cliente REST do Gemini com retry, backoff e rotação de chaves/modelos
│       ├── google_search_performance.py # Integração oficial com Google Search Console API v1
│       ├── images.py               # Download Pexels (hero, galeria e portrait) e geração de Pins 1000×1500
│       ├── indexing.py             # Stub depreciado da Google Indexing API (substituída por Sitemap + IndexNow)
│       ├── internal_links.py       # Seleção de links internos relacionados por palavras-chave
│       ├── pinterest_api.py        # Integração opcional com Pinterest API v5
│       ├── pinterest_drafts.py     # Exportação de CSV/JSON para Bulk Upload e atualização de RSS
│       ├── pinterest_performance.py# Rastreamento de métricas, parser Analytics Overview e diagnóstico de gargalos
│       ├── pinterest_seo.py        # Geração de 3 variações de Pin, overlay copy, CTAs duplos, boards e keywords US
│       ├── product_catalog.py      # Validação, separação (aprovados vs pendentes) e Amazon Associates opcional
│       ├── repair_site.py          # Re-renderização de posts, canonicals, galeria e reconstrução de pins
│       ├── rss_feed.py             # Gerador de feeds RSS 2.0 (principal e por categoria)
│       ├── run_daily.py            # Orquestrador principal do pipeline diário
│       ├── site.py                 # Motor de renderização HTML, Schema.org, Bento/Carousel e CSS
│       ├── state.py                # Persistência de state.json
│       ├── style.css               # Folha de estilos base do Design System
│       ├── title_content_audit.py  # Auditoria de consistência título-conteúdo, segurança factual e Pinterest
│       ├── titles.py               # Gerador local de sugestões de títulos (e prompt legado)
│       ├── topics.py               # Catálogo de 24 tópicos e algoritmo de seleção balanceada
│       ├── trend_research.py       # Coleta de tendências e banco keyword_opportunities.json por intenção
│       ├── validate_links.py       # Validador de integridade de links internos em docs/
│       └── verify_seo.py           # Verificador isolado de sitemap, canonicals, robots e tags
├── tests/
│   ├── test_article_layout.py      # Testes de galeria multi-imagem, Bento/carousel, lightbox e idempotência
│   ├── test_editorial_foundation.py# Testes de auditoria, promessa numérica, keywords, catálogo, GSC e oportunidades
│   ├── test_rss_feed.py            # Testes do feed RSS 2.0, datas futuras e imagem vertical 2:3 (incl. colagem)
│   ├── test_seo_and_quality.py     # Testes de sitemap, _headers, links, canonicals, qualidade, CTAs e Analytics CSV
│   └── test_title_content_alignment.py # Testes de Editorial Brief, auditoria título-conteúdo, segurança e reescritas
├── offers.json                     # Catálogo estruturado de produtos (36 itens nas 6 categorias)
├── pyproject.toml                  # Metadados do pacote Python (>=3.11) e dependências
├── requirements.txt                # Dependências principais para instalação rápida / CI
└── wrangler.jsonc                  # Configuração de assets estáticos (docs/) para Cloudflare
```

---

## 🧪 Execução Local, Manutenção e Testes

### 1. Configuração do Ambiente (Python >= 3.11)
```bash
python -m venv venv
venv\Scripts\activate          # Windows (PowerShell/CMD)
# source venv/bin/activate     # Linux/macOS
pip install -r requirements.txt
```

### 2. Executar Pipeline Diário
```bash
python -m src.app.run_daily
```

### 3. Auditoria, Pesquisa, Catálogo e Relatórios
- **Auditoria editorial dos artigos publicados** (gera `generated/reports/editorial_audit.json` sem alterar HTMLs):
  ```bash
  python -m src.app.editorial_audit
  ```
- **Pesquisa de palavras-chave por intenção de busca** (gera `generated/keyword_opportunities.json`):
  ```bash
  python -m src.app.trend_research
  ```
- **Validação e separação do catálogo de produtos** (separa pendentes em `generated/unverified_products.json`):
  ```bash
  python -m src.app.product_catalog
  ```
- **Coleta do Google Search Console** (gera `generated/google_search_performance.json`):
  ```bash
  python -m src.app.google_search_performance
  ```
- **Detecção de oportunidades comerciais** (gera `generated/reports/commercial_opportunities.json`):
  ```bash
  python -m src.app.commercial_opportunities
  ```

### 4. Utilitários de Manutenção
- **Reparar/re-renderizar site, sitemap, RSS e canonicals**:
  ```bash
  python -m src.app.repair_site
  # Opcionais:
  python -m src.app.repair_site --fetch-gallery --rebuild-pins
  ```
- **Regenerar apenas os feeds RSS (`docs/feed.xml` e `docs/feeds/*.xml`)**:
  ```bash
  python -m src.app.rss_feed
  ```
- **Remover um artigo específico**:
  ```bash
  python -m src.app.delete_post --slug nome-do-slug --delete-hero
  ```
- **Limpeza de duplicatas e assets órfãos** (usa *dry-run* por padrão; passe `--commit` para aplicar):
  ```bash
  python -m src.app.content_cleanup
  python -m src.app.content_cleanup --commit
  ```

### 5. Testes e Validações
```bash
python -m unittest discover tests -v
python -m src.app.validate_links
python -m src.app.verify_seo
```
*(Suíte atual em `tests/`: 25 testes cobrindo layout/galeria, fundação editorial/GSC/afiliados, feeds RSS e SEO/qualidade.)*

---

## 🚀 Workflows e Deploy (GitHub Actions + Cloudflare)

- **Cloudflare Pages / Wrangler**: Publicação automática a partir da branch `main` servindo o diretório `docs/` (configurado também em `wrangler.jsonc`).
- **`.github/workflows/daily.yml`**: Agendado diariamente às `07:10 UTC` (ou via `workflow_dispatch`). Executa `src.app.run_daily`, valida links com `src.app.validate_links`, faz commit em `docs/` e `generated/`, e realiza ping no Google Sitemap e IndexNow.
- **`.github/workflows/delete_post.yml`**: Permite remover um post publicado via `workflow_dispatch` informando o `slug` (com opção de apagar a imagem hero) e valida os links antes de comitar.
- **`.github/workflows/preview.yml`**: Executado em pushes na branch `dev` (ou manualmente), gera o conteúdo e sincroniza `docs/` para o repositório de preview `rodrigosimoes97/Pin-preview`.
