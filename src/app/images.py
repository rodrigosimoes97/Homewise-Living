from __future__ import annotations

import random
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont


def _pexels_search_photos(
    api_key: str,
    query: str,
    orientation: str = "landscape",
    per_page: int = 8,
) -> list[dict]:
    """Busca lista de fotos no Pexels para uma query e orientação."""
    headers = {"Authorization": api_key}
    response = requests.get(
        "https://api.pexels.com/v1/search",
        headers=headers,
        params={"query": query, "orientation": orientation, "per_page": per_page},
        timeout=40,
    )
    response.raise_for_status()
    photos = response.json().get("photos", [])
    if not photos and orientation == "portrait":
        return _pexels_search_photos(api_key, query, "landscape", per_page=per_page)
    return photos


def _pexels_photo_url(api_key: str, query: str, orientation: str = "landscape") -> str:
    photos = _pexels_search_photos(api_key, query, orientation=orientation, per_page=5)
    if not photos:
        raise ValueError(f"No Pexels photos for query: {query}")
    return random.choice(photos)["src"]["large2x"]


def _download_and_save_jpeg(url: str, out_path: Path, max_dim: int = 1200, quality: int = 85) -> Path:
    jpeg_path = out_path.with_suffix(".jpeg")
    jpeg_path.parent.mkdir(parents=True, exist_ok=True)
    response = requests.get(url, stream=True, timeout=40)
    response.raise_for_status()
    img = Image.open(response.raw).convert("RGB")
    img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    img.save(jpeg_path, "JPEG", quality=quality, optimize=True)
    return jpeg_path


def fetch_hero_image(api_key: str, query: str, out_path: Path) -> Path:
    """
    Baixa a imagem hero do Pexels e salva como JPEG público.
    Retorna o Path real do arquivo salvo (sempre .jpeg).
    A extensão do out_path é ignorada — sempre salva como .jpeg.
    """
    url = _pexels_photo_url(api_key, query, "landscape")
    return _download_and_save_jpeg(url, out_path, max_dim=1200, quality=85)


def fetch_gallery_images(
    api_key: str,
    queries: list[str],
    docs_dir: Path,
    date_prefix: str,
    slug: str,
    count: int = 4,
) -> list[dict[str, str]]:
    """
    Baixa múltiplas imagens únicas do Pexels para o carrossel e seções internas do artigo.
    Salva em docs/assets/{date_prefix}_{slug}_gallery_{idx}.jpeg e retorna metadados relativos.
    """
    if not api_key or not queries or count <= 0:
        return []

    seen_ids: set[int] = set()
    gallery: list[dict[str, str]] = []
    search_pool = [q.strip() for q in queries if str(q or "").strip()]
    if not search_pool:
        return []

    # Garante cobertura mesmo se houver poucas queries
    idx = 0
    query_idx = 0
    attempts = 0
    max_attempts = max(len(search_pool) * 2, count + 2)

    while len(gallery) < count and attempts < max_attempts:
        query = search_pool[query_idx % len(search_pool)]
        query_idx += 1
        attempts += 1
        try:
            photos = _pexels_search_photos(api_key, query, orientation="landscape", per_page=10)
        except Exception:
            continue

        for photo in photos:
            photo_id = photo.get("id")
            if isinstance(photo_id, int) and photo_id in seen_ids:
                continue
            src_dict = photo.get("src") or {}
            img_url = src_dict.get("large2x") or src_dict.get("large")
            if not img_url:
                continue

            if isinstance(photo_id, int):
                seen_ids.add(photo_id)

            idx += 1
            rel_path = f"assets/{date_prefix}_{slug}_gallery_{idx}.jpeg"
            target_path = docs_dir / rel_path
            try:
                _download_and_save_jpeg(img_url, target_path, max_dim=1200, quality=84)
            except Exception:
                idx -= 1
                continue

            raw_alt = str(photo.get("alt") or "").strip()
            alt_text = raw_alt if raw_alt else f"{query.capitalize()} — interior living inspiration"
            photographer = str(photo.get("photographer") or "").strip()
            caption = raw_alt if raw_alt else query.capitalize()
            if photographer:
                caption = f"{caption} (Photo: {photographer})"

            gallery.append({
                "src": rel_path,
                "alt": alt_text,
                "caption": caption,
            })
            break

    return gallery


def _load_font(size: int, *, bold: bool = True) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Carrega fonte TTF legível em Windows e Ubuntu sem cair em fonte minúscula."""
    bold_candidates = [
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/georgiab.ttf",
        "arialbd.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "LiberationSans-Bold.ttf",
        "DejaVuSans-Bold.ttf",
    ]
    regular_candidates = [
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "arial.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "LiberationSans-Regular.ttf",
        "DejaVuSans.ttf",
    ]
    candidates = bold_candidates if bold else regular_candidates
    for path in candidates:
        try:
            if Path(path).exists() or not ("/" in path or "\\" in path):
                return ImageFont.truetype(path, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _wrap_text_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    max_width: int,
) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current_line: list[str] = []
    for word in words:
        candidate = " ".join(current_line + [word])
        if draw.textlength(candidate, font=font) <= max_width or not current_line:
            current_line.append(word)
        else:
            lines.append(" ".join(current_line))
            current_line = [word]
    if current_line:
        lines.append(" ".join(current_line))
    return lines


def _fit_headline_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_width: int,
    max_lines: int = 4,
    start_size: int = 72,
    min_size: int = 44,
) -> tuple[ImageFont.ImageFont | ImageFont.FreeTypeFont, list[str], int]:
    """Escolhe o maior tamanho de fonte que cabe confortavelmente dentro da área do card."""
    for size in range(start_size, min_size - 1, -4):
        font = _load_font(size, bold=True)
        lines = _wrap_text_lines(draw, text, font, max_width)
        if len(lines) <= max_lines:
            return font, lines, int(size * 1.22)
    font = _load_font(min_size, bold=True)
    lines = _wrap_text_lines(draw, text, font, max_width)[:max_lines]
    return font, lines, int(min_size * 1.22)


def _crop_vertical_2_3(img: Image.Image, crop_anchor: str = "center") -> Image.Image:
    """Recorta para proporção Pinterest 2:3 (1000×1500) com ancoragem variável."""
    target_ratio = 1000 / 1500
    w, h = img.size
    current_ratio = w / max(h, 1)

    if current_ratio > target_ratio:
        new_w = max(1, int(h * target_ratio))
        max_offset = max(0, w - new_w)
        if crop_anchor == "left":
            offset = int(max_offset * 0.15)
        elif crop_anchor == "right":
            offset = int(max_offset * 0.85)
        else:
            offset = max_offset // 2
        img = img.crop((offset, 0, offset + new_w, h))
    else:
        new_h = max(1, int(w / target_ratio))
        max_offset = max(0, h - new_h)
        offset = max_offset // 2
        img = img.crop((0, offset, w, offset + new_h))

    return img.resize((1000, 1500), Image.Resampling.LANCZOS)


def create_pinterest_image(
    api_key: str,
    query: str,
    title: str,
    out_path: Path,
    source_image_path: Path | None = None,
    *,
    pin_type: str = "",
    tag: str = "",
    site_brand: str = "HOMEWISE LIVING",
    crop_anchor: str = "",
) -> Path:
    """
    Cria imagem vertical otimizada para Pinterest 2:3 (1000×1500) com design Modern Organic Living.
    Salva no formato indicado por `out_path` (.jpeg/.jpg recomendado para feed RSS público, ou .png).
    """
    suffix = out_path.suffix.lower()
    target_path = out_path if suffix in {".jpeg", ".jpg", ".png"} else out_path.with_suffix(".png")
    target_path.parent.mkdir(parents=True, exist_ok=True)

    if source_image_path and source_image_path.exists():
        img = Image.open(source_image_path)
    else:
        jpeg_alt = source_image_path.with_suffix(".jpeg") if source_image_path else None
        if jpeg_alt and jpeg_alt.exists():
            img = Image.open(jpeg_alt)
        else:
            url = _pexels_photo_url(api_key, query, "portrait")
            img = Image.open(requests.get(url, stream=True, timeout=40).raw)

    img = img.convert("RGB")

    resolved_anchor = crop_anchor or {
        "educational": "center",
        "problem_solution": "left",
        "seo_search": "right",
    }.get(pin_type, "center")
    img = _crop_vertical_2_3(img, crop_anchor=resolved_anchor)

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay, "RGBA")

    # Paleta Modern Organic Living
    forest = (52, 72, 59, 255)      # #34483B
    ivory = (247, 245, 240, 246)    # #F7F5F0
    terracotta = (196, 154, 114, 255)  # #C49A72
    charcoal = (32, 36, 33, 255)    # #202421
    white = (255, 255, 255, 255)

    clean_tag = (tag or "HOME & LIVING").replace("-", " ").upper()
    badge_map = {
        "educational": f"STEP-BY-STEP GUIDE  ·  {clean_tag}",
        "problem_solution": f"SMART HOME FIX  ·  {clean_tag}",
        "seo_search": f"TOP IDEAS  ·  {clean_tag}",
    }
    badge_text = badge_map.get(pin_type, clean_tag)
    brand_text = (site_brand or "HOMEWISE LIVING").upper()

    font_badge = _load_font(26, bold=True)
    font_cta = _load_font(26, bold=True)

    layout = {
        "educational": "editorial_top",
        "problem_solution": "bold_center",
        "seo_search": "magazine_bottom",
    }.get(pin_type)
    if not layout:
        layout = random.choice(["editorial_top", "bold_center", "magazine_bottom"])

    if layout == "editorial_top":
        # Faixa editorial clara no topo + imagem limpa embaixo + barra de marca no rodapé
        draw.rectangle([0, 0, 1000, 480], fill=ivory)
        draw.rectangle([0, 0, 1000, 14], fill=forest)
        draw.rectangle([64, 474, 936, 480], fill=terracotta)

        # Pill de categoria
        pill_w = min(872, int(draw.textlength(badge_text, font=font_badge)) + 48)
        draw.rounded_rectangle([64, 52, 64 + pill_w, 102], radius=25, fill=forest)
        draw.text((88, 63), badge_text, font=font_badge, fill=white)

        font_head, lines, line_h = _fit_headline_lines(draw, title, max_width=872, max_lines=4, start_size=68)
        y = 130
        for line in lines:
            draw.text((64, y), line, font=font_head, fill=charcoal)
            y += line_h

        # Barra inferior discreta
        draw.rectangle([0, 1418, 1000, 1500], fill=(52, 72, 59, 236))
        draw.text((64, 1445), brand_text, font=font_cta, fill=white)
        cta_label = "SAVE & READ GUIDE"
        cta_w = int(draw.textlength(cta_label, font=font_cta))
        draw.text((936 - cta_w, 1445), cta_label, font=font_cta, fill=(233, 226, 214, 255))

    elif layout == "bold_center":
        # Escurecimento suave na foto + cartão central contrastante
        draw.rectangle([0, 0, 1000, 1500], fill=(20, 24, 22, 72))
        font_head, lines, line_h = _fit_headline_lines(draw, title, max_width=760, max_lines=4, start_size=66)
        block_h = len(lines) * line_h
        card_h = max(360, block_h + 210)
        top_y = (1500 - card_h) // 2
        bot_y = top_y + card_h

        draw.rounded_rectangle([58, top_y, 942, bot_y], radius=24, fill=ivory)
        draw.rounded_rectangle([74, top_y + 16, 926, bot_y - 16], radius=18, outline=forest, width=3)

        pill_w = min(780, int(draw.textlength(badge_text, font=font_badge)) + 44)
        pill_x = (1000 - pill_w) // 2
        draw.rounded_rectangle([pill_x, top_y + 44, pill_x + pill_w, top_y + 92], radius=24, fill=terracotta)
        draw.text((pill_x + 22, top_y + 54), badge_text, font=font_badge, fill=white)

        y = top_y + 124
        for line in lines:
            lw = int(draw.textlength(line, font=font_head))
            draw.text(((1000 - lw) // 2, y), line, font=font_head, fill=charcoal)
            y += line_h

        footer_label = f"SAVE THIS FIX  ·  {brand_text}"
        fw = int(draw.textlength(footer_label, font=font_cta))
        draw.text(((1000 - fw) // 2, bot_y - 66), footer_label, font=font_cta, fill=forest)

    else:
        # Gradiente escuro inferior estilo revista (deixa 55% superiores da foto limpos)
        for step_y in range(680, 1500, 4):
            progress = (step_y - 680) / (1500 - 680)
            alpha = int(min(230, (progress ** 1.25) * 235))
            draw.rectangle([0, step_y, 1000, step_y + 4], fill=(22, 29, 25, alpha))

        font_head, lines, line_h = _fit_headline_lines(draw, title, max_width=872, max_lines=4, start_size=70)
        total_text_h = len(lines) * line_h
        headline_top = max(860, 1340 - total_text_h)

        pill_w = min(872, int(draw.textlength(badge_text, font=font_badge)) + 44)
        draw.rounded_rectangle([64, headline_top - 72, 64 + pill_w, headline_top - 22], radius=25, fill=terracotta)
        draw.text((86, headline_top - 61), badge_text, font=font_badge, fill=white)

        y = headline_top
        for line in lines:
            draw.text((66, y + 3), line, font=font_head, fill=(0, 0, 0, 140))
            draw.text((64, y), line, font=font_head, fill=white)
            y += line_h

        draw.line([(64, 1396), (936, 1396)], fill=(196, 154, 114, 190), width=2)
        draw.text((64, 1422), brand_text, font=font_cta, fill=(233, 226, 214, 255))
        save_label = "PIN FOR LATER"
        sw = int(draw.textlength(save_label, font=font_cta))
        draw.text((936 - sw, 1422), save_label, font=font_cta, fill=white)

    composed = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    if target_path.suffix.lower() in {".jpeg", ".jpg"}:
        composed.save(target_path, "JPEG", quality=88, optimize=True)
    else:
        composed.save(target_path, "PNG")
    return target_path
