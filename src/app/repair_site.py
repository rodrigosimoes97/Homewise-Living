from __future__ import annotations

import html as html_mod
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from . import site as site_mod


HREF_RE = re.compile(r"""href\s*=\s*(['"])([^'"]+)\1""", re.IGNORECASE)


def _load_posts(posts_path: Path) -> list[dict[str, Any]]:
    if not posts_path.exists():
        return []
    try:
        data = json.loads(posts_path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def _existing_html_set(docs_dir: Path) -> set[str]:
    return {p.name for p in docs_dir.glob("*.html")}


def _rewrite_broken_local_html_links(file_path: Path, existing: set[str]) -> bool:
    """
    Replace href="missing.html" (local) with href="index.html".
    Only touches links that look like local *.html (no http, no mailto, no anchors).
    Returns True if file changed.
    """
    text = file_path.read_text(encoding="utf-8", errors="ignore")
    original = text

    def repl(m: re.Match[str]) -> str:
        quote = m.group(1)
        href = m.group(2).strip()

        if href.startswith(("http://", "https://", "mailto:", "tel:")):
            return m.group(0)
        if href.startswith("#"):
            return m.group(0)

        href_clean = href.split("#", 1)[0].split("?", 1)[0].strip()
        if not href_clean.lower().endswith(".html"):
            return m.group(0)

        # handle ../ for tag pages
        candidate = href_clean
        if candidate.startswith("../"):
            candidate_name = candidate.replace("../", "", 1)
            if candidate_name not in existing:
                return f"href={quote}../index.html{quote}"
            return m.group(0)

        # normal local html
        if candidate not in existing:
            return f"href={quote}index.html{quote}"
        return m.group(0)

    text = HREF_RE.sub(repl, text)

    if text != original:
        file_path.write_text(text, encoding="utf-8")
        return True
    return False


def _normalize_post_canonicals(file_path: Path) -> bool:
    """
    Normaliza canonical, og:url e Schema.org para URLs públicas sem .html,
    garantindo que cada página importante aponte para sua própria URL definitiva.
    """
    if file_path.name in ("index.html", "about.html", "privacy-policy.html", "terms.html", "contact.html", "404.html"):
        return False
    content = file_path.read_text(encoding="utf-8", errors="ignore")
    original = content


    # 1. Canonical: <link rel='canonical' href='https://homewise-living.pages.dev/slug.html'> -> .../slug
    content = re.sub(
        r"(<link\s+rel=['\"]canonical['\"]\s+href=['\"]https://homewise-living\.pages\.dev/[^'\"]+?)\.html(['\"])",
        r"\1\2",
        content,
    )
    # 2. og:url: <meta property='og:url' content='https://homewise-living.pages.dev/slug.html'> -> .../slug
    content = re.sub(
        r"(<meta\s+property=['\"]og:url['\"]\s+content=['\"]https://homewise-living\.pages\.dev/[^'\"]+?)\.html(['\"])",
        r"\1\2",
        content,
    )
    # 3. mainEntityOfPage no JSON-LD schema
    content = re.sub(
        r"(\"mainEntityOfPage\":\s*\"https://homewise-living\.pages\.dev/[^\"]+?)\.html(\")",
        r"\1\2",
        content,
    )
    # 4. BreadcrumbList schema item
    content = re.sub(
        r"(\"item\":\s*\"https://homewise-living\.pages\.dev/[^\"]+?)\.html(\")",
        r"\1\2",
        content,
    )
    # 5. Author url no JSON-LD
    content = re.sub(
        r"(\"url\":\s*\"https://homewise-living\.pages\.dev/about)\.html(\")",
        r"\1\2",
        content,
    )

    if content != original:
        file_path.write_text(content, encoding="utf-8")
        return True
    return False


def _extract_post_body_and_meta(html_text: str) -> tuple[str, str, list[dict[str, str]], str]:
    """Extrai corpo do artigo, alt_text, FAQs e dateModified de um HTML já publicado."""
    alt_match = re.search(
        r"<meta\s+property=['\"]og:image:alt['\"]\s+content=(['\"])(.*?)\1",
        html_text,
        re.IGNORECASE,
    )
    alt_text = html_mod.unescape(alt_match.group(2)).strip() if alt_match else ""

    mod_match = re.search(
        r"<meta\s+property=['\"]article:modified_time['\"]\s+content=(['\"])(.*?)\1",
        html_text,
        re.IGNORECASE,
    )
    date_modified = mod_match.group(2).strip() if mod_match else ""

    faq_items: list[dict[str, str]] = []
    for raw_ld in re.findall(
        r"<script\s+type=['\"]application/ld\+json['\"]>(.*?)</script>",
        html_text,
        re.IGNORECASE | re.DOTALL,
    ):
        try:
            payload = json.loads(raw_ld)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict) and payload.get("@type") == "FAQPage":
            for entry in payload.get("mainEntity", []):
                if not isinstance(entry, dict):
                    continue
                q = str(entry.get("name") or "").strip()
                ans = entry.get("acceptedAnswer") or {}
                a = str(ans.get("text") or "").strip() if isinstance(ans, dict) else ""
                if q and a:
                    faq_items.append({"question": q, "answer": a})
            break

    body_html = ""
    marker_match = re.search(
        r"<!--\s*ARTICLE_BODY_START\s*-->(.*?)<!--\s*ARTICLE_BODY_END\s*-->",
        html_text,
        re.IGNORECASE | re.DOTALL,
    )
    if marker_match:
        body_html = marker_match.group(1).strip()
    else:
        main_match = re.search(
            r"<article\s+class=['\"]post-main['\"]>(.*?)</article>",
            html_text,
            re.IGNORECASE | re.DOTALL,
        )
        if main_match:
            inner = main_match.group(1)
            start_idx = 0
            toc_end = re.search(r"<nav\s+class=['\"]toc(?:\s+mobile-toc)?['\"]>.*?</nav>", inner, re.IGNORECASE | re.DOTALL)
            if toc_end:
                start_idx = toc_end.end()
            else:
                tk_end = re.search(r"<div\s+class=['\"]takeaways[^'\"]*['\"]>.*?</div>", inner, re.IGNORECASE | re.DOTALL)
                if tk_end:
                    start_idx = tk_end.end()
            notice_match = re.search(r"<div\s+class=['\"]editorial-notice[^'\"]*['\"]>", inner[start_idx:], re.IGNORECASE)
            end_idx = start_idx + notice_match.start() if notice_match else len(inner)
            body_html = inner[start_idx:end_idx].strip()

    # Remove blocos de mídia auto-injetados para manter re-renderização 100% idempotente
    body_html = re.sub(
        r"<!--\s*AUTO_MEDIA_START\s*-->.*?<!--\s*AUTO_MEDIA_END\s*-->",
        "",
        body_html,
        flags=re.IGNORECASE | re.DOTALL,
    ).strip()

    return body_html, alt_text, faq_items, date_modified


def _rerender_existing_posts(
    docs_dir: Path,
    base_url: str,
    site_title: str,
    posts: list[dict[str, Any]],
) -> int:
    """Atualiza o template visual de todos os posts existentes preservando conteúdo e SEO."""
    updated = 0
    for post_meta in posts:
        slug = str(post_meta.get("slug") or "").strip()
        if not slug:
            continue
        html_file = docs_dir / f"{slug}.html"
        if not html_file.exists():
            continue

        raw_html = html_file.read_text(encoding="utf-8", errors="ignore")
        body_html, alt_text, faq_items, date_modified = _extract_post_body_and_meta(raw_html)
        if not body_html:
            continue

        tag = str(post_meta.get("tag") or "home-organization").strip()
        hero_rel = str(post_meta.get("hero") or "").strip()
        pub_str = str(post_meta.get("date") or "").strip()
        try:
            run_date = date.fromisoformat(pub_str)
        except ValueError:
            run_date = date.today()

        article_html, toc_items = site_mod._inject_h2_ids_and_collect_toc(
            site_mod._normalize_article_headings(body_html)
        )
        related = site_mod._pick_related(posts, tag, slug, limit=8)
        same_tag_more = site_mod._pick_more_in_tag(posts, tag, slug, 2)
        next_post = site_mod._pick_next_post(posts, tag, slug)

        post_obj: dict[str, object] = {
            "slug": slug,
            "title": post_meta.get("title", ""),
            "meta_description": post_meta.get("description", ""),
            "tag": tag,
            "date": pub_str,
            "datePublished": pub_str,
            "dateModified": date_modified or pub_str,
            "alt_text": alt_text or post_meta.get("title", ""),
            "faq": faq_items,
            "gallery": post_meta.get("gallery", []),
        }

        rendered = site_mod._render_post_html(
            base_url=base_url,
            site_title=site_title,
            post=post_obj,
            hero_path_rel=hero_rel,
            article_html=article_html,
            toc_items=toc_items,
            run_date=run_date,
            related=related,
            same_tag_more=same_tag_more,
            next_post=next_post,
            docs_dir=docs_dir,
        )
        if rendered != raw_html:
            html_file.write_text(rendered, encoding="utf-8")
            updated += 1
    return updated


def _rebuild_vertical_pins(
    docs_dir: Path,
    pins_dir: Path,
    posts: list[dict[str, Any]],
    base_url: str,
    site_title: str,
) -> int:
    """Regenera imagens verticais 2:3 (1000×1500 JPEG) em docs/assets/pins/ e atualiza CSVs/JSONs."""
    import csv
    from urllib.parse import parse_qs, urlparse
    from .images import create_pinterest_image
    from .pinterest_seo import build_overlay_copy, ensure_click_save_cta, extract_core_topic_phrase

    if not pins_dir.exists():
        return 0

    post_by_slug = {str(p.get("slug") or "").strip(): p for p in posts if p.get("slug")}
    public_base = site_mod._effective_base_url(base_url)
    rebuilt = 0

    for csv_path in sorted(pins_dir.glob("*_pins.csv")):
        date_prefix = csv_path.name.replace("_pins.csv", "")
        with csv_path.open("r", newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        if not rows:
            continue

        updated_rows: list[dict[str, str]] = []
        for idx, row in enumerate(rows):
            link = (row.get("Link") or "").strip()
            parsed = urlparse(link)
            slug = parsed.path.strip("/").replace(".html", "")
            qs = parse_qs(parsed.query)
            utm_content = (qs.get("utm_content") or [""])[0]
            pin_type = {
                "pin_educational": "educational",
                "pin_problem_solution": "problem_solution",
                "pin_seo_search": "seo_search",
            }.get(utm_content, f"pin_{idx + 1}")
            intent = {
                "educational": "guide",
                "problem_solution": "mistakes",
                "seo_search": "list",
            }.get(pin_type, "guide")

            post_meta = post_by_slug.get(slug, {})
            tag = str(post_meta.get("tag") or "home-organization")
            article_title = str(post_meta.get("title") or row.get("Title") or slug.replace("-", " "))
            html_path = docs_dir / f"{slug}.html"
            article_html = html_path.read_text(encoding="utf-8", errors="replace") if html_path.exists() else ""

            hero_rel = str(post_meta.get("hero") or "").lstrip("/")
            hero_path = (docs_dir / hero_rel) if hero_rel else None

            gallery_paths: list[Path] = []
            for g in post_meta.get("gallery", []) or []:
                if isinstance(g, dict) and g.get("src"):
                    gp = docs_dir / str(g["src"]).lstrip("/")
                    if gp.exists():
                        gallery_paths.append(gp)

            portrait_dir = pins_dir / "sources"
            portrait_paths = sorted(portrait_dir.glob(f"{date_prefix}_{slug}_pin_src_*.jpeg")) if portrait_dir.exists() else []
            source_pool = portrait_paths + ([hero_path] if hero_path and hero_path.exists() else []) + gallery_paths
            collage_pool = portrait_paths + gallery_paths + ([hero_path] if hero_path and hero_path.exists() else [])

            pin_title = (row.get("Title") or slug.replace("-", " ")).strip()
            clean_pk = extract_core_topic_phrase(article_title, pin_title)
            row["Description"] = ensure_click_save_cta(
                row.get("Description") or "",
                intent=intent,
                primary_keyword=clean_pk,
            )

            if source_pool:
                source_img = source_pool[idx % len(source_pool)]
                secondary_imgs = [p for p in collage_pool if p != source_img]
                overlay = build_overlay_copy(
                    pin_title=pin_title,
                    article_title=article_title,
                    pin_type=pin_type,
                    primary_keyword=clean_pk,
                    html=article_html,
                )
                pin_rel = f"assets/pins/{date_prefix}_{slug}_{pin_type}.jpeg"
                pin_abs = docs_dir / pin_rel
                create_pinterest_image(
                    api_key="",
                    query=slug.replace("-", " "),
                    title=pin_title,
                    out_path=pin_abs,
                    source_image_path=source_img,
                    pin_type=pin_type,
                    tag=tag,
                    site_brand=site_title,
                    secondary_image_paths=secondary_imgs,
                    overlay_headline=overlay["overlay_headline"],
                    overlay_subtitle=overlay["overlay_subtitle"],
                    cta_text=overlay["cta_text"],
                    preview_bullets=overlay["preview_bullets"],
                )
                row["Media URL"] = f"{public_base}/{pin_rel}"
                rebuilt += 1

            # Remove resíduos antigos de keywords ("overcomplicating ...")
            kws = [
                k.strip()
                for k in (row.get("Keywords") or "").split(",")
                if k.strip() and "overcomplicating" not in k.lower()
            ]
            row["Keywords"] = ", ".join(kws)
            updated_rows.append(row)

        fieldnames = [
            "Title", "Media URL", "Pinterest board", "Thumbnail",
            "Description", "Link", "Publish date", "Keywords",
        ]
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            handle.write(",".join(fieldnames) + "\r\n")
            writer = csv.DictWriter(handle, fieldnames=fieldnames, quoting=csv.QUOTE_NONNUMERIC)
            writer.writerows(updated_rows)

        json_path = csv_path.with_suffix(".json")
        json_path.write_text(json.dumps(updated_rows, indent=2, ensure_ascii=False), encoding="utf-8")

    return rebuilt


def main() -> None:
    docs_dir = Path("docs")
    posts_path = docs_dir / "posts.json"
    posts = _load_posts(posts_path)

    existing = _existing_html_set(docs_dir)

    # 1) Drop posts.json entries whose html file doesn't exist
    filtered = []
    for p in posts:
        slug = (p.get("slug") or "").strip()
        raw_url = (p.get("url") or slug).strip()
        html_name = f"{slug}.html" if slug else (raw_url if raw_url.endswith(".html") else f"{raw_url}.html")
        if not html_name:
            continue
        if html_name in existing:
            # Padroniza url no registro sem .html
            p["url"] = slug or html_name.replace(".html", "")
            filtered.append(p)

    if filtered != posts:
        posts_path.write_text(json.dumps(filtered[:200], indent=2), encoding="utf-8")

    # 2) Rewrite broken local links inside all docs/*.html and normalize canonicals
    changed_files = 0
    canonical_fixed = 0
    for html_file in docs_dir.glob("*.html"):
        if _rewrite_broken_local_html_links(html_file, existing):
            changed_files += 1
        if _normalize_post_canonicals(html_file):
            canonical_fixed += 1

    # 3) Also fix tag pages links (../missing.html)
    tag_dir = docs_dir / "tag"
    if tag_dir.exists():
        for html_file in tag_dir.glob("*.html"):
            if _rewrite_broken_local_html_links(html_file, existing):
                changed_files += 1

    # 4) Rebuild index/tag/sitemap/robots from cleaned posts.json
    base_url = (Path(".") / ".base_url.tmp").read_text().strip() if (Path(".") / ".base_url.tmp").exists() else ""
    # Prefer env if running in Actions, fallback to canonical Cloudflare Pages URL
    import os
    import sys
    base_url = (os.getenv("BASE_URL") or base_url or "https://homewise-living.pages.dev").strip().rstrip("/")
    site_title = (os.getenv("SITE_TITLE") or "Homewise Living").strip()
    contact_email = (os.getenv("CONTACT_EMAIL") or site_mod.DEFAULT_CONTACT_EMAIL).strip()

    # Opcional: --fetch-gallery baixa imagens extras do Pexels para posts antigos sem galeria
    if "--fetch-gallery" in sys.argv:
        pexels_key = os.getenv("PEXELS_API_KEY", "").strip()
        if pexels_key:
            from .images import fetch_gallery_images
            changed_posts = False
            for p in filtered:
                slug = str(p.get("slug") or "").strip()
                if not slug or p.get("gallery"):
                    continue
                pub_str = str(p.get("date") or date.today().isoformat()).strip()
                title = str(p.get("title") or slug.replace("-", " "))
                tag_str = str(p.get("tag") or "home").replace("-", " ")
                queries = [title, f"{tag_str} interior design", f"modern {tag_str} room detail"]
                gal = fetch_gallery_images(pexels_key, queries, docs_dir, pub_str, slug, count=4)
                if gal:
                    p["gallery"] = gal
                    changed_posts = True
            if changed_posts:
                posts_path.write_text(json.dumps(filtered[:200], indent=2), encoding="utf-8")

    rebuilt_pins = 0
    if "--rebuild-pins" in sys.argv:
        rebuilt_pins = _rebuild_vertical_pins(
            docs_dir=docs_dir,
            pins_dir=Path("generated") / "pinterest",
            posts=filtered,
            base_url=base_url,
            site_title=site_title,
        )

    # write_site_state regenerates index/about/legal/contact/tag/sitemap/robots/feed
    site_mod.write_site_state(docs_dir, base_url, site_title, filtered, contact_email=contact_email)
    posts_rerendered = _rerender_existing_posts(docs_dir, base_url, site_title, filtered)

    print(
        f"repair_site: posts kept={len(filtered)} html_changed={changed_files} "
        f"canonical_fixed={canonical_fixed} posts_rerendered={posts_rerendered} pins_rebuilt={rebuilt_pins}"
    )


if __name__ == "__main__":
    main()
