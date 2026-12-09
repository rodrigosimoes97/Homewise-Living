from __future__ import annotations

import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.app.commercial_opportunities import classify_commercial_opportunity
from src.app.content import validate_article_quality
from src.app.editorial_audit import (
    audit_article_html,
    extract_promised_item_count,
    validate_numerical_promise,
)
from src.app.google_search_performance import (
    analyze_search_console_data,
    fetch_and_store_search_performance,
)
from src.app.product_catalog import (
    is_product_verified,
    load_catalog,
    partition_catalog,
    pick_verified_offer,
    resolve_affiliate_url,
)
from src.app.trend_research import (
    build_keyword_opportunities_database,
    classify_search_intent,
    is_intent_satisfied_by_existing,
)


class TestEditorialFoundation(unittest.TestCase):
    def setUp(self) -> None:
        self.repo_root = Path(__file__).resolve().parents[1]

    def test_numerical_title_promise_validation(self) -> None:
        """Valida detecção de promessas numéricas cumpridas, não cumpridas e falsos positivos (preços/anos)."""
        self.assertEqual(extract_promised_item_count("The 44 Best Cozy Gifts That Any Homebody Will Love"), 44)
        self.assertEqual(extract_promised_item_count("15 Smart Towel Storage Ideas for Small Bathrooms"), 15)
        self.assertIsNone(extract_promised_item_count("These $10 Stylish Storage Boxes Are A Lifesaver"))
        self.assertIsNone(extract_promised_item_count("Cottagecore Decor in a 1929 Apartment"))
        self.assertIsNone(extract_promised_item_count("Make Your Laundry Room 100x More Functional"))

        # Promessa de 15 itens com apenas 3 no corpo -> falha
        unfulfilled = validate_numerical_promise(
            "15 Smart Pantry Tips",
            "<h2>1. Clear Bins</h2><p>A.</p><h2>2. Labels</h2><p>B.</p><h2>3. Zones</h2><p>C.</p>",
        )
        self.assertTrue(unfulfilled["has_numerical_promise"])
        self.assertFalse(unfulfilled["fulfilled"])
        self.assertEqual(unfulfilled["promised_count"], 15)
        self.assertEqual(unfulfilled["delivered_count"], 3)
        self.assertEqual(unfulfilled["shortfall"], 12)

        # Promessa de 5 itens com 5 itens numerados -> cumprida
        fulfilled = validate_numerical_promise(
            "5 Smart Pantry Tips",
            "".join(f"<h2>{i}. Pantry Tip {i}</h2><p>Useful details.</p>" for i in range(1, 6)),
        )
        self.assertTrue(fulfilled["fulfilled"])
        self.assertEqual(fulfilled["delivered_count"], 5)

        # Integração com content.validate_article_quality deve barrar artigo novo com promessa não cumprida
        real_prose = (
            "<p>Designing an organized home starts with thoughtful spatial planning and functional storage solutions. "
            "Small apartments often demand creative closet zoning so clothing, footwear, and seasonal accessories stay visible "
            "without creating visual clutter across bedrooms or hallways.</p>"
            "<h2>1. Slim Hangers</h2>"
            "<p>Replacing mismatched plastic frames with uniform velvet hangers frees horizontal rod space immediately. "
            "Measuring hanging drop height prevents long coats from crumpling atop lower shoe racks while keeping shirts "
            "aligned across upper rails. Natural wood options work equally well for heavier blazers, denim jackets, "
            "and structured wool outerwear during colder months.</p>"
            "<h2>2. Shelf Dividers</h2>"
            "<p>Acrylic or woven shelf partitions prevent folded knitwear stacks from leaning sideways on deep upper boards. "
            "Grouping sweaters by fabric weight simplifies morning routines and preserves delicate fibers. "
            "Clear labeled baskets placed overhead hold winter scarves, travel pouches, spare linens, and gym gear "
            "in predictable locations. Integrating warm battery-powered LED strips illuminates dark interior corners "
            "and highlights neutral finishes like oak, rattan, cotton canvas, and brushed brass hardware.</p>"
            "<div class='quick-win'><h3>Practical Daily Action</h3>"
            "<p>Spend five minutes each evening returning stray shoes, belts, and tote bags to designated cubbies "
            "before bedtime so tomorrow starts calm.</p></div>"
            "<p>Establishing sustainable habits beats weekend marathons. Keep donation bags inside an accessible corner "
            "whenever garments feel tight, faded, or unused across consecutive seasons. Balancing open hanging sections "
            "with breathable drawers protects linen blouses, athletic leggings, formal trousers, and everyday basics "
            "while leaving breathing room around central walkways and mirrored doors.</p>"
            "<p>Consider door-mounted hooks for robes, cedar blocks against humidity, pull-out valet rods for next-day "
            "outfits, and low-profile under-shelf trays for sunglasses, watches, keys, and leather wallets. "
            "Consistent measurements, durable materials, calm lighting, and realistic maintenance schedules turn even "
            "narrow urban alcoves into dependable dressing spaces built for everyday comfort and lasting order.</p>"
            "<p>Evaluating hardware load capacity helps prevent sagging metal rails when heavy winter parkas or wool "
            "trench coats share the same rod. Installing secondary tension bars midway down tall wardrobes unlocks "
            "double-hang storage for collared shirts, tailored blazers, skirts, and folded trousers without costly "
            "carpentry. Labeling matte canvas boxes with washable chalk tags keeps seasonal gear easy to locate "
            "for every household member during busy weekday mornings. Choosing breathable cotton garment bags protects "
            "special-occasion attire from dust while keeping airflow steady around natural textiles, woven hampers, "
            "and compact floor organizers tucked neatly beside recessed baseboards.</p>"
            "<section class='scientific-sources'><h2>Helpful Resources</h2>"
            "<ul><li><a href='https://www.thespruce.com/closet-tips'>The Spruce</a></li></ul></section>"
        )
        bad_article = {
            "title": "12 Smart Closet Storage Ideas for Apartments",
            "html": real_prose,
            "faq": [
                {"question": "How to start organizing?", "answer": "Declutter first."},
                {"question": "What hangers save space?", "answer": "Velvet slim hangers."},
            ],
        }
        is_valid, reason = validate_article_quality(bad_article, "Closet Organization")
        self.assertFalse(is_valid)
        self.assertIn("Promessa numérica", reason)

        # Auditoria de HTML publicado (review-first)
        sample_html = (
            "<html><head><title>The 44 Best Cozy Gifts</title></head><body>"
            "<h1>The 44 Best Cozy Gifts</h1>"
            "<!-- ARTICLE_BODY_START --><p>Short gift intro for home decor comfort.</p>"
            "<h2>1. Linen Throw</h2><p>Soft throw.</p>"
            "<!-- ARTICLE_BODY_END --></body></html>"
        )
        audit = audit_article_html("44-cozy-gifts", sample_html, {"title": "The 44 Best Cozy Gifts", "tag": "decor"})
        self.assertTrue(audit["needs_update"])
        self.assertLess(audit["editorial_quality_score"], 75)
        self.assertTrue(any(i["code"] == "UNFULFILLED_NUMERICAL_PROMISE" for i in audit["issues"]))

    def test_keyword_opportunity_deduplication_and_cache(self) -> None:
        """Verifica detecção de intenção já satisfeita e ausência de métricas fabricadas."""
        existing_posts = [
            {
                "slug": "space-saving-beginner-gardening-ideas",
                "title": "5 Space-Saving Beginner Gardening Ideas for Small Spaces",
                "tag": "garden",
            }
        ]
        satisfied, matches = is_intent_satisfied_by_existing(
            "Beginner Gardening",
            classify_search_intent("Beginner Gardening", "garden"),
            existing_posts,
            tag="garden",
        )
        self.assertTrue(satisfied)
        self.assertTrue(matches)

        not_satisfied, _ = is_intent_satisfied_by_existing(
            "Ergonomic Home Office Lighting Setup",
            "how_to",
            existing_posts,
            tag="home-office",
        )
        self.assertFalse(not_satisfied)

        with tempfile.TemporaryDirectory() as td:
            tmp_root = Path(td)
            (tmp_root / "docs").mkdir(parents=True)
            (tmp_root / "docs" / "posts.json").write_text(json.dumps(existing_posts), encoding="utf-8")
            db = build_keyword_opportunities_database(
                repo_root=tmp_root,
                use_live_sources=False,
                force_refresh=True,
            )
            self.assertGreaterEqual(db["summary"]["total_opportunities"], 24)
            first = db["opportunities"][0]
            for forbidden_metric in ("search_volume", "keyword_difficulty", "kd", "cpc"):
                self.assertNotIn(forbidden_metric, first)

    def test_product_verification_and_catalog_separation(self) -> None:
        """Valida regras de precisão de produtos, separação de não verificados e Amazon Associates opcional."""
        unverified_item = {
            "product_id": "test-1",
            "name": "Sample Container",
            "brand": "OXO",
            "category": "Home Organization",
            "tags": ["home-organization"],
            "product_url": "https://www.amazon.com/s?k=oxo",
            "verified_price": None,
            "verification_status": "pending_verification",
            "verification_source": None,
            "last_verification_date": None,
            "affiliate_url": None,
        }
        ok, _ = is_product_verified(unverified_item)
        self.assertFalse(ok)
        self.assertIsNone(resolve_affiliate_url(unverified_item, amazon_associates_tag="homewise-20"))

        # Falso "verified" sem fonte ou preço válido deve ser rejeitado
        fake_verified = dict(unverified_item, verification_status="verified")
        ok_fake, _ = is_product_verified(fake_verified)
        self.assertFalse(ok_fake)

        # Produto legitimamente verificado com fonte, data, preço e URL
        legit_verified = {
            **unverified_item,
            "product_id": "test-verified",
            "product_url": "https://www.amazon.com/dp/B000000000",
            "verified_price": 49.95,
            "verification_status": "verified",
            "verification_source": "manual_merchant_check",
            "last_verification_date": "2026-12-09",
        }
        ok_legit, _ = is_product_verified(legit_verified)
        self.assertTrue(ok_legit)
        self.assertIsNone(resolve_affiliate_url(legit_verified, amazon_associates_tag=""))
        self.assertEqual(
            resolve_affiliate_url(legit_verified, amazon_associates_tag="homewise-20"),
            "https://www.amazon.com/dp/B000000000?tag=homewise-20",
        )

        parts = partition_catalog([unverified_item, legit_verified])
        self.assertEqual(len(parts["approved_products"]), 1)
        self.assertEqual(len(parts["unverified_products"]), 1)

        # Verifica catálogo real offers.json (30-50 produtos nas 6 categorias)
        catalog = load_catalog(self.repo_root)
        self.assertTrue(30 <= catalog["total_products"] <= 50)
        self.assertEqual(len(catalog["by_category"]), 6)

    def test_commercial_opportunity_classification(self) -> None:
        """Verifica as 4 classificações comerciais e que artigos informacionais não forçam afiliados."""
        info_res = classify_commercial_opportunity(
            article={
                "slug": "did-zendaya-and-tom-holland-buy-a-10-8-million-home",
                "title": "Did Zendaya And Tom Holland Buy A $10.8 Million Home?",
                "tag": "decor",
                "headings": ["Overview"],
                "body_text": "News story about celebrity real estate architecture.",
            },
            verified_products=[],
            staged_products=[],
        )
        self.assertEqual(info_res["classification"], "Informational")
        self.assertIn("sem inserção forçada", info_res["recommended_action"])

        buying_guide_res = classify_commercial_opportunity(
            article={
                "slug": "best-pantry-storage-containers",
                "title": "10 Best Pantry Storage Containers and Organizers",
                "tag": "home-organization",
                "headings": [f"Pick {i}" for i in range(1, 7)],
                "body_text": "Compare airtight storage containers, clear bins, and pantry organizers.",
            },
            verified_products=[],
            staged_products=[
                {
                    "product_id": "ho-oxo",
                    "name": "OXO POP Container Set",
                    "brand": "OXO",
                    "tags": ["home-organization"],
                    "category_slug": "home-organization",
                    "subcategory": "Pantry Storage",
                    "relevant_article_topics": ["pantry-organization"],
                    "verification_status": "pending_verification",
                }
            ],
            gsc_page_metrics={"clicks": 12, "impressions": 400},
        )
        self.assertEqual(buying_guide_res["classification"], "Product buying guide opportunity")

        high_comm = classify_commercial_opportunity(
            article={
                "slug": "kitchen-storage-boxes-rack-upgrades",
                "title": "Smart Kitchen Storage Boxes and Rack Upgrades",
                "tag": "kitchen",
                "headings": ["Bins", "Racks", "Containers"],
                "body_text": "Organize kitchen cabinets with stackable storage containers and dish racks.",
            },
            verified_products=[
                {
                    "product_id": "kt-rack",
                    "name": "Foldaway Dish Rack",
                    "brand": "OXO",
                    "tags": ["kitchen"],
                    "category_slug": "kitchen",
                    "subcategory": "Sink & Countertop Organization",
                    "relevant_article_topics": ["kitchen-storage"],
                    "verification_status": "verified",
                }
            ],
            staged_products=[],
        )
        self.assertEqual(high_comm["classification"], "High commercial potential")

        comm_potential = classify_commercial_opportunity(
            article={
                "slug": "calm-home-office-desk-tips",
                "title": "Practical Home Office Desk Lighting and Ergonomic Setup Tips",
                "tag": "home-office",
                "headings": ["Desk Posture", "Task Lighting"],
                "body_text": "Ergonomic desk posture, lamp placement, office storage, and tidy workspace routines.",
            },
            verified_products=[],
            staged_products=[
                {
                    "product_id": "ho-office-benq-screenbar",
                    "name": "BenQ ScreenBar LED Monitor Task Light",
                    "brand": "BenQ",
                    "tags": ["home-office"],
                    "category_slug": "home-office",
                    "subcategory": "Task Lighting",
                    "relevant_article_topics": ["home-office-setup"],
                    "verification_status": "pending_verification",
                }
            ],
        )
        self.assertEqual(comm_potential["classification"], "Commercial potential")

    def test_google_search_console_missing_credentials_and_api_errors(self) -> None:
        """Verifica fallback gracioso sem credenciais, tratamento de erro da API e análise de dados GSC."""
        with tempfile.TemporaryDirectory() as td:
            tmp_root = Path(td)
            clean_env = {
                k: v for k, v in os.environ.items()
                if not k.startswith("GSC_")
            }
            with patch.dict(os.environ, clean_env, clear=True):
                res = fetch_and_store_search_performance(repo_root=tmp_root)
                self.assertEqual(res["status"], "unavailable")
                self.assertEqual(res["reason"], "credentials_not_configured")
                self.assertTrue((tmp_root / "generated" / "google_search_performance.json").exists())

            # Simula erro na API sem expor segredos
            fake_creds_mod = types.ModuleType("google.oauth2.credentials")
            fake_creds_mod.Credentials = MagicMock(return_value=MagicMock())  # type: ignore[attr-defined]
            fake_oauth2_mod = types.ModuleType("google.oauth2")
            fake_oauth2_mod.credentials = fake_creds_mod  # type: ignore[attr-defined]
            fake_google_mod = types.ModuleType("google")
            fake_google_mod.oauth2 = fake_oauth2_mod  # type: ignore[attr-defined]

            with patch.dict(
                os.environ,
                {
                    "GSC_CLIENT_ID": "cid",
                    "GSC_CLIENT_SECRET": "secret_xyz",
                    "GSC_REFRESH_TOKEN": "1//fake_refresh_token_abc",
                },
                clear=False,
            ), patch.dict(
                sys.modules,
                {
                    "google": fake_google_mod,
                    "google.oauth2": fake_oauth2_mod,
                    "google.oauth2.credentials": fake_creds_mod,
                },
            ), patch("src.app.google_search_performance._build_gsc_service") as mock_build:
                mock_service = MagicMock()
                mock_service.searchanalytics.return_value.query.return_value.execute.side_effect = RuntimeError(
                    "403 Forbidden client_secret=secret_xyz"
                )
                mock_build.return_value = mock_service
                err_res = fetch_and_store_search_performance(repo_root=tmp_root)
                self.assertEqual(err_res["status"], "error")
                self.assertNotIn("secret_xyz", err_res["reason"])

        analyzed = analyze_search_console_data(
            pages_current=[
                {"page": "https://homewise-living.pages.dev/pantry-bins", "clicks": 3, "impressions": 300, "ctr": 0.01, "position": 9.2},
                {"page": "https://homewise-living.pages.dev/old-post", "clicks": 1, "impressions": 20, "ctr": 0.05, "position": 14.0},
            ],
            queries_current=[
                {"query": "best pantry storage bins", "clicks": 5, "impressions": 120, "ctr": 0.041, "position": 7.5},
            ],
            page_queries=[
                {"page": "https://homewise-living.pages.dev/pantry-bins", "query": "best pantry storage bins", "clicks": 5, "impressions": 120},
            ],
            pages_previous=[
                {"page": "https://homewise-living.pages.dev/old-post", "clicks": 10, "impressions": 200, "ctr": 0.05, "position": 6.0},
            ],
        )
        self.assertEqual(analyzed["summary"]["high_impression_low_ctr_count"], 1)
        self.assertEqual(analyzed["summary"]["ranking_opportunities_count"], 1)
        self.assertEqual(analyzed["summary"]["visibility_losing_count"], 1)
        self.assertEqual(analyzed["summary"]["commercial_intent_pages_count"], 1)
        self.assertEqual(analyzed["summary"]["traffic_keywords_count"], 1)

    def test_existing_pipeline_compatibility_with_unverified_offers(self) -> None:
        """Garante que run_daily._pick_offer não retorna ofertas não verificadas."""
        self.assertIsNone(pick_verified_offer(self.repo_root, "kitchen"))
        fake_st = types.ModuleType("sentence_transformers")
        fake_st.SentenceTransformer = MagicMock()  # type: ignore[attr-defined]
        fake_st.util = MagicMock()  # type: ignore[attr-defined]
        fake_torch = types.ModuleType("torch")
        fake_torch.cuda = MagicMock()  # type: ignore[attr-defined]
        with patch.dict(sys.modules, {"sentence_transformers": fake_st, "torch": fake_torch}):
            from src.app.run_daily import _pick_offer

            self.assertIsNone(_pick_offer(self.repo_root, "home-organization"))


if __name__ == "__main__":
    unittest.main()
