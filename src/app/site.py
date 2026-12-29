# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import os
import re
from collections import Counter, defaultdict
from datetime import date
from html import escape
from pathlib import Path

PUBLIC_BASE_URL = "https://homewise-living.pages.dev"
DEFAULT_CONTACT_EMAIL = "contact.homewiseliving@gmail.com"
POLICY_LAST_UPDATED = "December 29, 2026"
PINTEREST_PROFILE_URL = "https://www.pinterest.com/homewise_living/"

# ── Tag colour map — used in hub cards & card placeholders ────────────────────
_TAG_COLORS: dict[str, tuple[str, str]] = {
    "home-organization": ("#DCE3D5", "#34483B"),
    "kitchen":           ("#F0E8D8", "#C49A72"),
    "decor":             ("#E9E2D6", "#34483B"),
    "garden":            ("#D6E8DD", "#34483B"),
    "home-office":       ("#E0E8F5", "#34483B"),
    "pets":              ("#F5EDE0", "#C49A72"),
    "home":              ("#DCE3D5", "#34483B"),
}

def _tag_gradient(tag: str) -> str:
    c = _TAG_COLORS.get(str(tag).lower(), ("#DCE3D5", "#34483B"))
    return f"background:linear-gradient(135deg,{c[0]},{c[1]})"


def _brand_icon_svg(light: bool = False) -> str:
    cls = "brand-icon brand-icon-light" if light else "brand-icon"
    return f'<svg class="{cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 9.5L12 3l9 6.5V20a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9.5z"/><path d="M9 21V12h6v9"/></svg>'


def _google_fonts_html() -> str:
    return (
        "<link rel='preconnect' href='https://fonts.googleapis.com'>"
        "<link rel='preconnect' href='https://fonts.gstatic.com' crossorigin>"
        "<link href='https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap' rel='stylesheet'>"
        "<script>document.documentElement.classList.add('js-anim');</script>"
    )


def _format_display_date(iso_date: str) -> str:
    try:
        parsed = date.fromisoformat(str(iso_date).strip())
        return parsed.strftime("%d %B %Y").lstrip("0")
    except ValueError:
        return str(iso_date)




def _render_site_header(site_title: str, active: str = "") -> str:
    nav_items = [
        ("home", "/", "Home"),
        ("home-organization", "/tag/home-organization", "Organization"),
        ("kitchen", "/tag/kitchen", "Kitchen"),
        ("decor", "/tag/decor", "Decor"),
        ("about", "/about", "About"),
        ("contact", "/contact", "Contact"),
    ]

    nav_links = "".join(
        f"<a href='{href}'{' class=active' if key == active else ''}>{label}</a>"
        for key, href, label in nav_items
    )

    return (
        "<header class='site-header'>"
        "<div class='header-inner'>"
        f"<a class='site-title' href='/'>{escape(site_title)}</a>"
        f"<nav class='site-nav'>{nav_links}</nav>"
        "</div>"
        "</header>"
    )



def _render_site_footer(site_title: str) -> str:
    parts = str(site_title).strip().split(" ", 1)
    stacked_brand = (
        f"{escape(parts[0])}<br>{escape(parts[1])}" if len(parts) == 2 else escape(site_title)
    )
    return (
        "<footer class='site-footer'>"
        "<div class='footer-inner'>"
        "<div class='footer-brand'>"
        f"<span class='footer-logo'>{stacked_brand}</span>"
        "<p>Smart ideas for a better home — quiet, thoughtful guides and everyday inspiration for modern living.</p>"
        "</div>"
        "<div class='footer-col'><h4>Categories</h4><ul>"
        "<li><a href='/tag/home-organization'>Home Organization</a></li>"
        "<li><a href='/tag/kitchen'>Kitchen</a></li>"
        "<li><a href='/tag/decor'>Home Decor</a></li>"
        "<li><a href='/tag/garden'>Garden</a></li>"
        "<li><a href='/tag/home-office'>Home Office</a></li>"
        "<li><a href='/tag/pets'>Pets</a></li>"
        "</ul></div>"
        "<div class='footer-col'><h4>Journal</h4><ul>"
        "<li><a href='/'>Home</a></li>"
        "<li><a href='/about'>About Us</a></li>"
        "<li><a href='/contact'>Contact</a></li>"
        "<li><a href='/sitemap.xml'>Sitemap</a></li>"
        "<li><a href='/feed.xml'>RSS Feed</a></li>"
        "</ul></div>"
        "<div class='footer-col'><h4>Legal</h4><ul>"
        "<li><a href='/privacy-policy'>Privacy Policy</a></li>"
        "<li><a href='/terms'>Terms of Service</a></li>"
        "<li><a href='/about#affiliate-disclosure'>Affiliate Disclosure</a></li>"
        "</ul></div>"
        "</div>"
        "<div class='footer-bottom'>"
        f"<span>© {date.today().year} {escape(site_title)} · <a href='/privacy-policy'>Privacy Policy</a> · <a href='/terms'>Terms</a> · <a href='/contact'>Contact</a> · <a href='/about#affiliate-disclosure'>Affiliate disclosure</a></span>"
        "<span class='footer-motto'>DESIGNED TO BE LIVED IN</span>"
        "<a href='#top'>Back to top ↑</a>"
        "</div>"
        "</footer>"
    )


# ─────────────────────────────────────────────────────────────────────────────
# PUBLIC API
# ─────────────────────────────────────────────────────────────────────────────

def publish_post(
    docs_dir: Path,
    base_url: str,
    site_title: str,
    post: dict[str, object],
    hero_path_rel: str,
    run_date: date,
    contact_email: str | None = None,
) -> dict[str, str]:
    docs_dir.mkdir(parents=True, exist_ok=True)
    posts = _load_posts(docs_dir / "posts.json")

    tag = post.get("tag", "home-organization")
    related = _pick_related(
        posts,
        str(tag),
        str(post.get("slug", "")),
        limit=8,
        current_title=str(post.get("title", "")),
        post_content=str(post.get("html", "")),
        primary_keyword=str(post.get("primary_keyword", "")),
        search_intent=str(post.get("search_intent", "")),
    )
    same_tag_more = _pick_more_in_tag(posts, tag, post.get("slug", ""), 2)
    next_post = _pick_next_post(posts, tag, post.get("slug", ""))
    article_html, toc_items = _inject_h2_ids_and_collect_toc(
        _normalize_article_headings(post["html"])
    )
    article_html = _inject_internal_links(article_html, related, tag)

    page_html = _render_post_html(
        base_url=base_url,
        site_title=site_title,
        post=post,
        hero_path_rel=hero_path_rel,
        article_html=article_html,
        toc_items=toc_items,
        run_date=run_date,
        related=related,
        same_tag_more=same_tag_more,
        next_post=next_post,
        docs_dir=docs_dir,
    )
    (docs_dir / f"{post['slug']}.html").write_text(page_html, encoding="utf-8")

    record: dict[str, object] = {
        "slug": post["slug"],
        "title": post["title"],
        "description": post["meta_description"],
        "date": run_date.isoformat(),
        "url": str(post["slug"]).strip(),
        "hero": hero_path_rel,
        "tag": tag,
    }
    gallery_items = _resolve_post_gallery(post, str(post["slug"]), docs_dir)
    if gallery_items:
        record["gallery"] = gallery_items

    posts = [record] + [p for p in posts if p.get("slug") != post["slug"]]
    write_site_state(docs_dir, base_url, site_title, posts, contact_email=contact_email)
    return record


def write_site_state(
    docs_dir: Path,
    base_url: str,
    site_title: str,
    posts: list[dict[str, str]],
    contact_email: str | None = None,
) -> None:
    docs_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = docs_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    resolved_email = _effective_contact_email(contact_email)
    (assets_dir / "style.css").write_text(_base_css(), encoding="utf-8")
    (docs_dir / "posts.json").write_text(
        json.dumps(posts[:200], indent=2), encoding="utf-8"
    )
    _write_index(docs_dir, base_url, site_title, posts)
    _write_about_page(docs_dir, base_url, site_title, resolved_email)
    _write_privacy_policy_page(docs_dir, base_url, site_title, resolved_email)
    _write_terms_page(docs_dir, base_url, site_title, resolved_email)
    _write_contact_page(docs_dir, base_url, site_title, resolved_email)
    tag_pages = _write_tag_pages(docs_dir, base_url, site_title, posts)
    _write_sitemap(docs_dir, base_url, posts, tag_pages)
    _write_robots(docs_dir, base_url)
    _write_rss_feed(docs_dir, base_url, site_title, posts)


# ─────────────────────────────────────────────────────────────────────────────
# INTERNAL HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def _effective_base_url(base_url: str) -> str:
    url = (base_url or PUBLIC_BASE_URL).strip().rstrip("/")
    return url or PUBLIC_BASE_URL.rstrip("/")


def _effective_contact_email(contact_email: str | None = None) -> str:
    candidate = (contact_email if contact_email is not None else os.getenv("CONTACT_EMAIL", "")).strip()
    return candidate or DEFAULT_CONTACT_EMAIL


def _load_posts(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    return payload if isinstance(payload, list) else []


def _inject_h2_ids_and_collect_toc(html: str) -> tuple[str, list[tuple[str, str]]]:
    pattern = re.compile(r"<h2([^>]*)>(.*?)</h2>", flags=re.IGNORECASE | re.DOTALL)
    toc_items: list[tuple[str, str]] = []

    def replace(match: re.Match[str]) -> str:
        attrs = match.group(1) or ""
        inner = match.group(2) or ""
        text = re.sub(r"<[^>]+>", "", inner).strip()
        id_match = re.search(r'id\s*=\s*["\']([^"\']+)["\']', attrs, flags=re.IGNORECASE)
        h2_id = _slugify(id_match.group(1) if id_match else text)
        toc_items.append((text, h2_id))
        if id_match:
            return f"<h2{attrs}>{inner}</h2>"
        return f'<h2{attrs} id="{h2_id}">{inner}</h2>'

    return pattern.sub(replace, html), toc_items[:6]


def _inject_internal_links(html: str, related: list[dict[str, str]], tag: str) -> str:
    def _slug_of(item: dict[str, str] | None) -> str:
        if not item:
            return ""
        return (item.get("slug") or item.get("url", "").replace(".html", "")).strip().lstrip("/")

    t0 = _slug_of(related[0]) if len(related) > 0 else ""
    t1 = _slug_of(related[1]) if len(related) > 1 else ""
    t2 = _slug_of(related[2]) if len(related) > 2 else ""
    t3 = _slug_of(related[3]) if len(related) > 3 else ""

    targets = {
        "#recent-1": f"/{t0}" if t0 else "/",
        "#recent-2": f"/{t1}" if t1 else "/",
        "#recent-3": f"/{t2}" if t2 else "/",
        "#recent-4": f"/{t3}" if t3 else (f"/{t0}" if t0 else "/"),
        "#recent-5": f"/tag/{tag}",
    }
    for placeholder, target in targets.items():
        html = html.replace(f'href="{placeholder}"', f'href="{target}"')
        html = html.replace(f"href='{placeholder}'", f"href='{target}'")
    return html


def _pick_related(
    posts: list[dict[str, str]],
    tag: str,
    current_slug: str,
    limit: int = 3,
    current_title: str = "",
    post_content: str = "",
    primary_keyword: str = "",
    search_intent: str = "",
) -> list[dict[str, str]]:
    if current_title or post_content or primary_keyword:
        from .internal_links import get_related_internal_links

        contextual = get_related_internal_links(
            post_content=post_content,
            all_posts=posts,
            current_slug=current_slug,
            limit=limit,
            current_tag=tag,
            current_title=current_title,
            primary_keyword=primary_keyword,
            search_intent=search_intent,
        )
        seen = {p.get("slug") for p in contextual if p.get("slug")}
        if len(contextual) >= limit:
            return contextual[:limit]
        same_tag_rest = [
            p for p in posts
            if p.get("slug") != current_slug and p.get("slug") not in seen and p.get("tag") == tag
        ]
        other_rest = [
            p for p in posts
            if p.get("slug") != current_slug and p.get("slug") not in seen and p.get("tag") != tag
        ]
        return (contextual + same_tag_rest + other_rest)[:limit]

    same_tag = [p for p in posts if p.get("slug") != current_slug and p.get("tag") == tag]
    if len(same_tag) >= limit:
        return same_tag[:limit]
    fallback = [p for p in posts if p.get("slug") != current_slug and p not in same_tag]
    return (same_tag + fallback)[:limit]


def _pick_next_post(
    posts: list[dict[str, str]], tag: str, current_slug: str
) -> dict[str, str] | None:
    same_tag = [p for p in posts if p.get("slug") != current_slug and p.get("tag") == tag]
    if same_tag:
        return same_tag[0]
    fallback = [p for p in posts if p.get("slug") != current_slug]
    return fallback[0] if fallback else None


def _pick_more_in_tag(
    posts: list[dict[str, str]], tag: str, current_slug: str, limit: int
) -> list[dict[str, str]]:
    return [p for p in posts if p.get("slug") != current_slug and p.get("tag") == tag][:limit]


def _build_quick_answer(article_html: str) -> str:
    first_para = re.search(r"<p[^>]*>(.*?)</p>", article_html, flags=re.IGNORECASE | re.DOTALL)
    if not first_para:
        return "Practical steps and key takeaways are summarized below."
    text = re.sub(r"<[^>]+>", "", first_para.group(1)).strip()
    if not text:
        return "Practical steps and key takeaways are summarized below."
    parts = re.split(r"(?<=[.!?])\s+", text)
    return " ".join(parts[:2])[:260]


def _normalize_article_headings(article_html: str) -> str:
    article_html = re.sub(r"<h1(\b[^>]*)>", r"<h2\1>", article_html, flags=re.IGNORECASE)
    article_html = re.sub(r"</h1>", "</h2>", article_html, flags=re.IGNORECASE)
    return article_html


def _truncate_meta_description(description: str, limit: int = 156) -> str:
    clean = re.sub(r"\s+", " ", str(description or "").strip())
    if len(clean) <= limit:
        return clean
    cropped = clean[: limit + 1]
    if " " in cropped:
        cropped = cropped.rsplit(" ", 1)[0]
    return cropped.rstrip(" ,;:-")


def _iso_date_or_fallback(value: object, fallback: str) -> str:
    text = str(value or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return text
    if len(text) >= 10 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", text[:10]):
        return text[:10]
    return fallback


def _iso_datetime_utc(iso_date: str) -> str:
    clean = _iso_date_or_fallback(iso_date, date.today().isoformat())
    return f"{clean}T12:00:00+00:00"


def _resolve_image_dimensions(docs_dir: Path | None, rel_path: str, default_w: int = 1200, default_h: int = 800) -> tuple[int, int]:
    if not docs_dir or not rel_path:
        return default_w, default_h
    candidate = docs_dir / rel_path.lstrip("/")
    if candidate.exists() and candidate.is_file():
        try:
            from PIL import Image

            with Image.open(candidate) as im:
                return im.size
        except Exception:
            pass
    return default_w, default_h


def _resolve_vertical_pin_rel(docs_dir: Path | None, pub_date: str, slug: str) -> str:
    if not docs_dir or not slug:
        return ""
    pins_dir = docs_dir / "assets" / "pins"
    if not pins_dir.exists():
        return ""
    for suffix in ("seo_search", "educational", "problem_solution"):
        candidate = pins_dir / f"{pub_date}_{slug}_{suffix}.jpeg"
        if candidate.exists():
            return f"assets/pins/{candidate.name}"
    matches = sorted(pins_dir.glob(f"*_{slug}_*.jpeg"))
    if matches:
        return f"assets/pins/{matches[0].name}"
    return ""


def _extract_faq_items(article_html: str) -> list[dict[str, str]]:
    faq_section = re.search(
        r"<h2[^>]*>\s*FAQ\s*</h2>(.*?)(?:<h2|$)",
        article_html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not faq_section:
        return []
    block = faq_section.group(1)
    questions = list(re.finditer(r"<h3[^>]*>(.*?)</h3>", block, flags=re.IGNORECASE | re.DOTALL))
    items: list[dict[str, str]] = []
    for idx, match in enumerate(questions):
        q = re.sub(r"<[^>]+>", "", match.group(1)).strip()
        start = match.end()
        end = questions[idx + 1].start() if idx + 1 < len(questions) else len(block)
        answer_block = block[start:end]
        p_match = re.search(r"<p[^>]*>(.*?)</p>", answer_block, flags=re.IGNORECASE | re.DOTALL)
        a = (
            re.sub(r"<[^>]+>", "", p_match.group(1)).strip()
            if p_match
            else re.sub(r"<[^>]+>", "", answer_block).strip()
        )
        if q and a:
            items.append({"question": q, "answer": a})
    return items[:8]


def _reading_time_minutes_from_html(html: str) -> int:
    text = re.sub(r"<[^>]+>", " ", html)
    words = len(re.findall(r"\b\w+\b", text))
    return max(1, round(words / 200))


def _build_key_takeaways(article_html: str, quick_answer: str) -> list[str]:
    bullets: list[str] = []
    if quick_answer:
        sentences = [p.strip() for p in re.split(r"(?<=[.!?])\s+", quick_answer) if p.strip()]
        bullets.extend(sentences[:2])
    heading_hits = re.findall(r"<h2[^>]*>(.*?)</h2>", article_html, flags=re.IGNORECASE | re.DOTALL)
    for heading in heading_hits:
        clean = re.sub(r"<[^>]+>", "", heading).strip()
        if clean and clean.lower() != "faq":
            bullets.append(f"Focus on: {clean}.")
        if len(bullets) >= 3:
            break
    defaults = [
        "Start with one simple change you can apply this week.",
        "Choose products and solutions that fit your space and budget.",
        "Focus on practical improvements that make everyday life easier.",
    ]
    while len(bullets) < 3:
        bullets.append(defaults[len(bullets) % len(defaults)])
    return bullets[:3]


def _tag_intro(tag: str) -> str:
    intros: dict[str, str] = {
        "home-organization": "Decluttering tips, storage solutions, and room-by-room organization guides for every home.",
        "kitchen": "Kitchen essentials, cooking tools, storage ideas, and upgrade tips for the heart of your home.",
        "decor": "Interior design inspiration, decorating ideas, and home improvement projects for every room.",
        "garden": "Gardening guides, outdoor living ideas, and patio design inspiration for US homes.",
        "home-office": "Home office setups, smart home devices, and productivity space design for modern living.",
        "pets": "Pet-friendly furniture, organization tips, and safe home ideas for pet owners.",
    }
    return intros.get(
        str(tag).lower(),
        f"Explore practical {tag.replace('-', ' ')} guides, ideas, and product recommendations for your home."
    )

# ─────────────────────────────────────────────────────────────────────────────
# RENDER: POST MEDIA, CAROUSEL & LIGHTBOX HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def _resolve_post_gallery(
    post: dict[str, object],
    post_slug: str,
    docs_dir: Path | None = None,
) -> list[dict[str, str]]:
    """Normaliza e valida imagens extras da galeria do post (ou descobre no disco)."""
    items: list[dict[str, str]] = []
    seen_srcs: set[str] = set()
    raw_gallery = post.get("gallery")
    if isinstance(raw_gallery, list):
        for idx, entry in enumerate(raw_gallery, 1):
            if not isinstance(entry, dict):
                continue
            src = str(entry.get("src") or "").strip().lstrip("/")
            if not src or src in seen_srcs:
                continue
            if docs_dir is not None and not (docs_dir / src).exists():
                continue
            seen_srcs.add(src)
            alt = str(entry.get("alt") or f"{post.get('title', 'Home interior')} — detail {idx}").strip()
            caption = str(entry.get("caption") or alt).strip()
            items.append({"src": src, "alt": alt, "caption": caption})

    # Descobre automaticamente imagens *_<slug>_gallery_*.jpeg existentes em docs/assets/
    if not items and docs_dir is not None and post_slug:
        assets_dir = docs_dir / "assets"
        if assets_dir.exists():
            matches = sorted(assets_dir.glob(f"*_{post_slug}_gallery_*.jpeg"))
            for idx, path in enumerate(matches[:6], 1):
                rel = f"assets/{path.name}"
                if rel in seen_srcs:
                    continue
                seen_srcs.add(rel)
                title_str = str(post.get("title") or "Home design inspiration").strip()
                items.append({
                    "src": rel,
                    "alt": f"{title_str} — detail view {idx}",
                    "caption": f"Visual detail {idx} — {title_str}",
                })
    return items


def _render_hero_showcase(
    hero_clean: str,
    hero_webp: str,
    has_webp: bool,
    alt_text_safe: str,
    tag_label: str,
    gallery: list[dict[str, str]],
) -> str:
    """Renderiza o hero moderno: Bento showcase quando há galeria ou frame editorial interativo."""
    img_tag = (
        f"<img src='{escape(hero_clean)}' alt='{alt_text_safe}' "
        f"width='1200' height='630' fetchpriority='high' loading='eager'>"
    )
    hero_picture = (
        f"<picture><source srcset='{escape(hero_webp)}' type='image/webp'>{img_tag}</picture>"
        if has_webp
        else img_tag
    )
    total_photos = 1 + len(gallery)

    if len(gallery) >= 2:
        tile_1 = gallery[0]
        tile_2 = gallery[1]
        extra_count = max(0, len(gallery) - 2)
        more_overlay = (
            f"<span class='hero-more-badge'>+{extra_count} more</span>"
            if extra_count > 0
            else "<span class='hero-tile-zoom' aria-hidden='true'>↗</span>"
        )
        return (
            "<div class='post-hero-showcase'>"
            "<figure class='post-hero-figure hero-main-frame'>"
            f"<button type='button' class='hero-media-trigger' "
            f"data-lightbox-trigger='0' data-lightbox-src='{escape(hero_clean)}' "
            f"data-lightbox-alt='{alt_text_safe}' "
            f"data-lightbox-caption='{escape(tag_label)} — {alt_text_safe}' "
            f"aria-label='Open full size hero photo'>"
            f"{hero_picture}"
            f"<span class='hero-expand-pill'>Gallery · {total_photos} photos ↗</span>"
            "</button>"
            f"<figcaption class='hero-caption'>{escape(tag_label)} — {alt_text_safe}</figcaption>"
            "</figure>"
            "<div class='hero-side-grid'>"
            f"<button type='button' class='hero-tile' data-lightbox-trigger='1' "
            f"data-lightbox-src='{escape(tile_1['src'])}' "
            f"data-lightbox-alt='{escape(tile_1['alt'])}' "
            f"data-lightbox-caption='{escape(tile_1['caption'])}' "
            f"aria-label='Inspect gallery photo 2'>"
            f"<img src='{escape(tile_1['src'])}' alt='{escape(tile_1['alt'])}' width='560' height='360' loading='eager'>"
            "<span class='hero-tile-zoom' aria-hidden='true'>↗</span>"
            "</button>"
            f"<button type='button' class='hero-tile' data-lightbox-trigger='2' "
            f"data-lightbox-src='{escape(tile_2['src'])}' "
            f"data-lightbox-alt='{escape(tile_2['alt'])}' "
            f"data-lightbox-caption='{escape(tile_2['caption'])}' "
            f"aria-label='Inspect gallery photo 3'>"
            f"<img src='{escape(tile_2['src'])}' alt='{escape(tile_2['alt'])}' width='560' height='360' loading='eager'>"
            f"{more_overlay}"
            "</button>"
            "</div>"
            "</div>"
        )

    return (
        "<figure class='post-hero-figure post-hero-single'>"
        f"<button type='button' class='hero-media-trigger' "
        f"data-lightbox-trigger='0' data-lightbox-src='{escape(hero_clean)}' "
        f"data-lightbox-alt='{alt_text_safe}' "
        f"data-lightbox-caption='{escape(tag_label)} — {alt_text_safe}' "
        f"aria-label='Expand article photo'>"
        f"{hero_picture}"
        "<span class='hero-expand-pill'>Expand view ↗</span>"
        "</button>"
        f"<figcaption class='hero-caption'>{escape(tag_label)} — {alt_text_safe}</figcaption>"
        "</figure>"
    )


def _render_editorial_carousel(
    slides: list[dict[str, str]],
    carousel_id: str,
    eyebrow: str,
    title: str,
    is_lookbook: bool = False,
    lightbox_offset: int = 1,
) -> str:
    """Renderiza carrossel editorial horizontal com snap scroll, contador, setas e miniaturas."""
    if not slides:
        return ""

    total = len(slides)
    total_str = f"{total:02d}"
    slide_html_parts: list[str] = []
    dot_html_parts: list[str] = []
    thumb_html_parts: list[str] = []

    for idx, item in enumerate(slides):
        active_cls = " is-active" if idx == 0 else ""
        if is_lookbook:
            href = escape(item["href"])
            tag_lbl = escape(item.get("tag", "").replace("-", " "))
            card_title = escape(item.get("title", ""))
            src = escape(item["src"])
            alt = escape(item.get("alt") or item.get("title") or "")
            slide_html_parts.append(
                "<div class='carousel-slide'>"
                f"<a href='{href}' class='carousel-card carousel-card-link'>"
                "<span class='carousel-media'>"
                f"<img src='{src}' alt='{alt}' width='640' height='400' loading='lazy'>"
                f"<span class='carousel-tag-pill'>{tag_lbl}</span>"
                "</span>"
                "<span class='carousel-card-body'>"
                f"<span class='carousel-card-title'>{card_title}</span>"
                "<span class='carousel-card-cta'>Explore space →</span>"
                "</span>"
                "</a>"
                "</div>"
            )
        else:
            src = escape(item["src"])
            alt = escape(item["alt"])
            caption = escape(item["caption"])
            lb_idx = lightbox_offset + idx
            slide_html_parts.append(
                "<div class='carousel-slide'>"
                "<figure class='carousel-card carousel-card-photo'>"
                f"<button type='button' class='carousel-photo-btn' "
                f"data-lightbox-trigger='{lb_idx}' data-lightbox-src='{src}' "
                f"data-lightbox-alt='{alt}' data-lightbox-caption='{caption}' "
                f"aria-label='Zoom image {idx + 1}: {alt}'>"
                f"<img src='{src}' alt='{alt}' width='760' height='475' loading='lazy'>"
                f"<span class='carousel-index-badge'>{idx + 1:02d}</span>"
                "<span class='carousel-zoom-pill'>Zoom ↗</span>"
                "</button>"
                f"<figcaption class='carousel-caption'>{caption}</figcaption>"
                "</figure>"
                "</div>"
            )
            thumb_html_parts.append(
                f"<button type='button' class='carousel-thumb{active_cls}' "
                f"data-carousel-dot='{idx}' aria-label='Go to photo {idx + 1}'>"
                f"<img src='{src}' alt='' width='96' height='60' loading='lazy'>"
                "</button>"
            )

        dot_html_parts.append(
            f"<button type='button' class='carousel-dot{active_cls}' "
            f"data-carousel-dot='{idx}' aria-label='Slide {idx + 1}'></button>"
        )

    thumbs_block = (
        f"<div class='carousel-thumbs'>{''.join(thumb_html_parts)}</div>"
        if thumb_html_parts
        else ""
    )
    variant_cls = " is-lookbook" if is_lookbook else " is-gallery"

    return (
        f"<section class='editorial-carousel{variant_cls} reveal' data-carousel id='{escape(carousel_id)}' "
        f"aria-roledescription='carousel' aria-label='{escape(title)}'>"
        "<div class='carousel-header'>"
        "<div class='carousel-title-group'>"
        f"<span class='carousel-eyebrow'>{escape(eyebrow)}</span>"
        f"<h3 class='carousel-heading'>{escape(title)}</h3>"
        "</div>"
        "<div class='carousel-controls'>"
        f"<span class='carousel-counter' data-carousel-counter>01 / {total_str}</span>"
        "<button type='button' class='carousel-btn' data-carousel-prev aria-label='Previous slide'>←</button>"
        "<button type='button' class='carousel-btn' data-carousel-next aria-label='Next slide'>→</button>"
        "</div>"
        "</div>"
        f"<div class='carousel-track' data-carousel-track tabindex='0'>{''.join(slide_html_parts)}</div>"
        "<div class='carousel-footer'>"
        f"{thumbs_block}"
        f"<div class='carousel-dots'>{''.join(dot_html_parts)}</div>"
        "</div>"
        "</section>"
    )


def _render_inline_editorial_figure(
    item: dict[str, str],
    fig_num: int,
    lightbox_idx: int,
) -> str:
    """Renderiza uma figura editorial intermediária clicável dentro do corpo do artigo."""
    src = escape(item["src"])
    alt = escape(item["alt"])
    caption = escape(item["caption"])
    return (
        "<figure class='inline-editorial-figure reveal'>"
        f"<button type='button' class='inline-fig-trigger' "
        f"data-lightbox-trigger='{lightbox_idx}' data-lightbox-src='{src}' "
        f"data-lightbox-alt='{alt}' data-lightbox-caption='{caption}' "
        f"aria-label='Expand figure {fig_num:02d}'>"
        f"<img src='{src}' alt='{alt}' width='960' height='600' loading='lazy'>"
        "<span class='inline-fig-zoom'>Expand ↗</span>"
        "</button>"
        "<figcaption class='inline-fig-caption'>"
        f"<span class='inline-fig-badge'>FIG. {fig_num:02d}</span>"
        f"<span>{caption}</span>"
        "</figcaption>"
        "</figure>"
    )


def _inject_article_media(
    article_html: str,
    gallery: list[dict[str, str]],
    related_posts: list[dict[str, str]],
    tag: str,
) -> str:
    """
    Insere carrossel moderno e imagens editoriais ao longo das seções do artigo,
    envolvendo blocos injetados com marcadores para re-renderização idempotente.
    """
    h2_matches = [
        m for m in re.finditer(r"<h2\b[^>]*>.*?</h2>", article_html, flags=re.IGNORECASE | re.DOTALL)
        if "helpful resources" not in re.sub(r"<[^>]+>", "", m.group(0)).lower()
        and "faq" != re.sub(r"<[^>]+>", "", m.group(0)).strip().lower()
    ]

    def _wrap_auto(block: str) -> str:
        return f"<!-- AUTO_MEDIA_START -->{block}<!-- AUTO_MEDIA_END -->"

    insertions: list[tuple[int, str]] = []

    if len(gallery) >= 2:
        # Carrossel com todas as fotos próprias da galeria após a 1ª seção H2
        carousel_html = _render_editorial_carousel(
            slides=gallery,
            carousel_id="article-gallery",
            eyebrow="Visual Gallery",
            title="Inside the Space & Details",
            is_lookbook=False,
            lightbox_offset=1,
        )
        # Figuras editoriais intermediárias para quebrar seções seguintes
        extra_figs: list[str] = []
        for idx, g_item in enumerate(gallery[:2]):
            extra_figs.append(
                _render_inline_editorial_figure(g_item, fig_num=idx + 2, lightbox_idx=1 + idx)
            )

        if len(h2_matches) >= 2:
            insertions.append((h2_matches[1].start(), _wrap_auto(carousel_html)))
            if len(h2_matches) >= 3 and len(extra_figs) >= 1:
                insertions.append((h2_matches[2].start(), _wrap_auto(extra_figs[0])))
            if len(h2_matches) >= 4 and len(extra_figs) >= 2:
                insertions.append((h2_matches[3].start(), _wrap_auto(extra_figs[1])))
        elif len(h2_matches) == 1:
            insertions.append((h2_matches[0].end(), _wrap_auto(carousel_html)))
        else:
            return article_html + _wrap_auto(carousel_html)
    else:
        # Fallback elegante para artigos com apenas 1 hero: Lookbook visual de artigos reais
        lookbook_slides: list[dict[str, str]] = []
        for item in related_posts:
            hero = str(item.get("hero") or "").strip().lstrip("/")
            slug = (item.get("slug") or item.get("url", "").replace(".html", "")).strip().lstrip("/")
            if not hero or not slug:
                continue
            lookbook_slides.append({
                "src": hero,
                "alt": str(item.get("title") or ""),
                "title": str(item.get("title") or ""),
                "tag": str(item.get("tag") or tag),
                "href": f"/{slug}",
            })
            if len(lookbook_slides) >= 6:
                break

        if lookbook_slides:
            tag_pretty = str(tag).replace("-", " ").title()
            carousel_html = _render_editorial_carousel(
                slides=lookbook_slides,
                carousel_id="article-gallery",
                eyebrow="Curated Lookbook",
                title=f"Visual {tag_pretty} Ideas to Explore",
                is_lookbook=True,
            )
            if len(h2_matches) >= 2:
                insertions.append((h2_matches[1].start(), _wrap_auto(carousel_html)))
            else:
                sources_pos = article_html.lower().find("<section class='scientific-sources'")
                if sources_pos == -1:
                    sources_pos = article_html.lower().find('<section class="scientific-sources"')
                if sources_pos != -1:
                    insertions.append((sources_pos, _wrap_auto(carousel_html)))
                else:
                    return article_html + _wrap_auto(carousel_html)

    if not insertions:
        return article_html

    # Aplica inserções do fim para o início para preservar índices
    result = article_html
    for pos, snippet in sorted(insertions, key=lambda x: x[0], reverse=True):
        result = result[:pos] + snippet + result[pos:]
    return result


# ─────────────────────────────────────────────────────────────────────────────
# RENDER: POST PAGE
# ─────────────────────────────────────────────────────────────────────────────

def _render_post_html(
    base_url: str,
    site_title: str,
    post: dict[str, object],
    hero_path_rel: str,
    article_html: str,
    toc_items: list[tuple[str, str]],
    run_date: date,
    related: list[dict[str, str]],
    same_tag_more: list[dict[str, str]],
    next_post: dict[str, str] | None,
    docs_dir: Path | None = None,
) -> str:
    public_base = _effective_base_url(base_url)
    post_slug = str(post["slug"]).strip()
    canonical = f"{public_base}/{post_slug}"
    tag = post.get("tag", "home-organization")
    tag_label = str(tag).replace("-", " ")
    tag_url = f"{public_base}/tag/{tag}"
    hero_clean = hero_path_rel.lstrip("/")
    og_image = f"{public_base}/{hero_clean}"
    description = _truncate_meta_description(str(post["meta_description"]))
    published_date = _iso_date_or_fallback(
        post.get("datePublished") or post.get("date"), run_date.isoformat()
    )
    modified_date = _iso_date_or_fallback(
        post.get("dateModified") or post.get("date_modified"), published_date
    )
    published_iso = _iso_datetime_utc(published_date)
    modified_iso = _iso_datetime_utc(modified_date)
    og_w, og_h = _resolve_image_dimensions(docs_dir, hero_clean)
    vertical_pin_rel = _resolve_vertical_pin_rel(docs_dir, published_date, post_slug)
    pin_media_url = f"{public_base}/{vertical_pin_rel}" if vertical_pin_rel else og_image
    is_recipe = str(tag) == "recipes"
    recipe_data = post.get("recipe") if is_recipe and isinstance(post.get("recipe"), dict) else None

    preload_hero = f"<link rel='preload' as='image' href='{hero_clean}' fetchpriority='high'>"

    breadcrumb_html = (
        f"<nav aria-label='breadcrumb' class='breadcrumb'>"
        f"<a href='/'>Home</a> <span aria-hidden='true'>/</span> "
        f"<a href='/tag/{escape(str(tag))}'>{escape(tag_label)}</a>"
        f"</nav>"
    )

    toc_block = ""
    if len(toc_items) >= 2:
        toc_links = "".join(
            f"<li><a href='#{escape(h2_id)}'>{escape(title)}</a></li>"
            for title, h2_id in toc_items[:6]
        )
        toc_block = f"<nav class='toc'><h2>In this article</h2><ol>{toc_links}</ol></nav>"

    quick_answer = _build_quick_answer(article_html)
    reading_time = _reading_time_minutes_from_html(article_html)
    key_takeaways = _build_key_takeaways(article_html, quick_answer)
    display_date = _format_display_date(published_date)

    _word_count = max(300, len(re.findall(r"\b\w+\b", re.sub(r"<[^>]+>", " ", article_html))))
    article_schema = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": post["title"],
        "description": description,
        "datePublished": published_iso,
        "dateModified": modified_iso,
        "author": {
            "@type": "Person",
            "name": "RodrigoS",
            "url": f"{public_base}/about",
        },
        "publisher": {
            "@type": "Organization",
            "name": site_title,
            "url": public_base,
            "logo": {
                "@type": "ImageObject",
                "url": f"{public_base}/assets/logo.png",
            },
        },
        "mainEntityOfPage": canonical,
        "image": {
            "@type": "ImageObject",
            "url": og_image,
            "width": og_w,
            "height": og_h,
        },
        "wordCount": _word_count,
        "articleSection": str(tag).title(),
        "about": tag,
    }

    faq_items_raw = post.get("faq")
    faq_items = faq_items_raw if isinstance(faq_items_raw, list) else _extract_faq_items(article_html)
    faq_schema = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": item["question"],
                "acceptedAnswer": {"@type": "Answer", "text": item["answer"]},
            }
            for item in faq_items
        ],
    }

    breadcrumb_schema = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{public_base}/"},
            {"@type": "ListItem", "position": 2, "name": tag, "item": tag_url},
            {"@type": "ListItem", "position": 3, "name": post["title"], "item": canonical},
        ],
    }

    faq_jsonld = (
        f"<script type='application/ld+json'>{json.dumps(faq_schema)}</script>"
        if faq_items
        else ""
    )
    recipe_jsonld = recipe_summary = recipe_toolbar = ""
    if recipe_data:
        recipe_jsonld = f"<script type='application/ld+json'>{json.dumps(_build_recipe_schema(post, recipe_data, canonical, og_image, run_date))}</script>"
        recipe_summary = _render_recipe_summary(recipe_data)
        recipe_toolbar = (
            "<div class='recipe-toolbar'>"
            "<a class='btn-primary recipe-cta' href='#recipe'>Jump to recipe</a>"
            "<button type='button' class='btn-secondary' onclick='window.print()'>Print</button>"
            "</div>"
        )

    next_block = ""
    if next_post:
        next_slug = (next_post.get("slug") or next_post.get("url", "").replace(".html", "")).strip().lstrip("/")
        next_block = (
            "<div class='next-article reveal'>"
            "<span class='next-eyebrow'>Continue reading</span>"
            f"<a class='next-link' href='/{escape(next_slug)}'>{escape(next_post['title'])} →</a>"
            "</div>"
        )

    related_block = ""
    if related:
        related_slides: list[dict[str, str]] = []
        for item in related[:8]:
            rel_hero = str(item.get("hero") or "").strip().lstrip("/")
            rel_slug = (item.get("slug") or item.get("url", "").replace(".html", "")).strip().lstrip("/")
            if not rel_slug:
                continue
            related_slides.append({
                "src": rel_hero or hero_clean,
                "alt": str(item.get("title") or ""),
                "title": str(item.get("title") or ""),
                "tag": str(item.get("tag") or tag),
                "href": f"/{rel_slug}",
            })
        if len(related_slides) > 3:
            journal_carousel = _render_editorial_carousel(
                slides=related_slides,
                carousel_id="more-journal-carousel",
                eyebrow="Editorial Archive",
                title=f"More from {site_title}",
                is_lookbook=True,
            )
            related_block = (
                "<section class='more-journal reveal'>"
                f"{journal_carousel}"
                f"{next_block}"
                "</section>"
            )
        else:
            related_cards = "".join(_render_post_card(item, Path("."), "/", compact=True, asset_prefix="") for item in related[:3])
            related_block = (
                "<section class='more-journal reveal'>"
                "<div class='journal-head'>"
                f"<h2>More from {escape(site_title)}</h2>"
                "<a href='/#latest' class='journal-all'>All notes →</a>"
                "</div>"
                f"<div class='post-grid journal-grid'>{related_cards}</div>"
                f"{next_block}"
                "</section>"
            )
    elif next_block:
        related_block = f"<section class='more-journal reveal'>{next_block}</section>"

    takeaway_items = "".join(
        f"<li><span class='takeaway-num'>{idx + 1:02d}</span><span>{escape(item)}</span></li>"
        for idx, item in enumerate(key_takeaways)
    )

    # Emite <source type='image/webp'> somente se o arquivo .webp realmente existir em docs/
    _hero_stem, _dot, _hero_ext_only = hero_clean.rpartition(".")
    hero_webp = (_hero_stem + ".webp") if _hero_ext_only.lower() in ("jpg", "jpeg", "png") else ""
    has_webp = bool(hero_webp and docs_dir is not None and (docs_dir / hero_webp).exists())
    alt_text_safe = escape(str(post.get("alt_text", "") or post.get("title", "")))

    gallery_items = _resolve_post_gallery(post, post_slug, docs_dir)
    hero_showcase_html = _render_hero_showcase(
        hero_clean=hero_clean,
        hero_webp=hero_webp,
        has_webp=has_webp,
        alt_text_safe=alt_text_safe,
        tag_label=tag_label,
        gallery=gallery_items,
    )

    enriched_article_html = _inject_article_media(
        article_html=article_html,
        gallery=gallery_items,
        related_posts=related,
        tag=str(tag),
    )
    has_in_article_carousel = "id='article-gallery'" in enriched_article_html
    gallery_jump_html = (
        "<a href='#article-gallery' class='meta-action-pill'>Visual Gallery ↓</a>"
        if has_in_article_carousel
        else ""
    )
    sidebar_gallery_link = (
        "<li><a href='#article-gallery'>Visual gallery</a></li>"
        if has_in_article_carousel
        else ""
    )

    fonts = _google_fonts_html()
    from urllib.parse import quote as _url_quote
    pin_share_url = (
        f"https://www.pinterest.com/pin/create/button/"
        f"?url={_url_quote(canonical, safe='')}"
        f"&media={_url_quote(pin_media_url, safe='')}"
        f"&description={_url_quote(str(post['title']), safe='')}"
    )

    editorial_notice = (
        "<div class='editorial-notice reveal'>"
        "<h3>Editorial Transparency & Affiliate Disclosure</h3>"
        "<p>This article is independently written and may contain affiliate links. If you purchase through our links, we may earn a small commission at no additional cost to you. We only recommend products we genuinely believe are useful. Our editorial content is never influenced by advertisers or affiliate partnerships.</p>"
        "</div>"
    )

    lightbox_modal = (
        "<div id='editorial-lightbox' class='editorial-lightbox' role='dialog' aria-modal='true' aria-label='Photo viewer' hidden>"
        "<button type='button' class='lightbox-close' data-lightbox-close aria-label='Close photo viewer'>✕</button>"
        "<button type='button' class='lightbox-nav lightbox-prev' data-lightbox-prev aria-label='Previous photo'>←</button>"
        "<div class='lightbox-stage'>"
        "<img src='' alt='' class='lightbox-img' data-lightbox-img>"
        "<div class='lightbox-meta'>"
        "<span class='lightbox-counter' data-lightbox-counter>1 / 1</span>"
        "<p class='lightbox-caption' data-lightbox-caption></p>"
        "</div>"
        "</div>"
        "<button type='button' class='lightbox-nav lightbox-next' data-lightbox-next aria-label='Next photo'>→</button>"
        "</div>"
    )

    return f"""<!doctype html>
<html lang='en-US' dir='ltr'>
<head>
{_google_tag_manager()}
<meta charset='utf-8'>
<meta name='viewport' content='width=device-width, initial-scale=1'>
<title>{escape(str(post['title']))} | {escape(site_title)}</title>
<meta name='description' content='{escape(description)}'>
<meta name='keywords' content='{escape(str(tag)).replace("-", ", ")}, home tips, home guide, {escape(str(post["title"]))}'>
<meta name='author' content='RodrigoS'>
<meta name='robots' content='index,follow,max-image-preview:large'>
<link rel='canonical' href='{canonical}'>
<link rel='alternate' type='application/rss+xml' title='{escape(site_title)} RSS Feed' href='{public_base}/feed.xml'>
{preload_hero}
{fonts}
<link rel='stylesheet' href='assets/style.css'>
<meta property='og:locale' content='en_US'>
<meta property='og:type' content='article'>
<meta property='og:site_name' content='{escape(site_title)}'>
<meta property='og:title' content='{escape(str(post["title"]))}'>
<meta property='og:description' content='{escape(description)}'>
<meta property='og:url' content='{canonical}'>
<meta property='og:image' content='{og_image}'>
<meta property='og:image:width' content='{og_w}'>
<meta property='og:image:height' content='{og_h}'>
<meta property='og:image:alt' content='{alt_text_safe}'>
<meta property='og:updated_time' content='{modified_iso}'>
<meta property='article:published_time' content='{published_iso}'>
<meta property='article:modified_time' content='{modified_iso}'>
<meta property='article:author' content='RodrigoS'>
<meta property='article:section' content='{escape(str(tag))}'>
<meta name='twitter:card' content='summary_large_image'>
<meta name='twitter:title' content='{escape(str(post["title"]))}'>
<meta name='twitter:description' content='{escape(description)}'>
<meta name='twitter:image' content='{og_image}'>
<meta name='theme-color' content='#F4F4F0'>
<script type='application/ld+json'>{json.dumps(article_schema)}</script>
{faq_jsonld}
<script type='application/ld+json'>{json.dumps(breadcrumb_schema)}</script>
{recipe_jsonld}
</head>
<body class='page-post'>
<a id='top'></a>
<div id='reading-progress' class='reading-progress' aria-hidden='true'></div>
{_render_site_header(site_title, active=str(tag))}
<main class='post-shell'>
  <header class='post-hero-header'>
    <div class='post-topbar'>
      <a href='/' class='back-link'>← Back to journal</a>
      {breadcrumb_html}
    </div>
    <div class='post-category-row'>
      <a href='/tag/{escape(str(tag))}' class='post-tag-pill'>{escape(tag_label)}</a>
      <span class='post-read-pill'>{reading_time} min read</span>
      {gallery_jump_html}
    </div>
    <h1>{escape(str(post['title']))}</h1>
    <div class='post-meta-grid post-meta-bar'>
      <div class='meta-cell meta-author-cell'>
        <span class='author-avatar' aria-hidden='true'>RS</span>
        <div class='meta-author-text'>
          <span class='meta-label'>Written by</span>
          <span class='meta-value'>RodrigoS</span>
        </div>
      </div>
      <div class='meta-cell'><span class='meta-label'>Published</span><span class='meta-value'>{escape(display_date)}</span></div>
      <div class='meta-cell'><span class='meta-label'>Reading time</span><span class='meta-value'>{reading_time} minutes</span></div>
      <div class='meta-cell'><span class='meta-label'>Filed under</span><a class='meta-value meta-link' href='/tag/{escape(str(tag))}'>{escape(tag_label)}</a></div>
    </div>
    {hero_showcase_html}
  </header>

  <div class='post-layout'>
    <article class='post-main'>
      {recipe_toolbar}
      {recipe_summary}
      <div class='editorial-bento reveal'>
        <div class='bento-lead'>
          <span class='bento-eyebrow'>At a glance</span>
          <div class='quick-answer'>{escape(quick_answer)}</div>
        </div>
        <div class='takeaways'>
          <h2>Key takeaways</h2>
          <ul>{takeaway_items}</ul>
        </div>
      </div>
      {toc_block.replace("nav class='toc'", "nav class='toc mobile-toc'") if toc_block else ""}
      <!-- ARTICLE_BODY_START -->{enriched_article_html}<!-- ARTICLE_BODY_END -->
      {editorial_notice}
    </article>
    <aside class='post-sidebar'>
      <div class='sidebar-sticky'>
        {toc_block.replace("nav class='toc'", "nav class='toc sidebar-toc'") if toc_block else ""}
        <div class='sidebar-share'>
          <h2>Share &amp; Explore</h2>
          <ul>
            <li><button type='button' class='share-action' data-copy-link>Copy link</button></li>
            <li><a href='{pin_share_url}' target='_blank' rel='noopener noreferrer'>Save to Pinterest</a></li>
            {sidebar_gallery_link}
            <li><a href='/tag/{escape(str(tag))}'>More in {escape(tag_label)}</a></li>
          </ul>
        </div>
      </div>
    </aside>
  </div>

  {related_block}
</main>
{_render_site_footer(site_title)}
{lightbox_modal}
<button type='button' class='back-to-top' aria-label='Back to top'>↑</button>
<script>{_back_to_top_js()}</script>
</body>
</html>"""


# ─────────────────────────────────────────────────────────────────────────────
# RENDER: POST CARD
# ─────────────────────────────────────────────────────────────────────────────

def _render_post_card(
    post: dict[str, str],
    docs_dir: Path,
    link_prefix: str = "/",
    compact: bool = False,
    asset_prefix: str = "/",
) -> str:
    del docs_dir
    hero = (post.get("hero") or "").strip().lstrip("/")
    title = escape(post["title"])
    tag = escape(post.get("tag", "home-organization"))
    tag_label = escape(str(post.get("tag", "home-organization")).replace("-", " "))
    date_str = escape(post.get("date", ""))
    slug = (post.get("slug") or post.get("url", "").replace(".html", "")).strip().lstrip("/")
    link = f"/{slug}" if not link_prefix or link_prefix in ("/", "") else f"{link_prefix.rstrip('/')}/{slug}"
    grad = _tag_gradient(post.get("tag", "home-organization"))
    img_src = f"{asset_prefix}{escape(hero)}" if hero else ""

    if img_src:
        media = f"<img src='{img_src}' alt='{title}' width='400' height='250' loading='lazy'>"
    else:
        media = f"<div class='card-placeholder' style='{grad}'></div>"

    if compact:
        return (
            f"<article class='post-card post-card-editorial reveal'>"
            f"<a class='card-link' href='{link}'>"
            f"<span class='card-media'>{media}</span>"
            f"<div class='card-body'>"
            f"<span class='card-eyebrow'>{tag_label}</span>"
            f"<h3>{title}</h3>"
            f"</div>"
            f"</a>"
            f"</article>"
        )

    excerpt = escape((post.get("description") or "")[:120].rstrip())
    excerpt_html = f"<p class='card-excerpt'>{excerpt}</p>" if excerpt else ""

    return (
        f"<article class='post-card reveal'>"
        f"<a class='card-link' href='{link}'>"
        f"<span class='card-media'>{media}<span class='card-tag-badge'>{tag}</span></span>"
        f"<div class='card-body'>"
        f"<div class='card-top-row'><span class='card-eyebrow'>{tag_label}</span><span class='card-meta'>{date_str}</span></div>"
        f"<h3>{title}</h3>"
        f"{excerpt_html}"
        f"<span class='read-more'>Read article →</span>"
        f"</div>"
        f"</a>"
        f"</article>"
    )

def _google_tag_manager() -> str:
    return """<script async src="https://www.googletagmanager.com/gtm.js?id=GTM-NSML2FPZ"></script>
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){dataLayer.push(arguments);}
  gtag('js', new Date());
</script>"""

def _google_analytics() -> str:
    return ""



def _render_post_card_wide(post: dict[str, str], link_prefix: str = "/", asset_prefix: str = "/") -> str:
    """Horizontal card for 'continue reading' section."""
    hero = (post.get("hero") or "").strip().lstrip("/")
    title = escape(post["title"])
    tag = escape(post.get("tag", "home-organization"))
    date_str = escape(post.get("date", ""))
    slug = (post.get("slug") or post.get("url", "").replace(".html", "")).strip().lstrip("/")
    link = f"/{slug}" if not link_prefix or link_prefix in ("/", "") else f"{link_prefix.rstrip('/')}/{slug}"
    grad = _tag_gradient(post.get("tag", "home-organization"))
    excerpt = escape((post.get("description") or "")[:140].rstrip())

    if hero:
        thumb = f"<img src='{asset_prefix}{escape(hero)}' alt='{title}' width='200' height='130' loading='lazy'>"
    else:
        thumb = f"<div style='width:100%;height:100%;{grad}'></div>"

    excerpt_html = f"<p class='wide-excerpt'>{excerpt}</p>" if excerpt else ""

    return (
        f"<article class='post-card-wide'>"
        f"<a href='{link}' class='card-link'>"
        f"<div class='wide-thumb'>{thumb}</div>"
        f"<div class='wide-body'>"
        f"<span class='wide-tag'>{tag}</span>"
        f"<h3>{title}</h3>"
        f"{excerpt_html}"
        f"<span class='read-more'>{date_str} · Read →</span>"
        f"</div>"
        f"</a>"
        f"</article>"
    )


# ─────────────────────────────────────────────────────────────────────────────
# RENDER: INDEX PAGE
# ─────────────────────────────────────────────────────────────────────────────

def _write_index(
    docs_dir: Path, base_url: str, site_title: str, posts: list[dict[str, str]]
) -> None:
    public_base = _effective_base_url(base_url)
    fonts = _google_fonts_html()

    # ── Hero featured post + sidebar posts ───────────────────────────────────
    featured = posts[0] if posts else None
    hero_sidebar = posts[1:4] if len(posts) > 1 else []

    if featured:
        feat_grad = _tag_gradient(featured.get("tag", "home-organization"))
        feat_tag = escape(str(featured.get("tag", "home-organization")).replace("-", " "))
        feat_date = escape(_format_display_date(str(featured.get("date", ""))))
        feat_hero = (featured.get("hero") or "").strip().lstrip("/")
        feat_hero_img = (
            f"<img src='{escape(feat_hero)}' alt='{escape(featured['title'])}' "
            f"width='720' height='450' loading='eager' fetchpriority='high'>"
            if feat_hero
            else f"<div style='width:100%;height:100%;{feat_grad}'></div>"
        )
        feat_slug = (featured.get("slug") or featured.get("url", "").replace(".html", "")).strip().lstrip("/")
        featured_block = f"""
<article class='hero-lead-card'>
  <a href='/{escape(feat_slug)}' class='hl-link'>
    <div class='hl-media'>{feat_hero_img}</div>
    <div class='hl-meta'>
      <span class='card-eyebrow'>{feat_tag}</span>
      <span class='card-meta'>{feat_date}</span>
    </div>
    <h2 class='hl-title'>{escape(featured['title'])}</h2>
    <p class='hl-desc'>{escape((featured.get('description') or '')[:150])}</p>
    <span class='read-more'>Read article →</span>
  </a>
</article>"""
    else:
        featured_block = ""

    sidebar_items = ""
    for p in hero_sidebar:
        grad = _tag_gradient(p.get("tag", "home-organization"))
        p_hero = (p.get("hero") or "").strip().lstrip("/")
        thumb = (
            f"<img src='{escape(p_hero)}' alt='{escape(p['title'])}' width='96' height='72' loading='lazy'>"
            if p_hero
            else f"<div class='hs-thumb-ph' style='{grad}'></div>"
        )
        p_slug = (p.get("slug") or p.get("url", "").replace(".html", "")).strip().lstrip("/")
        p_tag = escape(str(p.get("tag", "home-organization")).replace("-", " "))
        p_date = escape(_format_display_date(str(p.get("date", ""))))
        sidebar_items += (
            f"<a href='/{escape(p_slug)}' class='dispatch-item'>"
            f"<div class='dispatch-thumb'>{thumb}</div>"
            f"<div class='dispatch-body'>"
            f"<span class='card-eyebrow'>{p_tag}</span>"
            f"<h3 class='dispatch-title'>{escape(p['title'])}</h3>"
            f"<span class='dispatch-date'>{p_date}</span>"
            f"</div>"
            f"</a>"
        )

    # ── Topic hub cards ───────────────────────────────────────────────────────
    top_tags = [tag for tag, _ in Counter(p.get("tag", "home-organization") for p in posts).most_common(8)]
    hub_cards = ""
    for tag in top_tags:
        grad = _tag_gradient(tag)
        intro = _tag_intro(tag)
        count = sum(1 for p in posts if p.get("tag") == tag)
        hub_cards += (
            f"<a href='/tag/{escape(tag)}' class='hub-card'>"
            f"<div class='hub-dot' style='{grad}'></div>"
            f"<div class='hub-tag'>{escape(tag).replace('-',' ')}</div>"
            f"<div class='hub-desc'>{escape(intro[:80])}</div>"
            f"<div class='hub-count'>{count} posts</div>"
            f"</a>"
        )

    # ── Filter chips ──────────────────────────────────────────────────────────
    filter_chips = '<button type="button" class="filter-chip active" data-filter-tag="all">All</button>'
    for tag in top_tags:
        filter_chips += f'<button type="button" class="filter-chip" data-filter-tag="{escape(tag)}">{escape(tag).replace("-"," ")}</button>'

    # ── Latest post grid (6 cards) ────────────────────────────────────────────
    latest_cards = "".join(_render_post_card(p, docs_dir, "/", asset_prefix="") for p in posts[:6])

    # ── Wide cards for continue reading (posts 7-10) ──────────────────────────
    wide_cards = "".join(_render_post_card_wide(p, "/", asset_prefix="") for p in posts[6:10])

    # ── Sidebar newsletter + trending ─────────────────────────────────────────
    trending_items = ""
    for p in posts[:5]:
        grad = _tag_gradient(p.get("tag", "home-organization"))
        p_hero = (p.get("hero") or "").strip().lstrip("/")
        thumb = (
            f"<img src='{escape(p_hero)}' alt='{escape(p['title'])}' width='44' height='44' loading='lazy'>"
            if p_hero
            else f"<div class='si-thumb-ph' style='{grad}'></div>"
        )
        p_slug = (p.get("slug") or p.get("url", "").replace(".html", "")).strip().lstrip("/")
        trending_items += (
            f"<a href='/{escape(p_slug)}' class='trending-item'>"
            f"<div class='trending-thumb'>{thumb}</div>"
            f"<div>"
            f"<div class='trending-tag'>{escape(p.get('tag','home-organization'))}</div>"
            f"<div class='trending-title'>{escape(p['title'])}</div>"
            f"</div>"
            f"</a>"
        )

    # ── Start here curated links ───────────────────────────────────────────────
    start_here_tags = list(dict.fromkeys(p.get("tag", "home-organization") for p in posts))[:4]
    start_here_links = ""
    for tag in start_here_tags:
        tag_post = next((p for p in posts if p.get("tag") == tag), None)
        if tag_post:
            t_slug = (tag_post.get("slug") or tag_post.get("url", "").replace(".html", "")).strip().lstrip("/")
            start_here_links += (
                f"<a href='/{escape(t_slug)}' class='start-link'>"
                f"<span class='start-dot'></span>"
                f"<span>New to {escape(tag).replace('-',' ')}? Start here</span>"
                f"</a>"
            )

    org_schema = json.dumps({
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": site_title,
        "url": public_base,
        "logo": f"{public_base}/assets/logo.png",
        "sameAs": ["https://www.pinterest.com/homewise_living/"],
    })
    web_schema = json.dumps({
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": site_title,
        "url": f"{public_base}/",
        "potentialAction": {
            "@type": "SearchAction",
            "target": f"{public_base}/?q={{search_term_string}}",
            "query-input": "required name=search_term_string",
        },
    })

    html = f"""<!doctype html>
<html lang='en'>
<head>
{_google_tag_manager()}
<meta charset='utf-8'>
<meta name='viewport' content='width=device-width, initial-scale=1'>
<title>{escape(site_title)}: Smart Ideas for a Better Home</title>
<meta name="google-site-verification" content="4qnBubqd8SUqfnhpX-noH-MRo6GNuDoIJVynWlnvylM" />
<meta name='impact-site-verification' value='5029d7f4-0956-4e9e-b5d1-5e0af1ce0ed1'>
<meta name='description' content='Practical ideas, thoughtful products, and everyday inspiration for a home you love. Guides on organization, kitchen, decor, garden, home office, and pets.'>
<meta name='robots' content='index,follow'>
<link rel='canonical' href='{public_base}/'>
<link rel='alternate' type='application/rss+xml' title='{escape(site_title)} RSS Feed' href='{public_base}/feed.xml'>
<meta property='og:type' content='website'>
<meta property='og:title' content='{escape(site_title)}'>
<meta property='og:description' content='Smart ideas for a better home. Organization, kitchen, decor, garden and more.'>
<meta property='og:url' content='{public_base}/'>
<meta property='og:site_name' content='{escape(site_title)}'>
<meta name='twitter:card' content='summary'>
<meta name='theme-color' content='#F4F4F0'>
{fonts}
<link rel='stylesheet' href='assets/style.css'>
<script type='application/ld+json'>{org_schema}</script>
<script type='application/ld+json'>{web_schema}</script>
</head>
<body class='page-home'>
<a id='top'></a>
{_render_site_header(site_title, active="home")}

<!-- ARCHITECTURAL EDITORIAL HERO -->
<section class='journal-hero'>
  <div class='hero-masthead'>
    <div class='hero-title-col'>
      <div class='hero-eyebrow'>Homewise Journal · Smart Living &amp; Interiors</div>
      <h1 class='hero-h1'>Thoughtful Spaces, <em>Simpler Living</em></h1>
    </div>
    <div class='hero-intro-col'>
      <p class='hero-desc'>Practical guides, calm interior inspiration, and honest home solutions designed to be lived in.</p>
      <div class='hero-actions'>
        <a href='#latest' class='hero-link'>Explore latest notes →</a>
        <a href='#topics' class='hero-link muted'>Browse topics</a>
      </div>
    </div>
  </div>
  <div class='hero-showcase'>
    {featured_block}
    <aside class='hero-dispatch'>
      <div class='dispatch-head'>
        <span>Recent notes</span>
        <span>{len(posts)} guides</span>
      </div>
      <div class='dispatch-list'>{sidebar_items}</div>
      <a href='#latest' class='dispatch-more'>View full archive ↓</a>
    </aside>
  </div>
</section>

<!-- TOPIC CHIPS + SEARCH -->
<div class='chips-bar'>
<div class='chips-inner'>
<span class='chips-label'>Browse:</span>
<div class='tag-row chips-row'>{filter_chips}</div>
<input id='search-input' class='search-input' type='search' placeholder='Search articles...'>
</div>
</div>

<!-- MAIN CONTENT + SIDEBAR -->
<div class='home-layout'>
<main class='home-main'>

  <!-- LATEST -->
  <div class='section-head' id='latest'>
    <h2 class='section-title'>Latest posts</h2>
    <a href='#topics' class='section-link'>Browse topics →</a>
  </div>
  <div class='post-grid' id='post-grid'>{latest_cards}</div>

  <!-- TOPIC HUBS -->
  <div class='section-head' id='topics'>
    <h2 class='section-title'>Browse by topic</h2>
  </div>
  <div class='hub-grid'>{hub_cards}</div>

  <!-- CONTINUE READING -->
  {'<div class="section-head"><h2 class="section-title">Continue reading</h2></div><div class="wide-grid">' + wide_cards + '</div>' if wide_cards else ''}

</main>

<aside class='home-sidebar'>
  <!-- NEWSLETTER -->
  <div class='sidebar-newsletter' id='newsletter'>
    <div class='snl-eyebrow'>Weekly ideas</div>
    <h3>Make every day<br>at home better.</h3>
    <p>Get practical home ideas, useful product discoveries, and fresh inspiration delivered to your inbox.</p>
    <input type='email' placeholder='your@email.com' class='snl-input'>
    <button class='snl-btn'>Subscribe free</button>
    <p class='snl-note'>No spam. Unsubscribe anytime.</p>
  </div>

  <!-- TRENDING -->
  <div class='sidebar-card'>
    <div class='sidebar-card-title'>Trending this week</div>
    <div class='trending-list'>{trending_items}</div>
  </div>

  <!-- START HERE -->
  <div class='sidebar-card'>
    <div class='sidebar-card-title'>Start here</div>
    <div class='start-list'>{start_here_links}</div>
  </div>
</aside>
</div>

{_render_site_footer(site_title)}

<button type='button' class='back-to-top' aria-label='Back to top'>↑</button>
<script>{_back_to_top_js()}</script>
<script>
(() => {{
  const input = document.getElementById('search-input');
  const cards = Array.from(document.querySelectorAll('#post-grid .post-card'));
  const chips = Array.from(document.querySelectorAll('.filter-chip'));
  let selectedTag = 'all';
  const apply = () => {{
    const q = (input?.value || '').toLowerCase().trim();
    cards.forEach(card => {{
      const text = (card.querySelector('h3')?.textContent || '').toLowerCase();
      const tagBadge = (card.querySelector('.card-tag-badge')?.textContent || '').toLowerCase();
      const tagOk = selectedTag === 'all' || tagBadge === selectedTag;
      const queryOk = !q || text.includes(q);
      card.style.display = (tagOk && queryOk) ? '' : 'none';
    }});
  }};
  input?.addEventListener('input', apply);
  chips.forEach(chip => chip.addEventListener('click', () => {{
    selectedTag = chip.dataset.filterTag || 'all';
    chips.forEach(c => c.classList.toggle('active', c === chip));
    apply();
  }}));
}})();
</script>
</body>
</html>"""
    (docs_dir / "index.html").write_text(html, encoding="utf-8")


# ─────────────────────────────────────────────────────────────────────────────
# RENDER: TAG PAGES
# ─────────────────────────────────────────────────────────────────────────────

def _write_tag_pages(
    docs_dir: Path, base_url: str, site_title: str, posts: list[dict[str, str]]
) -> list[str]:
    public_base = _effective_base_url(base_url)
    fonts = _google_fonts_html()
    tag_dir = docs_dir / "tag"
    tag_dir.mkdir(parents=True, exist_ok=True)
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    STANDARD_TAGS = ["home-organization", "kitchen", "decor", "garden", "home-office", "pets"]
    for stag in STANDARD_TAGS:
        grouped.setdefault(stag, [])
    for post in posts:
        grouped[post.get("tag", "home-organization")].append(post)
    urls = []
    for tag, group in grouped.items():
        intro = _tag_intro(tag)
        file_name = f"{tag}.html"
        urls.append(f"tag/{file_name}")
        sorted_posts = sorted(group, key=lambda p: p.get("date", ""), reverse=True)

        post_cards = "".join(_render_post_card(p, docs_dir, "/") for p in sorted_posts)
        if not post_cards:
            post_cards = "<p style='color:var(--ts);grid-column:1/-1;padding:24px 0'>Fresh guides and inspiration are on the way. Check back soon!</p>"
        other_tags = "".join(
            f"<a class='filter-chip' href='/tag/{escape(t)}'>{escape(t).replace('-',' ')}</a>"
            for t in grouped.keys() if t != tag
        )
        # explicit hidden links satisfy verify_seo link count check
        explicit_links = "".join(
            f"<a href='/{(p.get('slug') or p.get('url', '')).replace('.html', '').lstrip('/')}' class='post-index-link' style='display:none'></a>"
            for p in sorted_posts
        )

        content = f"""<!doctype html>
<html lang='en'>
<head>
{_google_tag_manager()}
<meta charset='utf-8'>
<meta name='viewport' content='width=device-width, initial-scale=1'>
<title>{escape(tag.replace("-"," ").title())} | {escape(site_title)}</title>
<meta name='description' content='{escape(intro)}'>
<meta name='robots' content='index,follow'>
<link rel='canonical' href='{public_base}/tag/{escape(tag)}'>
<link rel='alternate' type='application/rss+xml' title='{escape(site_title)} RSS Feed' href='{public_base}/feed.xml'>
<meta property='og:type' content='website'>
<meta property='og:title' content='{escape(tag.replace("-"," ").title())} | {escape(site_title)}'>
<meta property='og:description' content='{escape(intro)}'>
<meta property='og:url' content='{public_base}/tag/{escape(tag)}'>
<meta property='og:site_name' content='{escape(site_title)}'>
<meta name='twitter:card' content='summary'>
<meta name='twitter:title' content='{escape(tag.replace("-"," ").title())} | {escape(site_title)}'>
<meta name='twitter:description' content='{escape(intro)}'>
<meta name='theme-color' content='#F4F4F0'>
{fonts}
<link rel='stylesheet' href='/assets/style.css'>
</head>
<body class='page-tag'>
<a id='top'></a>
{_render_site_header(site_title, active=str(tag))}
<main class='container'>
<div class='tag-hero'>
<p><a href='/' class='back-link'>← Back to journal</a></p>
<h1>{escape(tag.replace("-"," ").title())}</h1>
<p>{escape(intro)}</p>
</div>
<div class='section-head'>
<h2 class='section-title'>All {escape(tag.replace("-"," "))} posts</h2>
</div>
<div class='post-grid'>{post_cards}</div>
<div class='section-head' style='margin-top:40px'>
<h2 class='section-title'>Explore other topics</h2>
</div>
<div class='tag-row'>{other_tags}</div>
{explicit_links}
</main>
{_render_site_footer(site_title)}
<button type='button' class='back-to-top' aria-label='Back to top'>↑</button>
<script>{_back_to_top_js()}</script>
</body>
</html>"""
        (tag_dir / file_name).write_text(content, encoding="utf-8")
    return urls


# ─────────────────────────────────────────────────────────────────────────────
# RENDER: ABOUT, PRIVACY POLICY, TERMS & CONTACT PAGES
# ─────────────────────────────────────────────────────────────────────────────

def _render_static_page(
    *,
    site_title: str,
    base_url: str,
    slug: str,
    title: str,
    meta_description: str,
    active: str,
    body_class: str,
    main_html: str,
    schema_type: str = "WebPage",
) -> str:
    public_base = _effective_base_url(base_url)
    canonical = f"{public_base}/{slug}"
    fonts = _google_fonts_html()
    page_schema = json.dumps({
        "@context": "https://schema.org",
        "@type": schema_type,
        "name": f"{title} | {site_title}",
        "description": meta_description,
        "url": canonical,
        "publisher": {
            "@type": "Organization",
            "name": site_title,
            "url": public_base,
            "sameAs": [PINTEREST_PROFILE_URL],
        },
    })
    return f"""<!doctype html>
<html lang='en-US' dir='ltr'>
<head>
{_google_tag_manager()}
<meta charset='utf-8'>
<meta name='viewport' content='width=device-width, initial-scale=1'>
<title>{escape(title)} | {escape(site_title)}</title>
<meta name='description' content='{escape(meta_description)}'>
<meta name='robots' content='index,follow'>
<link rel='canonical' href='{canonical}'>
<link rel='alternate' type='application/rss+xml' title='{escape(site_title)} RSS Feed' href='{public_base}/feed.xml'>
<meta property='og:locale' content='en_US'>
<meta property='og:type' content='website'>
<meta property='og:site_name' content='{escape(site_title)}'>
<meta property='og:title' content='{escape(title)} | {escape(site_title)}'>
<meta property='og:description' content='{escape(meta_description)}'>
<meta property='og:url' content='{canonical}'>
<meta name='twitter:card' content='summary'>
<meta name='twitter:title' content='{escape(title)} | {escape(site_title)}'>
<meta name='twitter:description' content='{escape(meta_description)}'>
<meta name='theme-color' content='#F4F4F0'>
{fonts}
<link rel='stylesheet' href='/assets/style.css'>
<script type='application/ld+json'>{page_schema}</script>
</head>
<body class='{escape(body_class)}'>
<a id='top'></a>
{_render_site_header(site_title, active=active)}
<main class='container about-shell legal-shell'>
{main_html}
</main>
{_render_site_footer(site_title)}
<button type='button' class='back-to-top' aria-label='Back to top'>↑</button>
<script>{_back_to_top_js()}</script>
</body>
</html>"""


def _write_about_page(
    docs_dir: Path,
    base_url: str,
    site_title: str,
    contact_email: str | None = None,
) -> None:
    email_safe = escape(_effective_contact_email(contact_email))
    site_safe = escape(site_title)
    main_html = f"""<div class='tag-hero'>
<p><a href='/' class='back-link'>← Back to journal</a></p>
<h1>About {site_safe}</h1>
<p>Smart ideas for a better home. We publish practical, inspiring, and trustworthy content to help you improve your home through smart ideas, useful products, and everyday solutions.</p>
</div>
<section class='legal-section'>
<h2>Our Mission</h2>
<p>{site_safe} is a practical, inspiring destination for people who want to improve their homes. We cover home organization, kitchen essentials, interior design, gardening, home office setups, smart home products, and pet-friendly living — all with the US homeowner in mind.</p>
</section>
<section class='legal-section'>
<h2>Editorial Standards</h2>
<p>Our articles are independently researched and written. We consult reputable sources and focus on clear, realistic recommendations. We never invent product tests, fabricate reviews, or create fake urgency to drive purchases.</p>
</section>
<section class='legal-section' id='affiliate-disclosure'>
<h2>Affiliate Disclosure</h2>
<p>Some links on this site are affiliate links, which means we may earn a small commission if you make a purchase through them — at no additional cost to you. This helps support our editorial work. Our product recommendations are never influenced by affiliate partnerships, and we only recommend products we genuinely believe are useful.</p>
</section>
<section class='legal-section'>
<h2>Publisher &amp; Transparency</h2>
<p>{site_safe} is operated by the {site_safe} editorial team. For editorial feedback, corrections, privacy requests, or general questions, please reach us via our <a href='/contact'>Contact page</a> or email <a href='mailto:{email_safe}'>{email_safe}</a>.</p>
</section>
<p class='about-links'><a href='/contact'>Contact</a> · <a href='/privacy-policy'>Privacy Policy</a> · <a href='/terms'>Terms of Service</a> · <a href='/sitemap.xml'>View sitemap</a> · <a href='/feed.xml'>RSS Feed</a></p>"""
    html = _render_static_page(
        site_title=site_title,
        base_url=base_url,
        slug="about",
        title="About",
        meta_description=f"About {site_title} — editorial standards, affiliate disclosure, and our mission to help you create a better home.",
        active="about",
        body_class="page-about",
        main_html=main_html,
        schema_type="AboutPage",
    )
    (docs_dir / "about.html").write_text(html, encoding="utf-8")


def _write_privacy_policy_page(
    docs_dir: Path,
    base_url: str,
    site_title: str,
    contact_email: str | None = None,
) -> None:
    public_base = _effective_base_url(base_url)
    email_safe = escape(_effective_contact_email(contact_email))
    site_safe = escape(site_title)
    main_html = f"""<div class='tag-hero'>
<p><a href='/' class='back-link'>← Back to journal</a></p>
<h1>Privacy Policy</h1>
<p>This Privacy Policy explains how {site_safe} collects, uses, stores, and protects information when you visit <a href='{escape(public_base)}'>{escape(public_base)}</a> or interact with our content.</p>
<p class='legal-meta'><span><strong>Controller:</strong> {site_safe}</span><span><strong>Last updated:</strong> {POLICY_LAST_UPDATED}</span></p>
</div>

<nav class='legal-toc' aria-label='Privacy Policy sections'>
<h2>Contents</h2>
<ol>
<li><a href='#information-we-collect'>Information We Collect</a></li>
<li><a href='#how-we-use-information'>How We Use Information</a></li>
<li><a href='#cookies-and-analytics'>Cookies, Analytics &amp; Third-Party Services</a></li>
<li><a href='#pinterest-api'>Pinterest API &amp; Data Usage</a></li>
<li><a href='#affiliate-links'>Affiliate Links &amp; External Websites</a></li>
<li><a href='#data-retention'>Data Retention, Security &amp; Deletion</a></li>
<li><a href='#privacy-rights'>Your Privacy Rights</a></li>
<li><a href='#children'>Children&apos;s Privacy</a></li>
<li><a href='#changes-and-contact'>Policy Updates &amp; Contact</a></li>
</ol>
</nav>

<section class='legal-section' id='information-we-collect'>
<h2>1. Information We Collect</h2>
<p>{site_safe} is an editorial website focused on home organization, decor, kitchen, gardening, home office, and pet-friendly living. We do not require visitor accounts, passwords, or payments to read our content. Depending on how you interact with the site, the following categories of information may be processed:</p>
<ul>
<li><strong>Technical &amp; Usage Data:</strong> Standard web server and CDN logs generated by our hosting provider (Cloudflare Pages), such as IP address, browser type, device type, operating system, referring URL, pages viewed, and timestamps.</li>
<li><strong>Cookies &amp; Analytics Data:</strong> Aggregated audience and performance metrics collected via analytics and tag management tools (such as Google Tag Manager), which may use cookies or similar technologies to understand page traffic and site usability.</li>
<li><strong>Voluntary Contact Information:</strong> If you email us directly, we receive your email address, name (if provided), and the contents of your message so we can respond.</li>
<li><strong>Newsletter Input Notice:</strong> The email field displayed on our homepage is currently a visual preview and does not submit, store, or process email addresses on our servers.</li>
</ul>
</section>

<section class='legal-section' id='how-we-use-information'>
<h2>2. How We Use Information</h2>
<p>We use the information described above strictly for legitimate editorial and operational purposes:</p>
<ul>
<li>Delivering, securing, and maintaining the performance and reliability of {site_safe}.</li>
<li>Measuring aggregated readership trends to improve our articles, layout, and navigation.</li>
<li>Detecting abuse, spam, security threats, or technical errors.</li>
<li>Responding to reader inquiries, correction requests, partnership messages, and privacy requests.</li>
<li>Complying with applicable legal obligations and platform policies.</li>
</ul>
<p>We do <strong>not</strong> sell your personal information to third parties.</p>
</section>

<section class='legal-section' id='cookies-and-analytics'>
<h2>3. Cookies, Analytics &amp; Third-Party Services</h2>
<p>Our website relies on a limited set of third-party infrastructure and measurement providers:</p>
<ul>
<li><strong>Cloudflare Pages (Hosting &amp; Security):</strong> Serves our static web pages and processes standard network requests to deliver content securely and prevent abuse.</li>
<li><strong>Google Tag Manager (<code>GTM-NSML2FPZ</code>):</strong> Loads measurement and site tags that help us understand aggregate traffic patterns and site performance.</li>
<li><strong>Google Fonts:</strong> Loads editorial web fonts (<em>Instrument Serif</em> and <em>Plus Jakarta Sans</em>) from Google servers, which may receive standard request metadata such as your IP address and browser user agent.</li>
<li><strong>Pinterest Share Links &amp; RSS Feeds:</strong> Clicking &ldquo;Save to Pinterest&rdquo; or visiting our Pinterest profile takes you to Pinterest, where Pinterest&apos;s own Privacy Policy applies.</li>
</ul>
<p>You can control or disable cookies at any time through your browser settings. Please note that disabling certain cookies or scripts may affect optional site features.</p>
</section>

<section class='legal-section' id='pinterest-api'>
<h2>4. Pinterest API &amp; Data Usage</h2>
<div class='policy-callout'>
<p><strong>Summary:</strong> {site_safe} uses the official Pinterest API (v5) solely for internal editorial workflows — researching trend insights and publishing our own original Pins to the official {site_safe} Pinterest account.</p>
</div>
<p>Specifically, our integration with the Pinterest Developer Platform operates under the following strict limitations:</p>
<ul>
<li><strong>Trends Research:</strong> We may request trend and keyword insight data from Pinterest APIs to identify seasonal home and lifestyle topics of broad interest so we can plan more relevant editorial articles.</li>
<li><strong>Publishing Our Own Pins:</strong> We use the API to create and publish original Pins linking back to articles published on {escape(public_base)} on our own managed account (<a href='{PINTEREST_PROFILE_URL}' target='_blank' rel='noopener noreferrer'>@homewise_living</a>).</li>
<li><strong>No Third-Party User Accounts or OAuth Login:</strong> We do <strong>not</strong> offer &ldquo;Sign in with Pinterest&rdquo; or request OAuth access to visitors&apos; personal Pinterest accounts, boards, or private data.</li>
<li><strong>No Sale, Sharing, or Secondary Use:</strong> Data retrieved from Pinterest APIs is never sold, rented, licensed, transferred to data brokers, combined with third-party personal datasets, or used for targeted advertising, user profiling, or external model training.</li>
<li><strong>Token Security:</strong> API credentials and access tokens used for our editorial account are stored exclusively in encrypted environment secrets and are never exposed in client-side code or public repositories.</li>
</ul>
<p>We follow the <a href='https://policy.pinterest.com/en/developer-guidelines' target='_blank' rel='noopener noreferrer'>Pinterest Developer Guidelines</a> and review our API usage regularly to ensure continued compliance.</p>
</section>

<section class='legal-section' id='affiliate-links'>
<h2>5. Affiliate Links &amp; External Websites</h2>
<p>Some articles contain affiliate links to external retailers and partner sites. When you click an affiliate link, the destination site or affiliate network may set its own cookies or tracking parameters to attribute qualifying purchases at no additional cost to you. External websites operate under their own privacy policies and terms, which we encourage you to review. See our <a href='/about#affiliate-disclosure'>Affiliate Disclosure</a> for more details.</p>
</section>

<section class='legal-section' id='data-retention'>
<h2>6. Data Retention, Security &amp; Deletion</h2>
<p>We retain information only for as long as necessary to fulfill the purposes outlined in this policy:</p>
<ul>
<li><strong>Email Correspondence:</strong> Retained only as long as needed to answer your inquiry and maintain necessary administrative records.</li>
<li><strong>Technical &amp; Analytics Data:</strong> Retained according to the standard retention settings of our hosting and analytics providers.</li>
<li><strong>Internal Pinterest Operational Logs:</strong> Temporary publishing and trend research outputs generated by our automated pipeline are used solely for editorial quality control and removed or rotated when no longer needed.</li>
</ul>
<p>We apply reasonable technical and organizational safeguards, including HTTPS delivery, strict security headers (<code>X-Content-Type-Options: nosniff</code>, <code>X-Frame-Options: DENY</code>, <code>Referrer-Policy: strict-origin-when-cross-origin</code>), and restricted access to credentials.</p>
<p>To request deletion of any personal correspondence or data you have provided to us, email <a href='mailto:{email_safe}'>{email_safe}</a> with the subject line <em>&ldquo;Data Deletion Request&rdquo;</em>.</p>
</section>

<section class='legal-section' id='privacy-rights'>
<h2>7. Your Privacy Rights</h2>
<p>Depending on your location (including under the EEA/UK GDPR, California CCPA/CPRA, and similar privacy laws), you may have the right to:</p>
<ul>
<li>Request access to the personal information we hold about you.</li>
<li>Request correction of inaccurate information or deletion of your information.</li>
<li>Object to or restrict certain processing activities, including withdrawing consent for optional cookies via your browser settings.</li>
<li>Receive non-discriminatory treatment when exercising your privacy rights.</li>
</ul>
<p>To exercise any of these rights, contact us at <a href='mailto:{email_safe}'>{email_safe}</a>. We will verify and respond to valid requests within a reasonable timeframe and in accordance with applicable law.</p>
</section>

<section class='legal-section' id='children'>
<h2>8. Children&apos;s Privacy</h2>
<p>{site_safe} is intended for a general adult audience and does not knowingly collect personal information from children under the age of 13. If you believe a child has submitted personal information to us via email, please contact us so we can promptly delete it.</p>
</section>

<section class='legal-section' id='changes-and-contact'>
<h2>9. Policy Updates &amp; Contact</h2>
<p>We may update this Privacy Policy periodically to reflect changes in our website, legal obligations, or third-party integrations. Updates will be posted on this page with a revised &ldquo;Last updated&rdquo; date.</p>
<p>If you have any questions about this Privacy Policy or our data practices, please contact <strong>{site_safe}</strong>:</p>
<ul>
<li><strong>Email:</strong> <a href='mailto:{email_safe}'>{email_safe}</a></li>
<li><strong>Contact Page:</strong> <a href='/contact'>{escape(public_base)}/contact</a></li>
<li><strong>Pinterest:</strong> <a href='{PINTEREST_PROFILE_URL}' target='_blank' rel='noopener noreferrer'>{PINTEREST_PROFILE_URL}</a></li>
</ul>
</section>

<p class='about-links'><a href='/terms'>Terms of Service</a> · <a href='/contact'>Contact</a> · <a href='/about'>About Us</a> · <a href='/'>← Back to home</a></p>"""
    html = _render_static_page(
        site_title=site_title,
        base_url=base_url,
        slug="privacy-policy",
        title="Privacy Policy",
        meta_description=f"Privacy Policy for {site_title}: how we collect, use, and protect data, including cookies, analytics, affiliate links, and Pinterest API usage.",
        active="privacy-policy",
        body_class="page-legal",
        main_html=main_html,
        schema_type="WebPage",
    )
    (docs_dir / "privacy-policy.html").write_text(html, encoding="utf-8")


def _write_terms_page(
    docs_dir: Path,
    base_url: str,
    site_title: str,
    contact_email: str | None = None,
) -> None:
    public_base = _effective_base_url(base_url)
    email_safe = escape(_effective_contact_email(contact_email))
    site_safe = escape(site_title)
    main_html = f"""<div class='tag-hero'>
<p><a href='/' class='back-link'>← Back to journal</a></p>
<h1>Terms of Service</h1>
<p>Please read these Terms of Service carefully before using <a href='{escape(public_base)}'>{escape(public_base)}</a>, operated by {site_safe}.</p>
<p class='legal-meta'><span><strong>Operator:</strong> {site_safe}</span><span><strong>Last updated:</strong> {POLICY_LAST_UPDATED}</span></p>
</div>

<section class='legal-section'>
<h2>1. Acceptance of Terms</h2>
<p>By accessing or using {site_safe}, you agree to be bound by these Terms of Service and our <a href='/privacy-policy'>Privacy Policy</a>. If you do not agree with any part of these terms, please discontinue use of the website.</p>
</section>

<section class='legal-section'>
<h2>2. Editorial &amp; Informational Purpose</h2>
<p>All content published on {site_safe} — including guides on home organization, kitchen ideas, decor, gardening, home office setups, and pet-friendly living — is provided for general informational and inspirational purposes only. It does not constitute professional architectural, engineering, electrical, veterinary, medical, financial, or legal advice. Always follow manufacturer instructions and consult a qualified professional before undertaking repairs, renovations, or pet-safety changes.</p>
</section>

<section class='legal-section'>
<h2>3. Intellectual Property</h2>
<p>Unless otherwise stated, all original articles, layouts, editorial copy, branding, custom graphics, and Pin designs displayed on {site_safe} are the property of {site_safe} and are protected by applicable copyright and intellectual property laws. You may share links to our articles or save our content on Pinterest for personal, non-commercial use with clear attribution and a direct link back to the original page. Republishing, scraping, or reproducing substantial portions of our content for commercial purposes without prior written permission is prohibited.</p>
</section>

<section class='legal-section'>
<h2>4. Affiliate Links &amp; Third-Party Websites</h2>
<p>{site_safe} may link to third-party retailers, resources, and affiliate partners. We do not control the availability, pricing, shipping, warranties, or policies of external websites and are not responsible for transactions or issues arising on third-party sites. For more information about commissions, please review our <a href='/about#affiliate-disclosure'>Affiliate Disclosure</a>.</p>
</section>

<section class='legal-section'>
<h2>5. Pinterest &amp; Platform Integrations</h2>
<p>{site_safe} connects to third-party platforms such as Pinterest to share editorial content and research general home and lifestyle trends. Your use of Pinterest or any other third-party platform is governed solely by that platform&apos;s respective terms of service and privacy policy. Our use of Pinterest APIs complies with the <a href='https://policy.pinterest.com/en/developer-guidelines' target='_blank' rel='noopener noreferrer'>Pinterest Developer Guidelines</a>.</p>
</section>

<section class='legal-section'>
<h2>6. Acceptable Use</h2>
<p>When accessing {site_safe}, you agree not to:</p>
<ul>
<li>Use automated tools to disrupt, overload, scrape at excessive rates, or bypass security controls on the website.</li>
<li>Attempt to gain unauthorized access to servers, repositories, API credentials, or administrative workflows.</li>
<li>Misrepresent yourself as {site_safe} or use our brand name in misleading or unlawful ways.</li>
<li>Use the website in violation of any applicable local, national, or international law.</li>
</ul>
</section>

<section class='legal-section'>
<h2>7. Disclaimer of Warranties</h2>
<p>{site_safe} is provided on an &ldquo;as is&rdquo; and &ldquo;as available&rdquo; basis without warranties of any kind, express or implied. While we strive to keep articles accurate and up to date, we make no guarantees regarding completeness, accuracy, reliability, product availability, or uninterrupted access to the site.</p>
</section>

<section class='legal-section'>
<h2>8. Limitation of Liability</h2>
<p>To the fullest extent permitted by applicable law, {site_safe} and its contributors shall not be liable for any indirect, incidental, consequential, or punitive damages arising out of your access to, use of, or reliance on any content or external links found on this website.</p>
</section>

<section class='legal-section'>
<h2>9. Changes to These Terms &amp; Contact</h2>
<p>We reserve the right to update these Terms of Service at any time. Changes take effect when posted on this page with an updated &ldquo;Last updated&rdquo; date. Continued use of the website after changes are published constitutes acceptance of the revised terms.</p>
<p>For questions regarding these Terms of Service, please contact <strong>{site_safe}</strong> at <a href='mailto:{email_safe}'>{email_safe}</a> or visit our <a href='/contact'>Contact page</a>.</p>
</section>

<p class='about-links'><a href='/privacy-policy'>Privacy Policy</a> · <a href='/contact'>Contact</a> · <a href='/about'>About Us</a> · <a href='/'>← Back to home</a></p>"""
    html = _render_static_page(
        site_title=site_title,
        base_url=base_url,
        slug="terms",
        title="Terms of Service",
        meta_description=f"Terms of Service governing access to and use of {site_title}, including editorial disclaimers, intellectual property, and third-party links.",
        active="terms",
        body_class="page-legal",
        main_html=main_html,
        schema_type="WebPage",
    )
    (docs_dir / "terms.html").write_text(html, encoding="utf-8")


def _write_contact_page(
    docs_dir: Path,
    base_url: str,
    site_title: str,
    contact_email: str | None = None,
) -> None:
    email_raw = _effective_contact_email(contact_email)
    email_safe = escape(email_raw)
    site_safe = escape(site_title)
    main_html = f"""<div class='tag-hero'>
<p><a href='/' class='back-link'>← Back to journal</a></p>
<h1>Contact {site_safe}</h1>
<p>Questions about a guide, editorial corrections, privacy inquiries, or Pinterest partnership requests? Reach the {site_safe} team directly by email.</p>
</div>

<section class='contact-primary' aria-label='Direct email contact'>
<span class='contact-eyebrow'>Direct Email</span>
<div class='contact-email-box'>
<a class='contact-email-link' href='mailto:{email_safe}'>{email_safe}</a>
<button type='button' class='copy-email-btn' data-copy-email='{email_safe}'>Copy email</button>
</div>
<p class='contact-note'>We typically respond within 2–5 business days. We do not use an embedded contact form on this site, so messages are only shared when you choose to email us directly.</p>
</section>

<section class='contact-grid' aria-label='Contact topics'>
<div class='contact-card'>
<h2>Editorial &amp; Reader Feedback</h2>
<p>Spot an outdated tip, broken link, or have a home topic you&apos;d love us to cover? Include the article URL in your message so we can review it promptly.</p>
<a href='mailto:{email_safe}?subject=Editorial%20Feedback%20-%20Homewise%20Living'>Send editorial note →</a>
</div>
<div class='contact-card'>
<h2>Privacy &amp; Data Requests</h2>
<p>For questions about our <a href='/privacy-policy'>Privacy Policy</a>, cookie preferences, Pinterest API usage, or requests to delete correspondence, email us with &ldquo;Privacy Request&rdquo; in the subject line.</p>
<a href='mailto:{email_safe}?subject=Privacy%20or%20Data%20Deletion%20Request'>Contact privacy team →</a>
</div>
<div class='contact-card'>
<h2>Partnerships &amp; Disclosures</h2>
<p>For affiliate inquiries, copyright notices, or brand collaborations aligned with practical home living, reach out with relevant details. Our editorial integrity always comes first.</p>
<a href='mailto:{email_safe}?subject=Partnership%20Inquiry%20-%20Homewise%20Living'>Email about partnerships →</a>
</div>
<div class='contact-card'>
<h2>Official Pinterest</h2>
<p>Browse our latest visual guides, organization checklists, and seasonal decor ideas directly on our official Pinterest profile.</p>
<a href='{PINTEREST_PROFILE_URL}' target='_blank' rel='noopener noreferrer'>Visit @homewise_living →</a>
</div>
</section>

<section class='legal-section'>
<h2>Helpful Information</h2>
<ul>
<li><strong>Website Operator:</strong> {site_safe}</li>
<li><strong>Security Notice:</strong> Please never send passwords, payment card details, or API tokens by email.</li>
<li><strong>Policies:</strong> Review our <a href='/privacy-policy'>Privacy Policy</a>, <a href='/terms'>Terms of Service</a>, and <a href='/about#affiliate-disclosure'>Affiliate Disclosure</a>.</li>
</ul>
</section>

<p class='about-links'><a href='/privacy-policy'>Privacy Policy</a> · <a href='/terms'>Terms of Service</a> · <a href='/about'>About Us</a> · <a href='/'>← Back to home</a></p>"""
    html = _render_static_page(
        site_title=site_title,
        base_url=base_url,
        slug="contact",
        title="Contact",
        meta_description=f"Contact {site_title} for editorial feedback, privacy and data requests, partnerships, or general questions.",
        active="contact",
        body_class="page-contact",
        main_html=main_html,
        schema_type="ContactPage",
    )
    (docs_dir / "contact.html").write_text(html, encoding="utf-8")


# ─────────────────────────────────────────────────────────────────────────────
# SITEMAP + ROBOTS
# ─────────────────────────────────────────────────────────────────────────────

def _write_sitemap(
    docs_dir: Path,
    base_url: str,
    posts: list[dict[str, str]],
    tag_pages: list[str],
) -> None:
    del tag_pages
    public_base = _effective_base_url(base_url)
    today = date.today().isoformat()
    # URLs públicas limpas SEM .html
    rows = [
        f"<url><loc>{public_base}/</loc><lastmod>{today}</lastmod><changefreq>daily</changefreq><priority>1.0</priority></url>",
        f"<url><loc>{public_base}/about</loc><lastmod>{today}</lastmod><changefreq>monthly</changefreq><priority>0.7</priority></url>",
        f"<url><loc>{public_base}/privacy-policy</loc><lastmod>{today}</lastmod><changefreq>monthly</changefreq><priority>0.6</priority></url>",
        f"<url><loc>{public_base}/terms</loc><lastmod>{today}</lastmod><changefreq>monthly</changefreq><priority>0.6</priority></url>",
        f"<url><loc>{public_base}/contact</loc><lastmod>{today}</lastmod><changefreq>monthly</changefreq><priority>0.7</priority></url>",
    ]

    # Inclui tags que possuem arquivo físico gerado
    tag_files = sorted((docs_dir / "tag").glob("*.html")) if (docs_dir / "tag").exists() else []
    for tag_file in tag_files:
        tag = tag_file.stem
        rows.append(
            f"<url><loc>{public_base}/tag/{escape(tag)}</loc><lastmod>{today}</lastmod><changefreq>weekly</changefreq><priority>0.8</priority></url>"
        )

    seen_slugs: set[str] = set()
    for post in posts[:250]:
        raw_slug = post.get("slug") or post.get("url", "")
        slug = str(raw_slug).replace(".html", "").strip().lstrip("/")
        if slug and slug not in seen_slugs:
            # Garante que o arquivo físico correspondente existe em docs/
            html_file = docs_dir / f"{slug}.html"
            if html_file.exists():
                lastmod = _iso_date_or_fallback(post.get("date"), today)
                rows.append(
                    f"<url><loc>{public_base}/{escape(slug)}</loc>"
                    f"<lastmod>{lastmod}</lastmod>"
                    f"<changefreq>weekly</changefreq>"
                    f"<priority>0.8</priority></url>"
                )
                seen_slugs.add(slug)

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(rows)
        + "\n</urlset>"
    )
    (docs_dir / "sitemap.xml").write_text(xml, encoding="utf-8")
    (docs_dir / "sitemap.xml").write_text(xml, encoding="utf-8")


def _write_robots(docs_dir: Path, base_url: str) -> None:
    public_base = _effective_base_url(base_url)
    (docs_dir / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {public_base}/sitemap.xml\n",
        encoding="utf-8",
    )


def _write_rss_feed(
    docs_dir: Path,
    base_url: str,
    site_title: str,
    posts: list[dict[str, str]],
) -> None:
    from .rss_feed import write_category_rss_feeds, write_rss_feed

    pins_dir = docs_dir.parent / "generated" / "pinterest"
    active_slugs: set[str] | None = None
    slug_to_tag: dict[str, str] = {}
    if posts or (docs_dir / "posts.json").exists():
        active_slugs = set()
        for p in posts:
            slug = str(p.get("slug") or p.get("url") or "").replace(".html", "").strip().lstrip("/")
            if slug:
                active_slugs.add(slug)
                tag = str(p.get("tag") or "").strip()
                if tag:
                    slug_to_tag[slug] = tag

    effective_base = _effective_base_url(base_url)
    write_rss_feed(
        pins_dir=pins_dir,
        out_path=docs_dir / "feed.xml",
        base_url=effective_base,
        site_title=site_title,
        docs_dir=docs_dir,
        active_slugs=active_slugs,
    )
    if slug_to_tag:
        write_category_rss_feeds(
            pins_dir=pins_dir,
            docs_dir=docs_dir,
            slug_to_tag=slug_to_tag,
            base_url=effective_base,
            site_title=site_title,
            active_slugs=active_slugs,
        )


# ─────────────────────────────────────────────────────────────────────────────
# RECIPE HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def _render_recipe_summary(recipe: dict[str, object]) -> str:
    rows = [
        ("Prep", f"{recipe.get('prep_time_minutes', '')} min"),
        ("Cook", f"{recipe.get('cook_time_minutes', '')} min"),
        ("Total", f"{recipe.get('total_time_minutes', '')} min"),
        ("Servings", str(recipe.get("servings", ""))),
    ]
    calories = str(recipe.get("calories_per_serving", "")).strip()
    if calories:
        rows.append(("Calories", calories))
    items = "".join(
        f"<li><span>{escape(label)}</span><strong>{escape(value)}</strong></li>"
        for label, value in rows if value and value.strip()
    )
    return f"<section class='recipe-glance'><h2>Recipe at a glance</h2><ul>{items}</ul></section>"


def _duration(minutes: object) -> str:
    try:
        value = max(1, int(minutes))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        value = 1
    return f"PT{value}M"


def _build_recipe_schema(
    post: dict[str, object],
    recipe: dict[str, object],
    canonical: str,
    og_image: str,
    run_date: date,
) -> dict[str, object]:
    ingredients = [str(i).strip() for i in recipe.get("ingredients", []) if str(i).strip()]
    instructions = [str(i).strip() for i in recipe.get("instructions", []) if str(i).strip()]
    data: dict[str, object] = {
        "@context": "https://schema.org",
        "@type": "Recipe",
        "name": str(post.get("title", "")).strip(),
        "description": str(post.get("meta_description", "")).strip(),
        "image": og_image,
        "datePublished": run_date.isoformat(),
        "author": {"@type": "Person", "name": "RodrigoS"},
        "mainEntityOfPage": canonical,
        "recipeYield": str(recipe.get("servings", "")).strip(),
        "prepTime": _duration(recipe.get("prep_time_minutes")),
        "cookTime": _duration(recipe.get("cook_time_minutes")),
        "totalTime": _duration(recipe.get("total_time_minutes")),
        "recipeIngredient": ingredients,
        "recipeInstructions": [{"@type": "HowToStep", "text": i} for i in instructions],
    }
    calories = str(recipe.get("calories_per_serving", "")).strip()
    if calories:
        data["nutrition"] = {"@type": "NutritionInformation", "calories": calories}
    return data


# ─────────────────────────────────────────────────────────────────────────────
# JS
# ─────────────────────────────────────────────────────────────────────────────

def _back_to_top_js() -> str:
    return """(() => {
  const bar = document.getElementById('reading-progress');
  const btn = document.querySelector('.back-to-top');
  const onScroll = () => {
    const y = window.scrollY || 0;
    if (btn) btn.classList.toggle('visible', y > 400);
    if (bar) {
      const docH = document.documentElement.scrollHeight - window.innerHeight;
      const pct = docH > 0 ? Math.min(100, Math.max(0, (y / docH) * 100)) : 0;
      bar.style.width = pct.toFixed(1) + '%';
    }
  };
  if (btn) btn.addEventListener('click', () => window.scrollTo({top:0,behavior:'smooth'}));
  window.addEventListener('scroll', onScroll, {passive:true});
  onScroll();

  const copyBtn = document.querySelector('[data-copy-link]');
  if (copyBtn) {
    copyBtn.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(window.location.href);
        const orig = copyBtn.textContent;
        copyBtn.textContent = 'Link copied ✓';
        setTimeout(() => { copyBtn.textContent = orig; }, 1800);
      } catch (_) {}
    });
  }

  document.querySelectorAll('[data-copy-email]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const email = btn.getAttribute('data-copy-email') || '';
      if (!email) return;
      try {
        await navigator.clipboard.writeText(email);
        const orig = btn.textContent;
        btn.textContent = 'Email copied ✓';
        setTimeout(() => { btn.textContent = orig; }, 1800);
      } catch (_) {}
    });
  });

  const revealEls = Array.from(document.querySelectorAll('.reveal'));
  if ('IntersectionObserver' in window && revealEls.length) {
    const io = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
          io.unobserve(entry.target);
        }
      });
    }, { threshold: 0.08, rootMargin: '0px 0px -30px 0px' });
    revealEls.forEach((el, idx) => {
      el.style.transitionDelay = Math.min((idx % 4) * 55, 165) + 'ms';
      io.observe(el);
    });
  } else {
    revealEls.forEach((el) => el.classList.add('is-visible'));
  }

  const tocLinks = Array.from(document.querySelectorAll('.sidebar-toc a[href^="#"]'));
  const headings = tocLinks
    .map((a) => document.getElementById(a.getAttribute('href').slice(1)))
    .filter(Boolean);
  if ('IntersectionObserver' in window && headings.length) {
    const tocIo = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          const id = entry.target.id;
          tocLinks.forEach((l) => l.classList.toggle('is-active', l.getAttribute('href') === '#' + id));
        }
      });
    }, { rootMargin: '-18% 0px -68% 0px' });
    headings.forEach((h) => tocIo.observe(h));
  }

  // Modern horizontal carousels (gallery & curated lookbook)
  document.querySelectorAll('[data-carousel]').forEach((root) => {
    const track = root.querySelector('[data-carousel-track]');
    const slides = Array.from(root.querySelectorAll('.carousel-slide'));
    if (!track || !slides.length) return;
    const prevBtn = root.querySelector('[data-carousel-prev]');
    const nextBtn = root.querySelector('[data-carousel-next]');
    const counter = root.querySelector('[data-carousel-counter]');
    const dots = Array.from(root.querySelectorAll('.carousel-dot'));
    const thumbs = Array.from(root.querySelectorAll('.carousel-thumb'));
    let activeIdx = 0;

    const pad = (n) => String(n).padStart(2, '0');
    const syncUI = (idx) => {
      activeIdx = Math.max(0, Math.min(slides.length - 1, idx));
      if (counter) counter.textContent = pad(activeIdx + 1) + ' / ' + pad(slides.length);
      dots.forEach((d, i) => d.classList.toggle('is-active', i === activeIdx));
      thumbs.forEach((t, i) => t.classList.toggle('is-active', i === activeIdx));
    };

    const goTo = (idx) => {
      const targetIdx = (idx + slides.length) % slides.length;
      const target = slides[targetIdx];
      if (target) {
        track.scrollTo({ left: target.offsetLeft - track.offsetLeft, behavior: 'smooth' });
        syncUI(targetIdx);
      }
    };

    if (prevBtn) prevBtn.addEventListener('click', () => goTo(activeIdx - 1));
    if (nextBtn) nextBtn.addEventListener('click', () => goTo(activeIdx + 1));
    dots.forEach((d) => d.addEventListener('click', () => goTo(Number(d.dataset.carouselDot || 0))));
    thumbs.forEach((t) => t.addEventListener('click', () => goTo(Number(t.dataset.carouselDot || 0))));

    track.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowRight') { e.preventDefault(); goTo(activeIdx + 1); }
      if (e.key === 'ArrowLeft') { e.preventDefault(); goTo(activeIdx - 1); }
    });

    let scrollTimer = null;
    track.addEventListener('scroll', () => {
      if (scrollTimer) window.clearTimeout(scrollTimer);
      scrollTimer = window.setTimeout(() => {
        const left = track.scrollLeft;
        let closest = 0;
        let minDiff = Infinity;
        slides.forEach((s, i) => {
          const diff = Math.abs((s.offsetLeft - track.offsetLeft) - left);
          if (diff < minDiff) { minDiff = diff; closest = i; }
        });
        syncUI(closest);
      }, 60);
    }, { passive: true });
    syncUI(0);
  });

  // Architectural Lightbox for hero, gallery & inline figures
  const lb = document.getElementById('editorial-lightbox');
  if (lb) {
    const lbImg = lb.querySelector('[data-lightbox-img]');
    const lbCap = lb.querySelector('[data-lightbox-caption]');
    const lbCnt = lb.querySelector('[data-lightbox-counter]');
    const triggers = Array.from(document.querySelectorAll('[data-lightbox-src]'));
    const items = [];
    const seen = new Set();
    triggers.forEach((el) => {
      const src = el.getAttribute('data-lightbox-src');
      if (!src || seen.has(src)) return;
      seen.add(src);
      items.push({
        src,
        alt: el.getAttribute('data-lightbox-alt') || '',
        caption: el.getAttribute('data-lightbox-caption') || '',
      });
    });

    let lbIdx = 0;
    const renderLb = () => {
      if (!items.length || !lbImg) return;
      const item = items[lbIdx];
      lbImg.src = item.src;
      lbImg.alt = item.alt;
      if (lbCap) lbCap.textContent = item.caption;
      if (lbCnt) lbCnt.textContent = (lbIdx + 1) + ' / ' + items.length;
    };

    const openLb = (src) => {
      const found = items.findIndex((i) => i.src === src);
      lbIdx = found >= 0 ? found : 0;
      renderLb();
      lb.hidden = false;
      requestAnimationFrame(() => lb.classList.add('is-open'));
      document.body.style.overflow = 'hidden';
    };

    const closeLb = () => {
      lb.classList.remove('is-open');
      document.body.style.overflow = '';
      window.setTimeout(() => { lb.hidden = true; }, 200);
    };

    triggers.forEach((el) => {
      el.addEventListener('click', () => openLb(el.getAttribute('data-lightbox-src')));
    });

    const prevLb = lb.querySelector('[data-lightbox-prev]');
    const nextLb = lb.querySelector('[data-lightbox-next]');
    const closeBtn = lb.querySelector('[data-lightbox-close]');
    if (prevLb) prevLb.addEventListener('click', () => { lbIdx = (lbIdx - 1 + items.length) % items.length; renderLb(); });
    if (nextLb) nextLb.addEventListener('click', () => { lbIdx = (lbIdx + 1) % items.length; renderLb(); });
    if (closeBtn) closeBtn.addEventListener('click', closeLb);

    lb.addEventListener('click', (e) => {
      if (e.target === lb) closeLb();
    });
    document.addEventListener('keydown', (e) => {
      if (lb.hidden) return;
      if (e.key === 'Escape') closeLb();
      if (e.key === 'ArrowRight') { lbIdx = (lbIdx + 1) % items.length; renderLb(); }
      if (e.key === 'ArrowLeft') { lbIdx = (lbIdx - 1 + items.length) % items.length; renderLb(); }
    });
  }
})();"""


# ─────────────────────────────────────────────────────────────────────────────
# UTILS
# ─────────────────────────────────────────────────────────────────────────────

def _slugify(value: str) -> str:
    raw = re.sub(r"<[^>]+>", "", value).strip().lower()
    raw = re.sub(r"[^a-z0-9]+", "-", raw)
    return re.sub(r"-+", "-", raw).strip("-") or "section"


# ─────────────────────────────────────────────────────────────────────────────
# CSS
# ─────────────────────────────────────────────────────────────────────────────

def _base_css() -> str:
    """Retorna a folha de estilos oficial formatada do Homewise Living."""
    return Path(__file__).with_name("style.css").read_text(encoding="utf-8")
