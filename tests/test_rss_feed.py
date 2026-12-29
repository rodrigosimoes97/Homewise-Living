from __future__ import annotations

import csv
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date
from email.utils import parsedate_to_datetime
from pathlib import Path

from src.app.pinterest_drafts import write_draft_pack
from src.app.rss_feed import write_rss_feed

MEDIA_NS = "{http://search.yahoo.com/mrss/}"
ATOM_NS = "{http://www.w3.org/2005/Atom}"


class TestRSSFeed(unittest.TestCase):
    def setUp(self) -> None:
        self.repo_root = Path(__file__).resolve().parents[1]
        self.docs_dir = self.repo_root / "docs"
        self.pins_dir = self.repo_root / "generated" / "pinterest"
        self.feed_path = self.docs_dir / "feed.xml"

    def test_public_feed_xml_valid_and_includes_all_csv_pins(self) -> None:
        """Verifica se docs/feed.xml é RSS 2.0 válido, compatível com Pinterest Business e contém todos os CSVs."""
        self.assertTrue(self.feed_path.exists(), "docs/feed.xml deve existir")

        tree = ET.parse(self.feed_path)
        root = tree.getroot()
        self.assertEqual(root.tag, "rss")
        self.assertEqual(root.attrib.get("version"), "2.0")

        channel = root.find("channel")
        self.assertIsNotNone(channel, "<channel> obrigatório no RSS 2.0")
        assert channel is not None

        self.assertEqual(channel.findtext("title"), "Homewise Living")
        self.assertEqual(channel.findtext("link"), "https://homewise-living.pages.dev/")
        self.assertTrue(channel.findtext("description"))
        self.assertEqual(channel.findtext("language"), "en-us")

        atom_link = channel.find(f"{ATOM_NS}link")
        self.assertIsNotNone(atom_link)
        assert atom_link is not None
        self.assertEqual(atom_link.attrib.get("href"), "https://homewise-living.pages.dev/feed.xml")
        self.assertEqual(atom_link.attrib.get("rel"), "self")

        # Conta linhas dos CSVs existentes
        csv_rows: list[dict[str, str]] = []
        for csv_file in sorted(self.pins_dir.glob("*_pins.csv")):
            with csv_file.open("r", newline="", encoding="utf-8") as handle:
                csv_rows.extend(list(csv.DictReader(handle)))

        items = channel.findall("item")
        self.assertEqual(len(items), len(csv_rows), "Quantidade de itens no RSS deve bater com os CSVs")
        self.assertGreaterEqual(len(items), 45, "Deve incluir todos os pins dos artigos já criados")

        # Garante que todos os posts de posts.json estão representados no feed
        posts = json.loads((self.docs_dir / "posts.json").read_text(encoding="utf-8"))
        item_links = [item.findtext("link") or "" for item in items]
        for post in posts:
            slug = post["slug"]
            self.assertTrue(
                any(f"/{slug}?" in link or link.endswith(f"/{slug}") for link in item_links),
                f"Artigo já criado '{slug}' ausente no feed.xml",
            )

        guids: set[str] = set()
        for item in items:
            title = item.findtext("title")
            link = item.findtext("link")
            guid_el = item.find("guid")
            description = item.findtext("description")
            pub_date = item.findtext("pubDate")
            enclosure = item.find("enclosure")
            media_content = item.find(f"{MEDIA_NS}content")

            self.assertTrue(title)
            self.assertTrue(link)
            self.assertIsNotNone(guid_el)
            assert guid_el is not None
            self.assertEqual(guid_el.attrib.get("isPermaLink"), "true")
            self.assertEqual(guid_el.text, link)
            self.assertNotIn(guid_el.text, guids, "GUID deve ser único por Pin no RSS")
            guids.add(str(guid_el.text))

            self.assertTrue(description)
            self.assertTrue(pub_date)
            parsed_dt = parsedate_to_datetime(str(pub_date))
            self.assertIsNotNone(parsed_dt.tzinfo)

            self.assertIsNotNone(enclosure, "<enclosure> obrigatório para compatibilidade RSS")
            assert enclosure is not None
            self.assertTrue(enclosure.attrib.get("url", "").startswith("https://homewise-living.pages.dev/assets/"))
            self.assertGreater(int(enclosure.attrib.get("length", "0")), 0)
            self.assertEqual(enclosure.attrib.get("type"), "image/jpeg")

            self.assertIsNotNone(media_content, "<media:content> recomendado pelo Pinterest Business")
            assert media_content is not None
            self.assertEqual(media_content.attrib.get("url"), enclosure.attrib.get("url"))
            self.assertEqual(media_content.attrib.get("medium"), "image")
            self.assertEqual(media_content.attrib.get("type"), "image/jpeg")

    def test_write_draft_pack_keeps_csv_and_updates_rss_feed(self) -> None:
        """Verifica que write_draft_pack mantém o CSV funcionando e atualiza feed.xml com os mesmos dados."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pins_dir = root / "generated" / "pinterest"
            docs_dir = root / "docs"
            assets_dir = docs_dir / "assets"
            assets_dir.mkdir(parents=True, exist_ok=True)
            hero_file = assets_dir / "2026-12-01_test-closet.jpeg"
            hero_file.write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 120)

            csv_path, json_path = write_draft_pack(
                out_dir=pins_dir,
                run_date=date(2026, 12, 1),
                pin_title="Smart Closet Storage Ideas & Tips",
                pin_description="Discover practical bins and shelving ideas for modern homes. Save this guide!",
                link="https://homewise-living.pages.dev/test-closet?utm_source=pinterest&utm_content=pin_educational",
                image_path="assets/2026-12-01_test-closet.jpeg",
                tag="home-organization",
                slot_index=0,
                keywords="closet storage ideas, modular bins, home organization, tidy closet, shelf dividers",
                board="Home Organization & Storage Solutions",
                docs_dir=docs_dir,
            )

            self.assertTrue(csv_path.exists())
            self.assertTrue(json_path.exists())
            feed_path = docs_dir / "feed.xml"
            self.assertTrue(feed_path.exists())

            with csv_path.open("r", newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 1)
            row = rows[0]

            tree = ET.parse(feed_path)
            items = tree.findall("./channel/item")
            self.assertEqual(len(items), 1)
            item = items[0]

            self.assertEqual(item.findtext("title"), row["Title"])
            self.assertEqual(item.findtext("link"), row["Link"])
            self.assertEqual(item.findtext("description"), row["Description"])
            enclosure = item.find("enclosure")
            assert enclosure is not None
            self.assertEqual(enclosure.attrib.get("url"), row["Media URL"])
            self.assertEqual(enclosure.attrib.get("length"), str(hero_file.stat().st_size))

            categories = [c.text for c in item.findall("category")]
            self.assertIn(row["Pinterest board"], categories)
            for kw in row["Keywords"].split(","):
                self.assertIn(kw.strip(), categories)

    def test_write_rss_feed_filters_deleted_posts_when_active_slugs_passed(self) -> None:
        """Verifica filtragem de posts removidos via active_slugs."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pins_dir = root / "pins"
            pins_dir.mkdir(parents=True, exist_ok=True)
            csv_file = pins_dir / "2026-12-01_pins.csv"
            csv_file.write_text(
                "Title,Media URL,Pinterest board,Thumbnail,Description,Link,Publish date,Keywords\r\n"
                '"Keep Post","https://homewise-living.pages.dev/assets/a.jpeg","Board","","Desc 1","https://homewise-living.pages.dev/keep-slug?utm_content=pin_1","2026-12-01T10:00:00","kw one, kw two"\r\n'
                '"Drop Post","https://homewise-living.pages.dev/assets/b.jpeg","Board","","Desc 2","https://homewise-living.pages.dev/drop-slug?utm_content=pin_1","2026-12-01T13:00:00","kw three"\r\n',
                encoding="utf-8",
            )
            out_path = root / "docs" / "feed.xml"
            write_rss_feed(
                pins_dir=pins_dir,
                out_path=out_path,
                active_slugs={"keep-slug"},
            )
            tree = ET.parse(out_path)
            items = tree.findall("./channel/item")
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0].findtext("title"), "Keep Post")

    def test_rss_holds_future_items_and_keeps_immutable_pubdate(self) -> None:
        """Verifica que itens futuros ficam retidos no RSS até sua data e pubDate não oscila."""
        from datetime import datetime, timezone
        from src.app.pinterest_drafts import _resolve_publish_date
        from src.app.rss_feed import build_rss_xml, validate_rss_file

        # 1. Espaçamento Dia 0 / +3 / +7 por utm_content
        base = date(2026, 12, 10)
        self.assertEqual(
            _resolve_publish_date(base, "https://x.com/p?utm_content=pin_seo_search", 2, 0),
            "2026-12-10T01:00:00",
        )
        self.assertEqual(
            _resolve_publish_date(base, "https://x.com/p?utm_content=pin_educational", 0, 0),
            "2026-12-13T10:00:00",
        )
        self.assertEqual(
            _resolve_publish_date(base, "https://x.com/p?utm_content=pin_problem_solution", 1, 0),
            "2026-12-17T15:30:00",
        )

        # 2. Item futuro fica retido; ao chegar a data, entra com pubDate imutável
        rows = [
            {
                "Title": "10 Smart Pantry Ideas for Small Kitchens",
                "Media URL": "https://homewise-living.pages.dev/assets/pins/sample.jpeg",
                "Pinterest board": "Kitchen Essentials & Organization",
                "Thumbnail": "",
                "Description": "Save these smart pantry ideas!",
                "Link": "https://homewise-living.pages.dev/smart-pantry?utm_content=pin_educational",
                "Publish date": "2026-12-13T10:00:00",
                "Keywords": "pantry ideas, small kitchen storage",
            }
        ]
        before_due = datetime(2026, 12, 12, 7, 10, 0, tzinfo=timezone.utc)
        xml_before = build_rss_xml(rows=rows, now_utc=before_due)
        root_before = ET.fromstring(xml_before)
        self.assertEqual(len(root_before.findall("./channel/item")), 0)

        after_due_1 = datetime(2026, 12, 13, 18, 0, 0, tzinfo=timezone.utc)
        after_due_2 = datetime(2026, 12, 15, 9, 0, 0, tzinfo=timezone.utc)
        pub_1 = ET.fromstring(build_rss_xml(rows=rows, now_utc=after_due_1)).findtext("./channel/item/pubDate")
        pub_2 = ET.fromstring(build_rss_xml(rows=rows, now_utc=after_due_2)).findtext("./channel/item/pubDate")
        self.assertEqual(pub_1, pub_2)
        self.assertLessEqual(parsedate_to_datetime(str(pub_1)), after_due_1)

        # 3. Validação detecta conflito de merge no XML
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "feed.xml"
            bad.write_text("<<<<<<< HEAD\n<rss/>\n>>>>>>> main", encoding="utf-8")
            self.assertTrue(validate_rss_file(bad))

    def test_vertical_pin_image_is_2_to_3_jpeg(self) -> None:
        """Verifica geração de imagem vertical 1000x1500 JPEG para Pinterest nos 3 layouts (incluindo colagem)."""
        from PIL import Image
        from src.app.images import create_pinterest_image

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_img = root / "hero.jpeg"
            extra_1 = root / "gal1.jpeg"
            extra_2 = root / "gal2.jpeg"
            Image.new("RGB", (1200, 800), (140, 150, 140)).save(src_img, "JPEG")
            Image.new("RGB", (1200, 800), (160, 145, 130)).save(extra_1, "JPEG")
            Image.new("RGB", (1200, 800), (125, 135, 125)).save(extra_2, "JPEG")

            for ptype in ("educational", "problem_solution", "seo_search"):
                out_pin = root / f"pin_{ptype}.jpeg"
                saved = create_pinterest_image(
                    api_key="",
                    query="closet storage",
                    title="10 Smart Closet Organization Ideas for Tiny Spaces",
                    out_path=out_pin,
                    source_image_path=src_img,
                    pin_type=ptype,
                    tag="home-organization",
                    secondary_image_paths=[extra_1, extra_2],
                    overlay_headline="10 Smart Closet Storage Ideas",
                    overlay_subtitle="Simple vertical shelving & hidden bin fixes inside",
                    cta_text="VIEW ALL 10 IDEAS",
                    preview_bullets=["Maximize Vertical Hanging", "Use Clear Modular Bins"],
                )
                self.assertTrue(saved.exists())
                with Image.open(saved) as im:
                    self.assertEqual(im.size, (1000, 1500))


if __name__ == "__main__":
    unittest.main()
