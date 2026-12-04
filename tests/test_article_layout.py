from __future__ import annotations

import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

from src.app.images import fetch_gallery_images
from src.app.repair_site import _extract_post_body_and_meta, _rerender_existing_posts
from src.app.site import publish_post


def _make_jpeg_bytes(color: tuple[int, int, int] = (200, 190, 180)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color=color).save(buf, format="JPEG")
    return buf.getvalue()


class TestModernArticleLayout(unittest.TestCase):
    def test_publish_post_with_multi_image_gallery_renders_bento_carousel_and_lightbox(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            docs = Path(td)
            assets = docs / "assets"
            assets.mkdir(parents=True, exist_ok=True)
            hero_rel = "assets/2026-12-01_modern-living-room.jpeg"
            (docs / hero_rel).write_bytes(_make_jpeg_bytes((180, 175, 165)))

            gallery = []
            for idx in range(1, 5):
                rel = f"assets/2026-12-01_modern-living-room_gallery_{idx}.jpeg"
                (docs / rel).write_bytes(_make_jpeg_bytes((150 + idx * 10, 160, 170)))
                gallery.append({
                    "src": rel,
                    "alt": f"Living room angle {idx}",
                    "caption": f"Styling detail {idx}",
                })

            post = {
                "slug": "modern-living-room",
                "title": "Modern Living Room Ideas That Feel Warm",
                "meta_description": "Practical modern living room layout ideas with layered lighting and natural textures.",
                "html": (
                    "<p>Thoughtful furniture arrangement shapes how a living room feels every day.</p>"
                    "<h2>Zone Your Seating Area</h2><p>Anchor the seating with a textured wool rug.</p>"
                    "<h2>Layer Natural Textures</h2><p>Pair oak tables with soft linen upholstery.</p>"
                    "<h2>Balance Ambient Lighting</h2><p>Use warm floor lamps to soften evening corners.</p>"
                    "<h2>Maintain Daily Calm</h2><p>Keep baskets nearby for throws and remotes.</p>"
                ),
                "tag": "decor",
                "alt_text": "Warm modern living room with oak coffee table",
                "gallery": gallery,
            }

            record = publish_post(
                docs_dir=docs,
                base_url="https://homewise-living.pages.dev",
                site_title="Homewise Living",
                post=post,
                hero_path_rel=hero_rel,
                run_date=date(2026, 12, 1),
            )

            self.assertIn("gallery", record)
            self.assertEqual(len(record["gallery"]), 4)

            html = (docs / "modern-living-room.html").read_text(encoding="utf-8")
            self.assertIn("class='post-hero-showcase'", html)
            self.assertIn("+2 more", html)
            self.assertIn("class='editorial-bento reveal'", html)
            self.assertIn("id='article-gallery'", html)
            self.assertIn("class='carousel-thumbs'", html)
            self.assertIn("class='inline-editorial-figure reveal'", html)
            self.assertIn("FIG. 02", html)
            self.assertIn("id='editorial-lightbox'", html)

            posts_saved = json.loads((docs / "posts.json").read_text(encoding="utf-8"))
            self.assertEqual(len(posts_saved[0]["gallery"]), 4)

    def test_rerender_existing_posts_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            docs = Path(td)
            assets = docs / "assets"
            assets.mkdir(parents=True, exist_ok=True)
            for idx in range(5):
                hero_rel = f"assets/2026-12-0{idx + 1}_post-{idx}.jpeg"
                (docs / hero_rel).write_bytes(_make_jpeg_bytes())
                post = {
                    "slug": f"post-{idx}",
                    "title": f"Organized Entryway Guide {idx}",
                    "meta_description": f"Practical entryway storage ideas for modern homes {idx}.",
                    "html": (
                        "<p>An organized entryway simplifies every morning routine.</p>"
                        "<h2>Create a Drop Zone</h2><p>Add hooks and a narrow bench.</p>"
                        "<h2>Use Vertical Storage</h2><p>Install slim wall shelves for keys.</p>"
                    ),
                    "tag": "home-organization",
                    "alt_text": f"Organized entryway {idx}",
                }
                publish_post(
                    docs_dir=docs,
                    base_url="https://homewise-living.pages.dev",
                    site_title="Homewise Living",
                    post=post,
                    hero_path_rel=hero_rel,
                    run_date=date(2026, 12, idx + 1),
                )

            posts = json.loads((docs / "posts.json").read_text(encoding="utf-8"))
            target_file = docs / "post-4.html"
            first_html = target_file.read_text(encoding="utf-8")
            self.assertIn("id='article-gallery'", first_html)
            self.assertIn("id='more-journal-carousel'", first_html)

            body, _, _, _ = _extract_post_body_and_meta(first_html)
            self.assertNotIn("AUTO_MEDIA_START", body)
            self.assertNotIn("id='article-gallery'", body)

            # Primeira passagem sincroniza todos os posts com a lista completa de posts.json
            _rerender_existing_posts(docs, "https://homewise-living.pages.dev", "Homewise Living", posts)
            self.assertEqual(first_html, target_file.read_text(encoding="utf-8"))

            # Segunda passagem deve ser 100% idempotente
            updated = _rerender_existing_posts(docs, "https://homewise-living.pages.dev", "Homewise Living", posts)
            self.assertEqual(updated, 0, "Segunda renderização não deve alterar HTML idempotente")

    def test_fetch_gallery_images_deduplicates_photos_and_saves_jpegs(self) -> None:
        jpeg_bytes = _make_jpeg_bytes((120, 140, 160))

        def fake_get(url: str, **kwargs):
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            if "api.pexels.com" in url:
                resp.json.return_value = {
                    "photos": [
                        {
                            "id": 101,
                            "alt": "Warm wooden entryway bench",
                            "photographer": "Alice",
                            "src": {"large2x": "https://images.pexels.com/101.jpeg"},
                        },
                        {
                            "id": 102,
                            "alt": "Woven baskets on shelf",
                            "photographer": "Bob",
                            "src": {"large2x": "https://images.pexels.com/102.jpeg"},
                        },
                        {
                            "id": 103,
                            "alt": "Minimalist linen curtains",
                            "photographer": "Carol",
                            "src": {"large2x": "https://images.pexels.com/103.jpeg"},
                        },
                    ]
                }
            else:
                resp.raw = io.BytesIO(jpeg_bytes)
            return resp

        with tempfile.TemporaryDirectory() as td:
            docs = Path(td)
            with patch("src.app.images.requests.get", side_effect=fake_get):
                gallery = fetch_gallery_images(
                    api_key="test-key",
                    queries=["entryway bench", "woven baskets", "linen curtains"],
                    docs_dir=docs,
                    date_prefix="2026-12-04",
                    slug="entryway-ideas",
                    count=3,
                )

            self.assertEqual(len(gallery), 3)
            srcs = [item["src"] for item in gallery]
            self.assertEqual(len(set(srcs)), 3)
            for rel in srcs:
                self.assertTrue((docs / rel).exists())


if __name__ == "__main__":
    unittest.main()
