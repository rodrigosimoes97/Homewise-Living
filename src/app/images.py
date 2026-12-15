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


def fetch_pin_portrait_images(
    api_key: str,
    queries: list[str],
    out_dir: Path,
    date_prefix: str,
    slug: str,
    count: int = 3,
) -> list[Path]:
    """
    Baixa fotos verticais (orientation="portrait") do Pexels para compor os Pins 2:3
    com enquadramento nativo, evitando cortes extremos de imagens horizontais.
    """
    if not api_key or not queries or count <= 0:
        return []

    out_dir.mkdir(parents=True, exist_ok=True)
    seen_ids: set[int] = set()
    saved_paths: list[Path] = []
    search_pool = [q.strip() for q in queries if str(q or "").strip()]
    if not search_pool:
        return []

    idx = 0
    query_idx = 0
    attempts = 0
    max_attempts = max(len(search_pool) * 2, count + 2)

    while len(saved_paths) < count and attempts < max_attempts:
        query = search_pool[query_idx % len(search_pool)]
        query_idx += 1
        attempts += 1
        try:
            photos = _pexels_search_photos(api_key, query, orientation="portrait", per_page=10)
        except Exception:
            continue

        # Prioriza fotos realmente verticais (height >= width)
        portrait_first = sorted(
            photos,
            key=lambda p: (int(p.get("height") or 0) >= int(p.get("width") or 1), int(p.get("height") or 0)),
            reverse=True,
        )
        for photo in portrait_first:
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
            target_path = out_dir / f"{date_prefix}_{slug}_pin_src_{idx}.jpeg"
            try:
                _download_and_save_jpeg(img_url, target_path, max_dim=1600, quality=86)
            except Exception:
                idx -= 1
                continue

            saved_paths.append(target_path)
            break

    return saved_paths


def _load_font(
    size: int,
    *,
    bold: bool = True,
    serif: bool = False,
) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Carrega fonte TTF legível em Windows e Ubuntu sem cair em fonte minúscula."""
    serif_bold = [
        "C:/Windows/Fonts/georgiab.ttf",
        "georgiab.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSerif-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "LiberationSerif-Bold.ttf",
        "DejaVuSerif-Bold.ttf",
    ]
    bold_candidates = [
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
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
    if serif and bold:
        candidates = serif_bold + bold_candidates
    elif bold:
        candidates = bold_candidates
    else:
        candidates = regular_candidates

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
    max_lines: int = 3,
    start_size: int = 70,
    min_size: int = 44,
    *,
    serif: bool = True,
) -> tuple[ImageFont.ImageFont | ImageFont.FreeTypeFont, list[str], int]:
    """Escolhe o maior tamanho de fonte que cabe confortavelmente dentro da área do card."""
    for size in range(start_size, min_size - 1, -4):
        font = _load_font(size, bold=True, serif=serif)
        lines = _wrap_text_lines(draw, text, font, max_width)
        if len(lines) <= max_lines:
            return font, lines, int(size * 1.18)
    font = _load_font(min_size, bold=True, serif=serif)
    lines = _wrap_text_lines(draw, text, font, max_width)[:max_lines]
    return font, lines, int(min_size * 1.18)


def _cover_crop(
    img: Image.Image,
    target_w: int,
    target_h: int,
    crop_anchor: str = "center",
) -> Image.Image:
    """Redimensiona e recorta imagem mantendo proporção alvo sem cortar bordas extremas."""
    target_ratio = target_w / max(target_h, 1)
    w, h = img.size
    current_ratio = w / max(h, 1)

    if current_ratio > target_ratio:
        new_w = max(1, int(h * target_ratio))
        max_offset = max(0, w - new_w)
        if crop_anchor == "left":
            offset = int(max_offset * 0.30)
        elif crop_anchor == "right":
            offset = int(max_offset * 0.70)
        else:
            offset = max_offset // 2
        img = img.crop((offset, 0, offset + new_w, h))
    else:
        new_h = max(1, int(w / target_ratio))
        max_offset = max(0, h - new_h)
        offset = max_offset // 2
        img = img.crop((0, offset, w, offset + new_h))

    return img.resize((target_w, target_h), Image.Resampling.LANCZOS)


def _crop_vertical_2_3(img: Image.Image, crop_anchor: str = "center") -> Image.Image:
    """Recorta para proporção Pinterest 2:3 (1000×1500) com ancoragem equilibrada."""
    return _cover_crop(img, 1000, 1500, crop_anchor=crop_anchor)


def _open_image_safe(
    api_key: str,
    query: str,
    source_image_path: Path | None,
) -> Image.Image:
    if source_image_path and source_image_path.exists():
        return Image.open(source_image_path).convert("RGB")
    jpeg_alt = source_image_path.with_suffix(".jpeg") if source_image_path else None
    if jpeg_alt and jpeg_alt.exists():
        return Image.open(jpeg_alt).convert("RGB")
    url = _pexels_photo_url(api_key, query, "portrait")
    return Image.open(requests.get(url, stream=True, timeout=40).raw).convert("RGB")


def _draw_cta_pill(
    draw: ImageDraw.ImageDraw,
    text: str,
    center_x: int,
    top_y: int,
    fill: tuple[int, int, int, int],
    text_color: tuple[int, int, int, int],
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    min_w: int = 320,
    height: int = 58,
) -> tuple[int, int, int, int]:
    """Desenha um botão pill de alta visibilidade com seta vetorial limpa focado em Outbound Click."""
    clean_cta = (text or "READ FULL GUIDE").strip().upper()
    clean_cta = clean_cta.removesuffix("->").removesuffix("→").strip()
    tw = int(draw.textlength(clean_cta, font=font))
    arrow_gap = 14
    arrow_w = 18
    total_inner_w = tw + arrow_gap + arrow_w
    btn_w = min(872, max(min_w, total_inner_w + 72))
    x0 = center_x - btn_w // 2
    x1 = x0 + btn_w
    y1 = top_y + height
    draw.rounded_rectangle([x0, top_y, x1, y1], radius=height // 2, fill=fill)

    text_x = center_x - total_inner_w // 2
    text_y = top_y + (height - 26) // 2 - 2
    draw.text((text_x, text_y), clean_cta, font=font, fill=text_color)

    # Seta vetorial limpa (->) alinhada ao centro vertical do botão
    cy = top_y + height // 2
    ax0 = text_x + tw + arrow_gap
    ax1 = ax0 + arrow_w
    draw.line([(ax0, cy), (ax1, cy)], fill=text_color, width=3)
    draw.line([(ax1 - 7, cy - 6), (ax1, cy)], fill=text_color, width=3)
    draw.line([(ax1 - 7, cy + 6), (ax1, cy)], fill=text_color, width=3)
    return (x0, top_y, x1, y1)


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
    secondary_image_paths: list[Path] | None = None,
    overlay_headline: str = "",
    overlay_subtitle: str = "",
    cta_text: str = "",
    preview_bullets: list[str] | None = None,
) -> Path:
    """
    Cria imagem vertical otimizada para Pinterest 2:3 (1000×1500) com design Modern Organic Living,
    focado em clareza mobile, curiosidade, Saves e Outbound Clicks.
    """
    suffix = out_path.suffix.lower()
    target_path = out_path if suffix in {".jpeg", ".jpg", ".png"} else out_path.with_suffix(".png")
    target_path.parent.mkdir(parents=True, exist_ok=True)

    primary_img = _open_image_safe(api_key, query, source_image_path)
    resolved_anchor = crop_anchor or {
        "educational": "center",
        "problem_solution": "left",
        "seo_search": "right",
    }.get(pin_type, "center")

    # Paleta Modern Organic Living
    forest = (42, 64, 51, 255)          # #2A4033
    forest_soft = (42, 64, 51, 238)
    ivory = (248, 245, 239, 252)        # #F8F5EF
    ivory_card = (250, 248, 243, 245)
    terracotta = (188, 128, 82, 255)    # #BC8052 (maior contraste)
    charcoal = (28, 32, 29, 255)        # #1C201D
    slate_muted = (76, 86, 79, 255)     # #4C564F
    white = (255, 255, 255, 255)
    warm_cream = (238, 231, 219, 255)

    clean_tag = (tag or "HOME & LIVING").replace("-", " ").upper()
    badge_map = {
        "educational": f"STEP-BY-STEP GUIDE  ·  {clean_tag}",
        "problem_solution": f"SMART HOME FIX  ·  {clean_tag}",
        "seo_search": f"CURATED IDEAS  ·  {clean_tag}",
    }
    badge_text = badge_map.get(pin_type, clean_tag)
    brand_text = (site_brand or "HOMEWISE LIVING").upper()

    display_headline = " ".join((overlay_headline or title).split())
    display_subtitle = " ".join((overlay_subtitle or "").split())
    display_cta = (cta_text or {
        "educational": "READ FULL GUIDE ->",
        "problem_solution": "SEE THE FIXES ->",
        "seo_search": "VIEW ALL IDEAS ->",
    }.get(pin_type, "READ FULL GUIDE ->")).upper()
    bullets = [b.strip() for b in (preview_bullets or []) if str(b).strip()][:3]

    font_badge = _load_font(23, bold=True)
    font_sub = _load_font(27, bold=False)
    font_bullet = _load_font(25, bold=True)
    font_cta = _load_font(25, bold=True)
    font_brand = _load_font(22, bold=True)

    layout = {
        "educational": "editorial_split",
        "problem_solution": "clean_top_card",
        "seo_search": "collage_or_magazine",
    }.get(pin_type)
    if not layout:
        layout = "editorial_split"

    # Carrega fotos secundárias válidas (para colagem multi-foto no seo_search)
    extra_imgs: list[Image.Image] = []
    if layout == "collage_or_magazine" and secondary_image_paths:
        for sp in secondary_image_paths:
            if sp and sp.exists() and sp != source_image_path:
                try:
                    extra_imgs.append(Image.open(sp).convert("RGB"))
                except Exception:
                    continue
            if len(extra_imgs) >= 2:
                break

    if layout == "editorial_split":
        # Primeiro cria canvas e mede dinamicamente a altura do cabeçalho (zero espaço morto!)
        tmp_overlay = Image.new("RGBA", (1000, 1500), (0, 0, 0, 0))
        tmp_draw = ImageDraw.Draw(tmp_overlay, "RGBA")

        font_head, lines, line_h = _fit_headline_lines(
            tmp_draw, display_headline, max_width=872, max_lines=3, start_size=66, min_size=44, serif=True
        )
        sub_lines = _wrap_text_lines(tmp_draw, display_subtitle, font_sub, 872)[:2] if display_subtitle else []

        # Calcula altura exata do bloco editorial superior
        header_h = 120 + (len(lines) * line_h)
        if sub_lines:
            header_h += 14 + (len(sub_lines) * 34)
        if bullets:
            header_h += 18 + (len(bullets[:2]) * 34)
        header_h = min(560, max(310, header_h + 36))

        # Posiciona foto limpa abaixo do cabeçalho até a barra inferior (sem cortar a parte nobre)
        footer_h = 84
        photo_h = 1500 - header_h - footer_h
        photo_crop = _cover_crop(primary_img, 1000, photo_h, crop_anchor=resolved_anchor)

        canvas = Image.new("RGBA", (1000, 1500), ivory)
        canvas.paste(photo_crop.convert("RGBA"), (0, header_h))

        overlay = Image.new("RGBA", (1000, 1500), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay, "RGBA")

        # Faixa editorial superior compacta
        draw.rectangle([0, 0, 1000, header_h], fill=ivory)
        draw.rectangle([0, 0, 1000, 12], fill=forest)
        draw.rectangle([0, header_h - 5, 1000, header_h], fill=terracotta)

        pill_w = min(872, int(draw.textlength(badge_text, font=font_badge)) + 44)
        draw.rounded_rectangle([64, 42, 64 + pill_w, 86], radius=22, fill=forest)
        draw.text((86, 51), badge_text, font=font_badge, fill=white)

        y = 108
        for line in lines:
            draw.text((64, y), line, font=font_head, fill=charcoal)
            y += line_h

        if sub_lines:
            y += 10
            for sline in sub_lines:
                draw.text((64, y), sline, font=font_sub, fill=slate_muted)
                y += 34

        if bullets:
            y += 12
            for b in bullets[:2]:
                draw.text((64, y), f"+ {b}", font=font_bullet, fill=forest)
                y += 34

        # Botão CTA flutuante no rodapé da foto + barra de marca discreta
        _draw_cta_pill(
            draw,
            display_cta,
            center_x=500,
            top_y=1500 - footer_h - 80,
            fill=terracotta,
            text_color=white,
            font=font_cta,
            min_w=360,
            height=58,
        )

        draw.rectangle([0, 1500 - footer_h, 1000, 1500], fill=forest_soft)
        draw.text((64, 1500 - footer_h + 29), brand_text, font=font_brand, fill=warm_cream)
        save_cue = "SAVE FOR LATER"
        sw = int(draw.textlength(save_cue, font=font_brand))
        draw.text((936 - sw, 1500 - footer_h + 29), save_cue, font=font_brand, fill=white)

        composed = Image.alpha_composite(canvas, overlay).convert("RGB")

    elif layout == "clean_top_card":
        # 56% superiores da foto totalmente limpos; cartão ancorado no terço inferior
        base_photo = _crop_vertical_2_3(primary_img, crop_anchor=resolved_anchor).convert("RGBA")
        overlay = Image.new("RGBA", (1000, 1500), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay, "RGBA")

        # Gradiente sutil apenas na metade inferior para integrar o card
        for step_y in range(740, 1500, 4):
            progress = (step_y - 740) / (1500 - 740)
            alpha = int(min(170, (progress ** 1.4) * 175))
            draw.rectangle([0, step_y, 1000, step_y + 4], fill=(22, 28, 24, alpha))

        # Pill discreta no topo esquerdo sobre leve sombra
        pill_w = min(840, int(draw.textlength(badge_text, font=font_badge)) + 44)
        draw.rounded_rectangle([48, 44, 48 + pill_w, 90], radius=23, fill=(32, 42, 36, 215))
        draw.text((70, 54), badge_text, font=font_badge, fill=white)

        font_head, lines, line_h = _fit_headline_lines(
            draw, display_headline, max_width=800, max_lines=3, start_size=62, min_size=42, serif=True
        )
        sub_lines = _wrap_text_lines(draw, display_subtitle, font_sub, 800)[:2] if display_subtitle else []

        card_inner_h = 54 + (len(lines) * line_h) + (len(sub_lines) * 34) + 128
        if sub_lines:
            card_inner_h += 14
        card_h = min(560, max(340, card_inner_h))
        bot_y = 1446
        top_y = bot_y - card_h

        draw.rounded_rectangle([48, top_y, 952, bot_y], radius=26, fill=ivory_card)
        draw.rounded_rectangle([62, top_y + 14, 938, bot_y - 14], radius=20, outline=forest, width=2)

        y = top_y + 42
        for line in lines:
            lw = int(draw.textlength(line, font=font_head))
            draw.text(((1000 - lw) // 2, y), line, font=font_head, fill=charcoal)
            y += line_h

        if sub_lines:
            y += 10
            for sline in sub_lines:
                sw = int(draw.textlength(sline, font=font_sub))
                draw.text(((1000 - sw) // 2, y), sline, font=font_sub, fill=slate_muted)
                y += 34

        btn_y = bot_y - 116
        _draw_cta_pill(
            draw,
            display_cta,
            center_x=500,
            top_y=btn_y,
            fill=forest,
            text_color=white,
            font=font_cta,
            min_w=360,
            height=56,
        )

        footer_lbl = f"SAVE THIS FIX  ·  {brand_text}"
        fw = int(draw.textlength(footer_lbl, font=font_brand))
        draw.text(((1000 - fw) // 2, bot_y - 48), footer_lbl, font=font_brand, fill=terracotta)

        composed = Image.alpha_composite(base_photo, overlay).convert("RGB")

    elif extra_imgs:
        # Colagem multi-foto (2 ou 3 imagens) — altíssimo desempenho em Saves e Cliques no Pinterest!
        canvas = Image.new("RGBA", (1000, 1500), ivory)
        gutter = 12
        top_photo_h = 770
        bot_photo_h = 1500 - top_photo_h - gutter

        top_crop = _cover_crop(primary_img, 1000, top_photo_h, crop_anchor="center").convert("RGBA")
        canvas.paste(top_crop, (0, 0))

        if len(extra_imgs) >= 2:
            half_w = (1000 - gutter) // 2
            left_crop = _cover_crop(extra_imgs[0], half_w, bot_photo_h, crop_anchor="center").convert("RGBA")
            right_crop = _cover_crop(extra_imgs[1], 1000 - half_w - gutter, bot_photo_h, crop_anchor="center").convert("RGBA")
            canvas.paste(left_crop, (0, top_photo_h + gutter))
            canvas.paste(right_crop, (half_w + gutter, top_photo_h + gutter))
        else:
            bot_crop = _cover_crop(extra_imgs[0], 1000, bot_photo_h, crop_anchor="center").convert("RGBA")
            canvas.paste(bot_crop, (0, top_photo_h + gutter))

        overlay = Image.new("RGBA", (1000, 1500), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay, "RGBA")

        font_head, lines, line_h = _fit_headline_lines(
            draw, display_headline, max_width=812, max_lines=3, start_size=58, min_size=40, serif=True
        )
        sub_lines = _wrap_text_lines(draw, display_subtitle, font_sub, 812)[:1] if display_subtitle else []

        # Banner central-inferior elegante conectando as fotos da colagem
        banner_h = 92 + (len(lines) * line_h) + (38 if sub_lines else 0) + 86
        banner_top = max(500, 770 - banner_h // 2 + 40)
        banner_bot = min(1410, banner_top + banner_h)

        # Sombra suave atrás do banner
        draw.rounded_rectangle([54, banner_top + 8, 954, banner_bot + 10], radius=24, fill=(18, 22, 19, 85))
        draw.rounded_rectangle([50, banner_top, 946, banner_bot], radius=24, fill=ivory_card)
        draw.rounded_rectangle([64, banner_top + 14, 932, banner_bot - 14], radius=18, outline=terracotta, width=2)

        pill_w = min(780, int(draw.textlength(badge_text, font=font_badge)) + 40)
        px = (1000 - pill_w) // 2
        draw.rounded_rectangle([px, banner_top - 22, px + pill_w, banner_top + 22], radius=22, fill=forest)
        draw.text((px + 20, banner_top - 13), badge_text, font=font_badge, fill=white)

        y = banner_top + 40
        for line in lines:
            lw = int(draw.textlength(line, font=font_head))
            draw.text(((1000 - lw) // 2, y), line, font=font_head, fill=charcoal)
            y += line_h

        if sub_lines:
            y += 6
            sw = int(draw.textlength(sub_lines[0], font=font_sub))
            draw.text(((1000 - sw) // 2, y), sub_lines[0], font=font_sub, fill=slate_muted)

        _draw_cta_pill(
            draw,
            display_cta,
            center_x=500,
            top_y=banner_bot - 78,
            fill=terracotta,
            text_color=white,
            font=font_cta,
            min_w=340,
            height=54,
        )

        # Faixa discreta no rodapé extremo
        draw.rectangle([0, 1432, 1000, 1500], fill=forest_soft)
        draw.text((54, 1453), brand_text, font=font_brand, fill=warm_cream)
        save_lbl = "SAVE THESE IDEAS"
        slw = int(draw.textlength(save_lbl, font=font_brand))
        draw.text((946 - slw, 1453), save_lbl, font=font_brand, fill=white)

        composed = Image.alpha_composite(canvas, overlay).convert("RGB")

    else:
        # Magazine Hero aprimorado (fallback quando há apenas 1 imagem disponível)
        base_photo = _crop_vertical_2_3(primary_img, crop_anchor=resolved_anchor).convert("RGBA")
        overlay = Image.new("RGBA", (1000, 1500), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay, "RGBA")

        for step_y in range(620, 1500, 4):
            progress = (step_y - 620) / (1500 - 620)
            alpha = int(min(238, (progress ** 1.2) * 242))
            draw.rectangle([0, step_y, 1000, step_y + 4], fill=(20, 29, 24, alpha))

        font_head, lines, line_h = _fit_headline_lines(
            draw, display_headline, max_width=872, max_lines=3, start_size=68, min_size=44, serif=True
        )
        sub_lines = _wrap_text_lines(draw, display_subtitle, font_sub, 872)[:2] if display_subtitle else []

        total_text_h = (len(lines) * line_h) + (len(sub_lines) * 34) + (12 if sub_lines else 0)
        headline_top = max(790, 1230 - total_text_h)

        pill_w = min(872, int(draw.textlength(badge_text, font=font_badge)) + 44)
        draw.rounded_rectangle([64, headline_top - 64, 64 + pill_w, headline_top - 18], radius=23, fill=terracotta)
        draw.text((86, headline_top - 54), badge_text, font=font_badge, fill=white)

        y = headline_top
        for line in lines:
            draw.text((66, y + 3), line, font=font_head, fill=(0, 0, 0, 150))
            draw.text((64, y), line, font=font_head, fill=white)
            y += line_h

        if sub_lines:
            y += 10
            for sline in sub_lines:
                draw.text((64, y), sline, font=font_sub, fill=warm_cream)
                y += 34

        # Botão CTA à esquerda + marca/save no rodapé
        clean_fallback_cta = display_cta.removesuffix("->").removesuffix("→").strip()
        cta_tw = int(draw.textlength(clean_fallback_cta, font=font_cta))
        cta_w = min(560, max(320, cta_tw + 96))
        _draw_cta_pill(
            draw,
            display_cta,
            center_x=64 + cta_w // 2,
            top_y=1304,
            fill=terracotta,
            text_color=white,
            font=font_cta,
            min_w=cta_w,
            height=58,
        )

        draw.line([(64, 1398), (936, 1398)], fill=(196, 154, 114, 180), width=2)
        draw.text((64, 1424), brand_text, font=font_brand, fill=warm_cream)
        save_label = "SAVE FOR LATER"
        sw = int(draw.textlength(save_label, font=font_brand))
        draw.text((936 - sw, 1424), save_label, font=font_brand, fill=white)

        composed = Image.alpha_composite(base_photo, overlay).convert("RGB")

    if target_path.suffix.lower() in {".jpeg", ".jpg"}:
        composed.save(target_path, "JPEG", quality=88, optimize=True)
    else:
        composed.save(target_path, "PNG")
    return target_path
