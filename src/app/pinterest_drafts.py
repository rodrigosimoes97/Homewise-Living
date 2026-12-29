from __future__ import annotations

import csv
import json
import logging
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

LOG = logging.getLogger(__name__)

# URL base pública do site
PUBLIC_BASE_URL = "https://homewise-living.pages.dev"

# Nome do board conforme o teste.csv
PINTEREST_BOARD = "Homewise Living | Smart Home & Organization"

# Melhores horários para postar no Pinterest (Horário dos EUA - Eastern Time / ET):
# Slot 1: 10:00 AM (Início da manhã / pausas de trabalho)
# Slot 2: 01:00 PM (13:00 - Almoço)
# Slot 3: 03:30 PM (15:30 - Pausa da tarde)
# Slot 4: 06:00 PM (18:00 - Pós-expediente / relaxamento)
# Slot 5: 08:30 PM (20:30 - Horário nobre do Pinterest / noite)
PINTEREST_BEST_HOURS_US = [
    "T10:00:00",
    "T13:00:00",
    "T15:30:00",
    "T18:00:00",
    "T20:30:00",
]

# Espaçamento por tipo de Pin (evita publicar 3 Pins para a mesma URL no mesmo dia no RSS):
# - pin_seo_search: Dia 0, 01:00 ET (06:00 UTC -> já disponível quando o cron roda às 07:10 UTC, pubDate imutável)
# - pin_educational: Dia +3, 10:00 ET
# - pin_problem_solution: Dia +7, 15:30 ET
PIN_RSS_STAGGER_SCHEDULE: dict[str, tuple[int, str]] = {
    "pin_seo_search": (0, "T01:00:00"),
    "pin_educational": (3, "T10:00:00"),
    "pin_problem_solution": (7, "T15:30:00"),
}


def _resolve_publish_date(run_date: date, link: str, slot_index: int | None, existing_count: int) -> str:
    """Calcula Publish date espaçada por criativo (Dia 0 / +3 / +7) para evitar bloqueio por duplicidade."""
    utm_content = ""
    try:
        qs = parse_qs(urlparse(link).query)
        utm_content = (qs.get("utm_content") or [""])[0].strip().lower()
    except Exception:
        utm_content = ""

    if utm_content in PIN_RSS_STAGGER_SCHEDULE:
        offset_days, publish_time = PIN_RSS_STAGGER_SCHEDULE[utm_content]
        return f"{(run_date + timedelta(days=offset_days)).isoformat()}{publish_time}"

    if slot_index is not None:
        idx = min(max(0, slot_index), len(PINTEREST_BEST_HOURS_US) - 1)
    else:
        idx = min(existing_count, len(PINTEREST_BEST_HOURS_US) - 1)
    return f"{run_date.isoformat()}{PINTEREST_BEST_HOURS_US[idx]}"


def write_draft_pack(
    out_dir: Path,
    run_date: date,
    pin_title: str,
    pin_description: str,
    link: str,
    image_path: str,          # caminho relativo da imagem hero (assets/YYYY-MM-DD_slug.jpeg)
    tag: str = "",            # usado para gerar Keywords caso não informadas
    alt_text: str = "",       # ignorado — mantido por compatibilidade retroativa
    slot_index: int | None = None,
    keywords: str = "",       # Frases de busca pré-geradas (opcional)
    intent: str = "",         # Search intent (opcional)
    primary_keyword: str = "",# Keyword principal (opcional)
    board: str = "",          # Pasta do Pinterest (opcional)
    docs_dir: Path | None = None,
    base_url: str = PUBLIC_BASE_URL,
    site_title: str = "Homewise Living",
) -> tuple[Path, Path]:
    """
    Gera CSV no formato exato do Pinterest Bulk Upload (mesmo padrão do teste.csv):
    Title, Media URL, Pinterest board, Thumbnail, Description, Link, Publish date, Keywords

    A Media URL aponta para a imagem hero pública (.jpeg) — não para generated/pinterest/.
    O Publish date distribui horários distintos ao longo do dia (melhores horários dos EUA).
    Também atualiza o feed RSS 2.0 público (`docs/feed.xml`) com as mesmas informações do CSV.
    """
    out_dir.mkdir(parents=True, exist_ok=True)

    effective_base = (base_url or PUBLIC_BASE_URL).strip().rstrip("/") or PUBLIC_BASE_URL

    # Garante URL pública da imagem hero (ex: /assets/2026-09-10_slug.jpeg)
    normalized = Path(image_path).as_posix().lstrip("/")
    media_url = f"{effective_base}/{normalized}"

    # Usa as keywords fornecidas ou gera 5-8 long-tail search phrases
    final_keywords = (keywords or "").strip()
    if not final_keywords:
        final_keywords = _build_keywords(
            title=pin_title,
            tag=tag,
            intent=intent,
            primary_keyword=primary_keyword,
        )

    # Determina o board alvo (prioridade: informado > mapeado por tag > padrão)
    target_board = (board or "").strip()
    if not target_board:
        from .pinterest_seo import US_PINTEREST_BOARDS
        target_board = US_PINTEREST_BOARDS.get(tag, PINTEREST_BOARD)

    # Carrega pins já registrados no dia para determinar o slot atual caso não informado
    json_path = out_dir / f"{run_date.isoformat()}_pins.json"
    payload: list[dict[str, str]] = []
    if json_path.exists():
        try:
            raw = json.loads(json_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                payload = [dict(entry) for entry in raw if isinstance(entry, dict)]
        except json.JSONDecodeError:
            payload = []

    # Determina data/horário espaçados por tipo de Pin (Dia 0 / +3 / +7)
    publish_date = _resolve_publish_date(
        run_date=run_date,
        link=link,
        slot_index=slot_index,
        existing_count=len(payload),
    )

    item = {
        "Title": pin_title,
        "Media URL": media_url,
        "Pinterest board": target_board,
        "Thumbnail": "",          # Pinterest Bulk Upload aceita vazio
        "Description": pin_description,
        "Link": link,
        "Publish date": publish_date,
        "Keywords": final_keywords,
    }

    # Atualiza entrada existente pelo link ou adiciona novo pin
    replaced = False
    for i, p in enumerate(payload):
        if p.get("Link") == link:
            payload[i] = item
            replaced = True
            break
    if not replaced:
        payload.append(item)

    # Fieldnames na ordem exata do teste.csv
    fieldnames = [
        "Title",
        "Media URL",
        "Pinterest board",
        "Thumbnail",
        "Description",
        "Link",
        "Publish date",
        "Keywords",
    ]

    csv_path = out_dir / f"{run_date.isoformat()}_pins.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        # Header sem aspas (padrão Pinterest Bulk Upload — igual ao teste.csv)
        handle.write(",".join(fieldnames) + "\r\n")
        # Valores com aspas usando QUOTE_NONNUMERIC
        writer = csv.DictWriter(handle, fieldnames=fieldnames, quoting=csv.QUOTE_NONNUMERIC)
        writer.writerows(payload)

    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    LOG.info("[PinterestDrafts] Draft salvo: %s com %d keywords", csv_path.name, len(final_keywords.split(",")))

    resolved_docs_dir = docs_dir
    if resolved_docs_dir is None and out_dir.parent.name == "generated":
        resolved_docs_dir = out_dir.parent.parent / "docs"

    if resolved_docs_dir is not None:
        from .rss_feed import write_category_rss_feeds, write_rss_feed

        active_slugs: set[str] | None = None
        slug_to_tag: dict[str, str] = {}
        posts_json = resolved_docs_dir / "posts.json"
        if posts_json.exists():
            try:
                posts_raw = json.loads(posts_json.read_text(encoding="utf-8"))
                if isinstance(posts_raw, list):
                    active_slugs = set()
                    for p in posts_raw:
                        if not isinstance(p, dict):
                            continue
                        slug = str(p.get("slug") or p.get("url") or "").replace(".html", "").strip().lstrip("/")
                        if slug:
                            active_slugs.add(slug)
                            post_tag = str(p.get("tag") or "").strip()
                            if post_tag:
                                slug_to_tag[slug] = post_tag
            except json.JSONDecodeError:
                active_slugs = None

        write_rss_feed(
            pins_dir=out_dir,
            out_path=resolved_docs_dir / "feed.xml",
            base_url=effective_base,
            site_title=site_title,
            docs_dir=resolved_docs_dir,
            active_slugs=active_slugs,
        )
        if slug_to_tag:
            write_category_rss_feeds(
                pins_dir=out_dir,
                docs_dir=resolved_docs_dir,
                slug_to_tag=slug_to_tag,
                base_url=effective_base,
                site_title=site_title,
                active_slugs=active_slugs,
            )

    return csv_path, json_path


def _build_keywords(
    title: str,
    tag: str,
    intent: str = "",
    primary_keyword: str = "",
) -> str:
    """
    Gera de 5 a 8 frases de busca / long-tail keywords naturais para o Pinterest.
    NÃO gera palavras isoladas soltas.
    """
    from .pinterest_seo import generate_search_keywords

    kws = generate_search_keywords(
        topic_name=title,
        title=title,
        tag=tag,
        intent=intent or "guide",
        primary_keyword=primary_keyword,
    )
    return ", ".join(kws)
