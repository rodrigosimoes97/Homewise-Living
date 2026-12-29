from __future__ import annotations

import csv
import logging
import mimetypes
import re
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import urlparse
from xml.sax.saxutils import escape, quoteattr

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore[assignment]
    ZoneInfoNotFoundError = Exception  # type: ignore[assignment]

LOG = logging.getLogger(__name__)

PUBLIC_BASE_URL = "https://homewise-living.pages.dev"
DEFAULT_SITE_TITLE = "Homewise Living"
DEFAULT_CHANNEL_DESCRIPTION = (
    "Practical ideas, thoughtful products, and everyday inspiration for a home you love. "
    "Guides on organization, kitchen, decor, garden, home office, and pets."
)

# XML 1.0 forbids C0 control characters other than tab, LF, CR.
_INVALID_XML_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Slots determinísticos no passado caso Publish date esteja no futuro ao gerar o feed
_SLOT_BACKOFF_MINUTES = {
    "T10:00:00": 90,
    "T13:00:00": 70,
    "T15:30:00": 50,
    "T18:00:00": 30,
    "T20:30:00": 10,
}


def _clean_xml_text(value: object) -> str:
    return _INVALID_XML_CHARS_RE.sub("", str(value or "")).strip()


def _effective_base_url(base_url: str) -> str:
    url = (base_url or PUBLIC_BASE_URL).strip().rstrip("/")
    return url or PUBLIC_BASE_URL.rstrip("/")


def _eastern_tz() -> timezone | object:
    if ZoneInfo is not None:
        try:
            return ZoneInfo("America/New_York")
        except ZoneInfoNotFoundError:
            pass
    return timezone(timedelta(hours=-5))


def _parse_publish_datetime_raw(raw_date: str) -> datetime | None:
    """Converte 'Publish date' (ISO em ET ou com timezone) para datetime UTC imutável, ou None."""
    text = (raw_date or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_eastern_tz())
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass
    try:
        dt = datetime.strptime(text[:10], "%Y-%m-%d").replace(
            hour=10, minute=0, second=0, tzinfo=_eastern_tz()
        )
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _parse_publish_datetime(raw_date: str, now_utc: datetime | None = None) -> datetime:
    """Converte a coluna 'Publish date' para UTC sem oscilar datas futuras (mantém valor real)."""
    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    dt_utc = _parse_publish_datetime_raw(raw_date)
    if dt_utc is None:
        return ref_now.replace(microsecond=0)
    return dt_utc


def _guess_image_mime_type(media_url: str) -> str:
    path = urlparse(media_url).path.lower()
    if path.endswith((".jpg", ".jpeg")):
        return "image/jpeg"
    if path.endswith(".png"):
        return "image/png"
    if path.endswith(".webp"):
        return "image/webp"
    if path.endswith(".gif"):
        return "image/gif"
    guessed, _ = mimetypes.guess_type(path)
    return guessed or "image/jpeg"


def _resolve_local_media_length(media_url: str, docs_dir: Path | None, base_url: str) -> int:
    """Retorna o tamanho em bytes da imagem local em docs/ quando disponível."""
    if not docs_dir or not media_url:
        return 0
    parsed = urlparse(media_url)
    rel_path = parsed.path.lstrip("/")
    if not rel_path:
        return 0
    base_path = urlparse(base_url).path.strip("/")
    if base_path and rel_path.startswith(f"{base_path}/"):
        rel_path = rel_path[len(base_path) + 1 :]
    candidate = docs_dir / rel_path
    try:
        if candidate.exists() and candidate.is_file():
            return candidate.stat().st_size
    except OSError:
        return 0
    return 0


def _slug_from_link(link: str) -> str:
    path = urlparse(link).path.strip("/")
    if path.endswith(".html"):
        path = path[:-5]
    return path


def load_csv_pin_rows(
    pins_dir: Path,
    active_slugs: set[str] | None = None,
    now_utc: datetime | None = None,
    include_future: bool = False,
) -> list[dict[str, str]]:
    """
    Lê todos os arquivos *_pins.csv em `pins_dir`, mantendo os dados
    gerados para o Pinterest, deduplicados por Link e ordenados
    do mais recente para o mais antigo.
    Quando `include_future=False`, retém itens agendados para o futuro até a data chegar,
    mantendo o `<pubDate>` 100% imutável entre execuções.
    """
    if not pins_dir.exists():
        return []

    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    deduped: dict[str, tuple[datetime, dict[str, str]]] = {}
    for csv_path in sorted(pins_dir.glob("*_pins.csv")):
        try:
            with csv_path.open("r", newline="", encoding="utf-8") as handle:
                reader = csv.DictReader(handle)
                for raw_row in reader:
                    row = {k: (v or "").strip() for k, v in raw_row.items() if k}
                    link = row.get("Link", "")
                    title = row.get("Title", "")
                    if not link or not title:
                        continue

                    if active_slugs is not None:
                        slug = _slug_from_link(link)
                        if slug and slug not in active_slugs:
                            continue

                    pub_dt = _parse_publish_datetime(row.get("Publish date", ""), now_utc=ref_now)
                    if not include_future and pub_dt > ref_now:
                        continue
                    deduped[link] = (pub_dt, row)
        except Exception as exc:
            LOG.warning("[RSS] Falha ao ler CSV %s: %s", csv_path.name, exc)

    ordered = sorted(deduped.values(), key=lambda pair: pair[0], reverse=True)
    return [row for _, row in ordered]


def build_rss_xml(
    rows: list[dict[str, str]],
    base_url: str = PUBLIC_BASE_URL,
    site_title: str = DEFAULT_SITE_TITLE,
    channel_description: str = DEFAULT_CHANNEL_DESCRIPTION,
    docs_dir: Path | None = None,
    max_items: int = 600,
    feed_rel_path: str = "feed.xml",
    now_utc: datetime | None = None,
    include_future: bool = False,
) -> str:
    """Constrói XML RSS 2.0 compatível com importação automática do Pinterest Business."""
    public_base = _effective_base_url(base_url)
    clean_rel = feed_rel_path.lstrip("/") or "feed.xml"
    feed_url = f"{public_base}/{clean_rel}"
    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)

    dated_rows: list[tuple[datetime, dict[str, str]]] = []
    for row in rows:
        pub_dt = _parse_publish_datetime(row.get("Publish date", ""), now_utc=ref_now)
        if not include_future and pub_dt > ref_now:
            continue
        dated_rows.append((pub_dt, row))

    if max_items > 0:
        dated_rows = dated_rows[:max_items]
    selected_rows = [row for _, row in dated_rows]
    item_dates = [dt for dt, _ in dated_rows]

    latest_dt = max(item_dates) if item_dates else ref_now
    if latest_dt > ref_now:
        latest_dt = ref_now
    last_build_date = format_datetime(latest_dt)

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            '<rss version="2.0" '
            'xmlns:media="http://search.yahoo.com/mrss/" '
            'xmlns:atom="http://www.w3.org/2005/Atom" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        ),
        "  <channel>",
        f"    <title>{escape(_clean_xml_text(site_title))}</title>",
        f"    <link>{escape(public_base)}/</link>",
        f"    <description>{escape(_clean_xml_text(channel_description))}</description>",
        "    <language>en-us</language>",
        f"    <pubDate>{escape(last_build_date)}</pubDate>",
        f"    <lastBuildDate>{escape(last_build_date)}</lastBuildDate>",
        f"    <atom:link href={quoteattr(feed_url)} rel=\"self\" type=\"application/rss+xml\" />",
    ]

    for row, pub_dt in zip(selected_rows, item_dates):
        title = _clean_xml_text(row.get("Title", ""))
        link = _clean_xml_text(row.get("Link", ""))
        description = _clean_xml_text(row.get("Description", ""))
        media_url = _clean_xml_text(row.get("Media URL", ""))
        thumbnail_url = _clean_xml_text(row.get("Thumbnail", ""))
        board = _clean_xml_text(row.get("Pinterest board", ""))
        keywords_raw = _clean_xml_text(row.get("Keywords", ""))
        pub_date_rfc = format_datetime(pub_dt)
        pub_date_iso = pub_dt.isoformat()

        if not title or not link:
            continue

        lines.append("    <item>")
        lines.append(f"      <title>{escape(title)}</title>")
        lines.append(f"      <link>{escape(link)}</link>")
        lines.append(f'      <guid isPermaLink="true">{escape(link)}</guid>')
        lines.append(f"      <description>{escape(description)}</description>")
        lines.append(f"      <pubDate>{escape(pub_date_rfc)}</pubDate>")
        lines.append(f"      <dc:date>{escape(pub_date_iso)}</dc:date>")
        lines.append(f"      <dc:creator>{escape(_clean_xml_text(site_title))}</dc:creator>")

        categories: list[str] = []
        if board:
            categories.append(board)
        if keywords_raw:
            for kw in keywords_raw.split(","):
                kw_clean = kw.strip()
                if kw_clean and kw_clean not in categories:
                    categories.append(kw_clean)
        for cat in categories:
            lines.append(f"      <category>{escape(cat)}</category>")

        if media_url:
            mime_type = _guess_image_mime_type(media_url)
            byte_length = _resolve_local_media_length(media_url, docs_dir, public_base)
            lines.append(
                f"      <enclosure url={quoteattr(media_url)} length={quoteattr(str(byte_length))} type={quoteattr(mime_type)} />"
            )
            lines.append(
                f"      <media:content url={quoteattr(media_url)} medium=\"image\" type={quoteattr(mime_type)} />"
            )
        if thumbnail_url:
            lines.append(f"      <media:thumbnail url={quoteattr(thumbnail_url)} />")

        lines.append("    </item>")

    lines.append("  </channel>")
    lines.append("</rss>")
    return "\n".join(lines) + "\n"


def write_rss_feed(
    pins_dir: Path,
    out_path: Path,
    base_url: str = PUBLIC_BASE_URL,
    site_title: str = DEFAULT_SITE_TITLE,
    docs_dir: Path | None = None,
    active_slugs: set[str] | None = None,
    max_items: int = 600,
    now_utc: datetime | None = None,
) -> Path:
    """
    Gera `feed.xml` (RSS 2.0) consolidando todos os CSVs em `pins_dir`.
    """
    resolved_docs_dir = docs_dir if docs_dir is not None else out_path.parent
    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    rows = load_csv_pin_rows(pins_dir, active_slugs=active_slugs, now_utc=ref_now)
    xml = build_rss_xml(
        rows=rows,
        base_url=base_url,
        site_title=site_title,
        docs_dir=resolved_docs_dir,
        max_items=max_items,
        feed_rel_path=out_path.name,
        now_utc=ref_now,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(xml, encoding="utf-8")
    LOG.info("[RSS] Feed atualizado: %s (%d itens)", out_path, len(rows[:max_items] if max_items > 0 else rows))
    return out_path


def write_category_rss_feeds(
    pins_dir: Path,
    docs_dir: Path,
    slug_to_tag: dict[str, str],
    base_url: str = PUBLIC_BASE_URL,
    site_title: str = DEFAULT_SITE_TITLE,
    active_slugs: set[str] | None = None,
    max_items: int = 200,
    now_utc: datetime | None = None,
) -> list[Path]:
    """
    Gera feeds RSS 2.0 segmentados por categoria/board em `docs/feeds/{tag}.xml`
    para conectar cada pasta nichada do Pinterest ao seu feed dedicado.
    """
    from .pinterest_seo import US_PINTEREST_BOARDS

    ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    all_rows = load_csv_pin_rows(pins_dir, active_slugs=active_slugs, now_utc=ref_now)

    board_to_tag = {board.lower(): tag for tag, board in US_PINTEREST_BOARDS.items()}
    grouped: dict[str, list[dict[str, str]]] = {tag: [] for tag in US_PINTEREST_BOARDS}

    for row in all_rows:
        slug = _slug_from_link(row.get("Link", ""))
        tag = slug_to_tag.get(slug, "")
        if not tag:
            board = row.get("Pinterest board", "").strip().lower()
            tag = board_to_tag.get(board, "")
        if tag in grouped:
            grouped[tag].append(row)

    feeds_dir = docs_dir / "feeds"
    feeds_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for tag, tag_rows in grouped.items():
        if not tag_rows:
            continue
        board_name = US_PINTEREST_BOARDS.get(tag, tag.replace("-", " ").title())
        out_path = feeds_dir / f"{tag}.xml"
        xml = build_rss_xml(
            rows=tag_rows,
            base_url=base_url,
            site_title=f"{site_title} — {board_name}",
            channel_description=f"{board_name} ideas, practical guides, and visual inspiration from {site_title}.",
            docs_dir=docs_dir,
            max_items=max_items,
            feed_rel_path=f"feeds/{tag}.xml",
            now_utc=ref_now,
        )
        out_path.write_text(xml, encoding="utf-8")
        written.append(out_path)
    return written


def validate_rss_file(xml_path: Path) -> list[str]:
    """Valida integridade XML, ausência de conflitos de merge e unicidade de GUIDs."""
    import xml.etree.ElementTree as ET

    errors: list[str] = []
    if not xml_path.exists():
        return [f"{xml_path}: arquivo não encontrado"]
    raw = xml_path.read_text(encoding="utf-8")
    if "<<<<<<<" in raw or ">>>>>>>" in raw:
        errors.append(f"{xml_path.name}: marcador de conflito de merge encontrado")
        return errors
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        errors.append(f"{xml_path.name}: XML inválido ({exc})")
        return errors

    seen_guids: set[str] = set()
    for item in root.findall("./channel/item"):
        guid = (item.findtext("guid") or "").strip()
        if not guid:
            errors.append(f"{xml_path.name}: <item> sem <guid>")
        elif guid in seen_guids:
            errors.append(f"{xml_path.name}: <guid> duplicado: {guid}")
        else:
            seen_guids.add(guid)
    return errors


def main() -> None:
    import os
    import sys

    repo_root = Path(__file__).resolve().parents[2]
    docs_dir = repo_root / "docs"

    if "--validate" in sys.argv:
        targets = [docs_dir / "feed.xml", *sorted((docs_dir / "feeds").glob("*.xml"))]
        all_errors: list[str] = []
        for target in targets:
            if target.exists():
                all_errors.extend(validate_rss_file(target))
        if all_errors:
            for err in all_errors:
                print(err)
            raise SystemExit(1)
        print(f"RSS validation passed ({len(targets)} feeds)")
        return

    pins_dir = repo_root / "generated" / "pinterest"
    base_url = (os.getenv("BASE_URL") or PUBLIC_BASE_URL).strip().rstrip("/")
    site_title = (os.getenv("SITE_TITLE") or DEFAULT_SITE_TITLE).strip()

    active_slugs: set[str] | None = None
    slug_to_tag: dict[str, str] = {}
    posts_json = docs_dir / "posts.json"
    if posts_json.exists():
        import json

        try:
            posts = json.loads(posts_json.read_text(encoding="utf-8"))
            if isinstance(posts, list):
                active_slugs = set()
                for p in posts:
                    if not isinstance(p, dict):
                        continue
                    slug = str(p.get("slug") or p.get("url") or "").replace(".html", "").strip().lstrip("/")
                    if slug:
                        active_slugs.add(slug)
                        tag = str(p.get("tag") or "").strip()
                        if tag:
                            slug_to_tag[slug] = tag
        except json.JSONDecodeError:
            active_slugs = None

    write_rss_feed(
        pins_dir=pins_dir,
        out_path=docs_dir / "feed.xml",
        base_url=base_url,
        site_title=site_title,
        docs_dir=docs_dir,
        active_slugs=active_slugs,
    )
    if slug_to_tag:
        write_category_rss_feeds(
            pins_dir=pins_dir,
            docs_dir=docs_dir,
            slug_to_tag=slug_to_tag,
            base_url=base_url,
            site_title=site_title,
            active_slugs=active_slugs,
        )


if __name__ == "__main__":
    main()
