HOMEWISE LIVING — EDITORIAL FOUNDATION UPGRADE

Act as a Senior Python Engineer, SEO Strategist, and Editorial Systems Architect.

Your task is to upgrade the existing Homewise Living project by implementing the first phase of its editorial growth strategy.

IMPORTANT: Inspect the existing repository before making changes. Preserve the current architecture, publishing pipeline, Cloudflare Pages deployment, Gemini integration, and existing functionality.

Do not rewrite the entire project.

1. ARTICLE CONTENT AUDIT [✅ IMPLEMENTADO]
> Status: Implementado em `src/app/editorial_audit.py` com relatório gerado em `generated/reports/editorial_audit.json` (modo review-first).

Create an automated editorial auditing system to identify published articles that fail to deliver their title promises.

Requirements:

Extract each article's title, H1, headings, and main content.
Detect numerical promises that are not fulfilled (e.g., "44 Best Gifts" without 44 distinct recommendations).
Identify misleading titles, missing sections, repetitive content, and generic AI-generated language.
Generate an editorial quality score from 0–100.
Identify articles requiring updates.
Generate actionable correction recommendations.

Create: src/app/editorial_audit.py

Generate a report: generated/reports/editorial_audit.json

Do not automatically modify published articles. Use a review-first approach.

2. KEYWORD RESEARCH IMPROVEMENT [✅ IMPLEMENTADO]
> Status: Implementado em `src/app/trend_research.py` com banco estruturado em `generated/keyword_opportunities.json`, classificação de intenção de busca, sazonalidade, detecção de cobertura existente e cache configurável.

Upgrade trend_research.py to organize research opportunities around search intent.

For each topic, identify:

Primary keyword.
Secondary keywords.
Long-tail opportunities.
Search intent.
Related questions.
Seasonal relevance.
Existing published articles covering the topic.
Potential content gaps.

Do not invent search volume, keyword difficulty, or ranking metrics.

Use available Google Trends, RSS, Reddit, and other existing research sources.

Create a structured keyword opportunity database.

Output: generated/keyword_opportunities.json

Avoid generating new articles when an existing article already satisfies the same search intent.

3. VERIFIED PRODUCT CATALOG [✅ IMPLEMENTADO]
> Status: `offers.json` atualizado com 36 produtos estruturados nas 6 categorias (6 por categoria) e novo módulo `src/app/product_catalog.py` com separação estrita entre produtos aprovados (`verified`) e pendentes (`generated/unverified_products.json`), sem preços/ASINs/links de afiliados inventados e com suporte a `AMAZON_ASSOCIATES_TAG`.

Upgrade offers.json into a structured editorial product catalog containing 30–50 verified products across the six existing categories:

Home Organization
Kitchen
Decor
Garden
Home Office
Pets

Each product should support:

Product ID.
Product name.
Brand.
Category and subcategory.
Product URL.
Merchant.
Verified price.
Currency.
Product image URL.
Main features.
Advantages and limitations.
Relevant article topics.
Verification status.
Last verification date.
Affiliate URL, when available.

PRODUCT ACCURACY RULES:

Never invent products, prices, ASINs, ratings, or URLs.
Do not mark products as verified without a reliable source.
Keep unverified products separate from approved products.
Do not generate fake affiliate links.
Support future Amazon Associates integration without requiring it immediately.

Prioritize products with strong editorial relevance and evergreen demand.

4. COMMERCIAL OPPORTUNITY DETECTION [✅ IMPLEMENTADO]
> Status: Implementado em `src/app/commercial_opportunities.py` gerando `generated/reports/commercial_opportunities.json`, cruzando categoria, intenção de busca, catálogo verificado/pendente, estrutura do artigo, oportunidades de keywords e dados do GSC (quando disponíveis).

Create a module that identifies which existing articles have the greatest potential for future affiliate monetization.

Create: src/app/commercial_opportunities.py

Analyze:

Article category.
Search intent.
Product relevance.
Available verified products.
Existing article structure.
Keyword opportunities.
Google Search Console performance, when available.

Classify articles as:

Informational.
Commercial potential.
High commercial potential.
Product buying guide opportunity.

Generate: generated/reports/commercial_opportunities.json

Do not force affiliate recommendations into purely informational articles.

5. GOOGLE SEARCH CONSOLE INTEGRATION [✅ IMPLEMENTADO]
> Status: Implementado em `src/app/google_search_performance.py` com suporte à API oficial Search Console v1 (OAuth2/JSON via variáveis de ambiente), análises de CTR/ranking/queda de visibilidade/intenção comercial, fallback gracioso sem credenciais e sanitização de logs, salvando em `generated/google_search_performance.json`.

Create: src/app/google_search_performance.py

Implement integration with the official Google Search Console API.

Support:

OAuth authentication using secure credentials.
Search analytics queries.
Date ranges.
Page-level performance.
Query-level performance.
Clicks.
Impressions.
CTR.
Average position.
Country and device segmentation when useful.

Store processed data in: generated/google_search_performance.json

Identify:

Articles with high impressions and low CTR.
Queries with ranking improvement opportunities.
Articles losing organic visibility.
Pages with commercial search intent.
Keywords already generating organic traffic.

The system must work gracefully when API credentials are unavailable.

Never expose credentials in logs or committed files.

6. PIPELINE INTEGRATION [✅ IMPLEMENTADO]
> Status: `content.py` passou a barrar artigos com promessa numérica não cumprida; `run_daily.py` reutiliza cache de `generated/keyword_opportunities.json`, evita gerar artigos com intenção já satisfeita e seleciona exclusivamente ofertas verificadas via `product_catalog.pick_verified_offer` (com fallback seguro para modo `info`). Auditoria e relatórios permanecem desacoplados da publicação.

Integrate these capabilities into the existing architecture without disrupting:

run_daily.py
content.py
trend_research.py
offers.json
internal_links.py
site.py
Existing Pinterest automation.
Existing Cloudflare deployment.

Separate research, auditing, and reporting from article publication.

Do not automatically publish articles that fail critical editorial validation.

Avoid making every daily execution unnecessarily expensive or slow. Cache research results and reuse existing data when appropriate.

7. TESTING AND DOCUMENTATION [✅ IMPLEMENTADO]
> Status: Suíte `tests/test_editorial_foundation.py` adicionada (25 testes totais passando em `unittest discover tests`) e `README.md` atualizado com novos módulos, variáveis de ambiente, configuração de APIs, relatórios gerados e instruções de execução e testes.

Add automated tests for:

Numerical title promise validation.
Keyword opportunity deduplication.
Product verification.
Commercial opportunity classification.
Google Search Console API error handling.
Missing credentials.
Existing pipeline compatibility.

Update README.md with:

New modules.
Environment variables.
API configuration.
Execution instructions.
Generated reports.
Testing instructions.

Run the existing test suite and all relevant new tests.

8. IMPLEMENTATION RULES

Before coding:

Inspect the repository.
Read the current data schemas.
Identify reusable functions.
Identify compatibility risks.
Propose a concise implementation plan.

Then implement the changes.

Do not replace working functionality without a technical reason.

Do not introduce unnecessary dependencies.

Keep all existing public URLs and published articles intact.

At completion, provide:

Files created.
Files modified.
Features implemented.
API credentials required.
Tests executed and results.
Remaining manual configuration.
Any limitations.

SUCCESS CRITERIA:

Homewise Living must gain the ability to audit existing articles, identify keyword opportunities, maintain a verified product catalog, prioritize commercially relevant content, and make editorial decisions using real Google Search Console data.

The objective is not to publish more articles.

The objective is to build a more intelligent, data-driven, trustworthy editorial platform.