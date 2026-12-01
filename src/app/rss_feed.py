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


def _parse_publish_datetime(raw_date: str) -> datetime:
    """Converte a coluna 'Publish date' (ISO em ET) para datetime timezone-aware em UTC."""
    text = (raw_date or "").strip()
    if text:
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
            pass
    return datetime.now(timezone.utc)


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
) -> list[dict[str, str]]:
    """
    Lê todos os arquivos *_pins.csv em `pins_dir`, mantendo exatamente os dados
    gerados para o Pinterest Bulk Upload, deduplicados por Link e ordenados
    do mais recente para o mais antigo.
    """
    if not pins_dir.exists():
        return []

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

                    pub_dt = _parse_publish_datetime(row.get("Publish date", ""))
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
) -> str:
    """Constrói XML RSS 2.0 compatível com importação automática do Pinterest Business."""
    public_base = _effective_base_url(base_url)
    feed_url = f"{public_base}/feed.xml"
    selected_rows = rows[:max_items] if max_items > 0 else rows

    latest_dt = (
        _parse_publish_datetime(selected_rows[0].get("Publish date", ""))
        if selected_rows
        else datetime.now(timezone.utc)
    )
    last_build_date = format_datetime(latest_dt)

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/" xmlns:atom="http://www.w3.org/2005/Atom">',
        "  <channel>",
        f"    <title>{escape(_clean_xml_text(site_title))}</title>",
        f"    <link>{escape(public_base)}/</link>",
        f"    <description>{escape(_clean_xml_text(channel_description))}</description>",
        "    <language>en-us</language>",
        f"    <lastBuildDate>{escape(last_build_date)}</lastBuildDate>",
        f"    <atom:link href={quoteattr(feed_url)} rel=\"self\" type=\"application/rss+xml\" />",
    ]

    for row in selected_rows:
        title = _clean_xml_text(row.get("Title", ""))
        link = _clean_xml_text(row.get("Link", ""))
        description = _clean_xml_text(row.get("Description", ""))
        media_url = _clean_xml_text(row.get("Media URL", ""))
        thumbnail_url = _clean_xml_text(row.get("Thumbnail", ""))
        board = _clean_xml_text(row.get("Pinterest board", ""))
        keywords_raw = _clean_xml_text(row.get("Keywords", ""))
        pub_dt = _parse_publish_datetime(row.get("Publish date", ""))
        pub_date_rfc = format_datetime(pub_dt)

        if not title or not link:
            continue

        lines.append("    <item>")
        lines.append(f"      <title>{escape(title)}</title>")
        lines.append(f"      <link>{escape(link)}</link>")
        lines.append(f'      <guid isPermaLink="true">{escape(link)}</guid>')
        lines.append(f"      <description>{escape(description)}</description>")
        lines.append(f"      <pubDate>{escape(pub_date_rfc)}</pubDate>")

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
) -> Path:
    """
    Gera `feed.xml` (RSS 2.0) consolidando todos os CSVs em `pins_dir`.
    """
    resolved_docs_dir = docs_dir if docs_dir is not None else out_path.parent
    rows = load_csv_pin_rows(pins_dir, active_slugs=active_slugs)
    xml = build_rss_xml(
        rows=rows,
        base_url=base_url,
        site_title=site_title,
        docs_dir=resolved_docs_dir,
        max_items=max_items,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(xml, encoding="utf-8")
    LOG.info("[RSS] Feed atualizado: %s (%d itens)", out_path, len(rows[:max_items] if max_items > 0 else rows))
    return out_path


def main() -> None:
    import os

    repo_root = Path(__file__).resolve().parents[2]
    docs_dir = repo_root / "docs"
    pins_dir = repo_root / "generated" / "pinterest"
    base_url = (os.getenv("BASE_URL") or PUBLIC_BASE_URL).strip().rstrip("/")
    site_title = (os.getenv("SITE_TITLE") or DEFAULT_SITE_TITLE).strip()

    active_slugs: set[str] | None = None
    posts_json = docs_dir / "posts.json"
    if posts_json.exists():
        import json

        try:
            posts = json.loads(posts_json.read_text(encoding="utf-8"))
            if isinstance(posts, list):
                active_slugs = {
                    str(p.get("slug") or p.get("url") or "").replace(".html", "").strip().lstrip("/")
                    for p in posts
                    if isinstance(p, dict)
                }
                active_slugs.discard("")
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


if __name__ == "__main__":
    main()
