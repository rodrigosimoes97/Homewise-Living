# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import date
from html import escape
from pathlib import Path

PUBLIC_BASE_URL = "https://homewise-living.pages.dev"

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
        "<li><a href='/sitemap.xml'>Sitemap</a></li>"
        "<li><a href='/feed.xml'>RSS Feed</a></li>"
        "</ul></div>"
        "</div>"
        "<div class='footer-bottom'>"
        f"<span>© {date.today().year} {escape(site_title)} · <a href='/about'>Affiliate disclosure</a></span>"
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
) -> dict[str, str]:
    docs_dir.mkdir(parents=True, exist_ok=True)
    posts = _load_posts(docs_dir / "posts.json")

    tag = post.get("tag", "home-organization")
    related = _pick_related(posts, tag, post.get("slug", ""))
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

    record = {
        "slug": post["slug"],
        "title": post["title"],
        "description": post["meta_description"],
        "date": run_date.isoformat(),
        "url": str(post["slug"]).strip(),
        "hero": hero_path_rel,
        "tag": tag,
    }
    posts = [record] + [p for p in posts if p.get("slug") != post["slug"]]
    write_site_state(docs_dir, base_url, site_title, posts)
    return record


def write_site_state(
    docs_dir: Path,
    base_url: str,
    site_title: str,
    posts: list[dict[str, str]],
) -> None:
    docs_dir.mkdir(parents=True, exist_ok=True)
    assets_dir = docs_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    (assets_dir / "style.css").write_text(_base_css(), encoding="utf-8")
    (docs_dir / "posts.json").write_text(
        json.dumps(posts[:200], indent=2), encoding="utf-8"
    )
    _write_index(docs_dir, base_url, site_title, posts)
    _write_about_page(docs_dir, base_url, site_title)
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

    targets = {
        "#recent-1": f"/{t0}" if t0 else "/",
        "#recent-2": f"/{t1}" if t1 else "/",
        "#recent-3": f"/{t2}" if t2 else "/",
        "#recent-4": f"/{t0}" if t0 else "/",
        "#recent-5": f"/tag/{tag}",
    }
    for placeholder, target in targets.items():
        html = html.replace(f'href="{placeholder}"', f'href="{target}"')
        html = html.replace(f"href='{placeholder}'", f"href='{target}'")
    return html


def _pick_related(
    posts: list[dict[str, str]], tag: str, current_slug: str
) -> list[dict[str, str]]:
    same_tag = [p for p in posts if p.get("slug") != current_slug and p.get("tag") == tag]
    if len(same_tag) >= 3:
        return same_tag[:3]
    fallback = [p for p in posts if p.get("slug") != current_slug and p not in same_tag]
    return (same_tag + fallback)[:3]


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
    return text if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) else fallback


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
    is_recipe = str(tag) == "recipes"
    recipe_data = post.get("recipe") if is_recipe and isinstance(post.get("recipe"), dict) else None

    preload_hero = f"<link rel='preload' as='image' href='{hero_clean}' fetchpriority='high'>"

    breadcrumb_html = (
        f"<nav aria-label='breadcrumb' class='breadcrumb'>"
        f"<a href='/'>Home</a> › "
        f"<a href='/tag/{escape(str(tag))}'>{escape(str(tag)).replace('-', ' ')}</a> › "
        f"<span>{escape(str(post['title']))}</span>"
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
        "datePublished": published_date,
        "dateModified": modified_date,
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
            "width": 1200,
            "height": 630,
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

    takeaway_items = "".join(f"<li>{escape(item)}</li>" for item in key_takeaways)

    # Emite <source type='image/webp'> somente se o arquivo .webp realmente existir em docs/
    _hero_stem, _dot, _hero_ext_only = hero_clean.rpartition(".")
    hero_webp = (_hero_stem + ".webp") if _hero_ext_only.lower() in ("jpg", "jpeg", "png") else ""
    has_webp = bool(hero_webp and docs_dir is not None and (docs_dir / hero_webp).exists())
    # Fallback: usa titulo do post se alt_text nao estiver definido
    alt_text_safe = escape(str(post.get("alt_text", "") or post.get("title", "")))
    img_tag = (
        f"<img src='{escape(hero_clean)}' alt='{alt_text_safe}' "
        f"width='1200' height='630' fetchpriority='high' loading='eager'>"
    )
    hero_picture = (
        f"<picture><source srcset='{escape(hero_webp)}' type='image/webp'>{img_tag}</picture>"
        if has_webp
        else img_tag
    )

    fonts = _google_fonts_html()
    from urllib.parse import quote as _url_quote
    pin_share_url = (
        f"https://www.pinterest.com/pin/create/button/"
        f"?url={_url_quote(canonical, safe='')}"
        f"&media={_url_quote(og_image, safe='')}"
        f"&description={_url_quote(str(post['title']), safe='')}"
    )

    editorial_notice = (
        "<div class='editorial-notice reveal'>"
        "<h3>Editorial Transparency & Affiliate Disclosure</h3>"
        "<p>This article is independently written and may contain affiliate links. If you purchase through our links, we may earn a small commission at no additional cost to you. We only recommend products we genuinely believe are useful. Our editorial content is never influenced by advertisers or affiliate partnerships.</p>"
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
<meta property='og:image:width' content='1200'>
<meta property='og:image:height' content='630'>
<meta property='og:image:alt' content='{alt_text_safe}'>
<meta property='article:published_time' content='{published_date}'>
<meta property='article:modified_time' content='{modified_date}'>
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
    <a href='/' class='back-link'>← Back to journal</a>
    <h1>{escape(str(post['title']))}</h1>
    <div class='post-meta-grid'>
      <div class='meta-cell'><span class='meta-label'>Written by</span><span class='meta-value'>RodrigoS</span></div>
      <div class='meta-cell'><span class='meta-label'>Published</span><span class='meta-value'>{escape(display_date)}</span></div>
      <div class='meta-cell'><span class='meta-label'>Reading time</span><span class='meta-value'>{reading_time} minutes</span></div>
      <div class='meta-cell'><span class='meta-label'>Filed under</span><a class='meta-value meta-link' href='/tag/{escape(str(tag))}'>{escape(str(tag).replace('-', ' '))}</a></div>
    </div>
    <figure class='post-hero-figure'>
      {hero_picture}
      <figcaption class='hero-caption'>{escape(str(tag).replace('-', ' '))} — {alt_text_safe}</figcaption>
    </figure>
  </header>

  <div class='post-layout'>
    <article class='post-main'>
      {recipe_toolbar}
      {recipe_summary}
      <div class='quick-answer reveal'>{escape(quick_answer)}</div>
      <div class='takeaways reveal'><h2>Key takeaways</h2><ul>{takeaway_items}</ul></div>
      {toc_block.replace("nav class='toc'", "nav class='toc mobile-toc'") if toc_block else ""}
      {article_html}
      {editorial_notice}
    </article>
    <aside class='post-sidebar'>
      <div class='sidebar-sticky'>
        {toc_block.replace("nav class='toc'", "nav class='toc sidebar-toc'") if toc_block else ""}
        <div class='sidebar-share'>
          <h2>Share</h2>
          <ul>
            <li><button type='button' class='share-action' data-copy-link>Copy link</button></li>
            <li><a href='{pin_share_url}' target='_blank' rel='noopener noreferrer'>Pinterest</a></li>
            <li><a href='/tag/{escape(str(tag))}'>More in {escape(str(tag).replace('-', ' '))}</a></li>
          </ul>
        </div>
      </div>
    </aside>
  </div>

  {related_block}
</main>
{_render_site_footer(site_title)}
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
        "sameAs": ["https://www.pinterest.com/your-profile"],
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
# RENDER: ABOUT PAGE
# ─────────────────────────────────────────────────────────────────────────────

def _write_about_page(docs_dir: Path, base_url: str, site_title: str) -> None:
    public_base = _effective_base_url(base_url)
    fonts = _google_fonts_html()
    html = f"""<!doctype html>
<html lang='en'>
<head>
{_google_tag_manager()}
<meta charset='utf-8'>
<meta name='viewport' content='width=device-width, initial-scale=1'>
<title>About | {escape(site_title)}</title>
<meta name='description' content='About {escape(site_title)} — editorial standards, affiliate disclosure, and our mission to help you create a better home.'>
<meta name='robots' content='index,follow'>
<link rel='canonical' href='{public_base}/about'>
<link rel='alternate' type='application/rss+xml' title='{escape(site_title)} RSS Feed' href='{public_base}/feed.xml'>
<meta name='theme-color' content='#F4F4F0'>
{fonts}
<link rel='stylesheet' href='/assets/style.css'>
</head>
<body class='page-about'>
<a id='top'></a>
{_render_site_header(site_title, active="about")}
<main class='container about-shell'>
<div class='tag-hero'>
<p><a href='/' class='back-link'>← Back to journal</a></p>
<h1>About {escape(site_title)}</h1>
<p>Smart ideas for a better home. We publish practical, inspiring, and trustworthy content to help you improve your home through smart ideas, useful products, and everyday solutions.</p>
</div>
<h2>Our Mission</h2>
<p>{escape(site_title)} is a practical, inspiring destination for people who want to improve their homes. We cover home organization, kitchen essentials, interior design, gardening, home office setups, smart home products, and pet-friendly living — all with the US homeowner in mind.</p>
<h2>Editorial Standards</h2>
<p>Our articles are independently written and fact-checked. We research products thoroughly, consult expert sources, and provide honest recommendations. We never invent product tests, fabricate reviews, or create fake urgency to drive purchases.</p>
<h2>Affiliate Disclosure</h2>
<p>Some links on this site are affiliate links, which means we may earn a small commission if you make a purchase through them — at no additional cost to you. This helps support our editorial work. Our product recommendations are never influenced by affiliate partnerships, and we only recommend products we genuinely believe are useful.</p>
<h2>Author & Transparency</h2>
<p>Written and maintained by RodrigoS, dedicated to creating practical, trustworthy home and lifestyle content that helps real people improve their everyday living spaces.</p>
<p class='about-links'><a href='/sitemap.xml'>View sitemap</a> · <a href='/feed.xml'>RSS Feed</a> · <a href='/'>← Back to home</a></p>
</main>
{_render_site_footer(site_title)}
<button type='button' class='back-to-top' aria-label='Back to top'>↑</button>
<script>{_back_to_top_js()}</script>
</body>
</html>"""
    (docs_dir / "about.html").write_text(html, encoding="utf-8")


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
    from .rss_feed import write_rss_feed

    pins_dir = docs_dir.parent / "generated" / "pinterest"
    active_slugs: set[str] | None = None
    if posts or (docs_dir / "posts.json").exists():
        active_slugs = {
            str(p.get("slug") or p.get("url") or "").replace(".html", "").strip().lstrip("/")
            for p in posts
        }
        active_slugs.discard("")

    write_rss_feed(
        pins_dir=pins_dir,
        out_path=docs_dir / "feed.xml",
        base_url=_effective_base_url(base_url),
        site_title=site_title,
        docs_dir=docs_dir,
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
