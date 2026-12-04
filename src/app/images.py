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


def create_pinterest_image(
    api_key: str,
    query: str,
    title: str,
    out_path: Path,
    source_image_path: Path | None = None,
) -> None:
    """
    Cria a imagem com overlay de texto para o Pinterest e salva como PNG (1000×1500).
    Esta imagem fica em generated/pinterest/ e é usada apenas localmente/no repo.
    A URL pública no CSV aponta para a imagem hero (.jpeg), não para esta.
    """
    # Garante extensão .png
    png_path = out_path.with_suffix(".png")
    png_path.parent.mkdir(parents=True, exist_ok=True)

    if source_image_path and source_image_path.exists():
        img = Image.open(source_image_path)
    else:
        # Tenta usar .jpeg se existir
        jpeg_alt = source_image_path.with_suffix(".jpeg") if source_image_path else None
        if jpeg_alt and jpeg_alt.exists():
            img = Image.open(jpeg_alt)
        else:
            url = _pexels_photo_url(api_key, query, "portrait")
            img = Image.open(requests.get(url, stream=True, timeout=40).raw)

    img = img.convert("RGB")

    # Recorte para proporção Pinterest 2:3 (1000×1500)
    target_ratio = 1000 / 1500
    w, h = img.size
    current_ratio = w / h

    if current_ratio > target_ratio:
        new_w = int(h * target_ratio)
        offset = (w - new_w) // 2
        img = img.crop((offset, 0, offset + new_w, h))
    else:
        new_h = int(w / target_ratio)
        offset = (h - new_h) // 2
        img = img.crop((0, offset, w, offset + new_h))

    img = img.resize((1000, 1500), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(img, "RGBA")

    try:
        font_paths = [
            "arial.ttf",
            "LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
        font_path = next((p for p in font_paths if Path(p).exists()), "arial.ttf")
        font_bold = ImageFont.truetype(font_path, 95)
        font_small = ImageFont.truetype(font_path, 40)
    except Exception:
        font_bold = ImageFont.load_default()
        font_small = ImageFont.load_default()

    style = random.choice(["modern", "classic", "bold"])
    site_name = "PRACTICALHABITS.NET"

    if style == "modern":
        draw.rectangle([0, 0, 1000, 450], fill=(255, 255, 255, 220))
        _draw_wrapped_text(draw, title.upper(), font_bold, (20, 20, 20, 255), 50, 80, 900)
        draw.rectangle([0, 1430, 1000, 1500], fill=(29, 78, 216, 255))
        draw.text((350, 1445), site_name, font=font_small, fill=(255, 255, 255, 255))
    elif style == "classic":
        draw.rectangle([0, 1000, 1000, 1500], fill=(0, 0, 0, 180))
        _draw_wrapped_text(draw, title, font_bold, (255, 255, 255, 255), 50, 1050, 900)
        draw.text((50, 1420), site_name, font=font_small, fill=(200, 200, 200, 255))
    else:
        draw.rectangle([50, 450, 950, 1050], fill=(29, 78, 216, 230))
        draw.rectangle([60, 460, 940, 1040], outline=(255, 255, 255, 255), width=5)
        _draw_wrapped_text(draw, title, font_bold, (255, 255, 255, 255), 100, 550, 800)
        draw.text((400, 1070), site_name, font=font_small, fill=(255, 255, 255, 255))

    img.save(png_path, "PNG")


def _draw_wrapped_text(draw, text, font, fill, x, y, max_width):
    words = text.split()
    lines = []
    current_line = []
    for word in words:
        current_line.append(word)
        if draw.textlength(" ".join(current_line), font=font) > max_width:
            current_line.pop()
            lines.append(" ".join(current_line))
            current_line = [word]
    lines.append(" ".join(current_line))
    current_y = y
    for line in lines:
        draw.text((x, current_y), line, font=font, fill=fill)
        current_y += 110
