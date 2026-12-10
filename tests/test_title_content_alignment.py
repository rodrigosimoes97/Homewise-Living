from __future__ import annotations

import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.app.content import ALLOWED_TAGS, generate_article
from src.app.editorial_audit import audit_article_html, run_editorial_audit
from src.app.editorial_brief import (
    BRIEF_REQUIRED_FIELDS,
    build_editorial_brief,
    decide_editorial_action,
    validate_editorial_brief,
)
from src.app.internal_links import detect_keyword_cannibalization, get_related_internal_links
from src.app.pinterest_seo import generate_triple_pins
from src.app.title_content_audit import (
    audit_title_content_consistency,
    validate_factual_and_safety,
    validate_pinterest_consistency,
)
from src.app.topics import Topic


def _build_complete_article_dict(
    title: str = "5 Small Pantry Storage Ideas for Tight Kitchens",
    slug: str = "small-pantry-storage-ideas-tight-kitchens",
    tag: str = "home-organization",
    primary_kw: str = "small pantry storage ideas",
    mode: str = "info",
    items_count: int = 5,
    include_small_spaces: bool = True,
    custom_html: str | None = None,
    custom_faq: list[dict[str, str]] | None = None,
) -> dict:
    space_phrase = (
        "in small apartments and narrow tight kitchens where compact 12-inch shelves matter"
        if include_small_spaces
        else "for sprawling mansion estates and large rooms with oversized banquet storage"
    )
    sections = []
    item_specs = [
        (
            "Door-Mounted Slim Racks for Pantry Doors",
            "Install a 4-inch-deep powder-coated steel rack over the back of your pantry door to hold foil rolls, wraps, and condiment bottles. "
            "This works because vertical door clearance stays otherwise unused. Check hollow-core door hinge strength first, or use non-damaging adhesive strips for rentals.",
        ),
        (
            "Clear Stackable Bins for Dry Goods",
            "Group pasta, rice, oats, and baking pouches inside modular BPA-free acrylic bins measuring 10 by 6 inches. "
            "Transparent walls let you verify inventory before grocery shopping, eliminating duplicate purchases. Avoid oversized totes on top shelves where heavy lifting feels awkward.",
        ),
        (
            "Tiered Turntables for Corner Shelves",
            "Place an 11-inch bamboo lazy Susan inside deep corners so cooking oils, vinegars, and sauces rotate forward effortlessly. "
            "Spinning trays prevent bottles from disappearing behind cereal boxes. Wipe wooden surfaces promptly after olive oil drips and use a silicone liner for grip.",
        ),
        (
            "Adjustable Tension Shelf Risers",
            "Double your vertical capacity between tall shelf brackets using expandable metal risers spaced 6 inches apart for canned beans and soup broths. "
            "Stepped elevations keep labels legible at a glance without carpentry. Verify load limits on particleboard ledges before stacking heavy glass jars.",
        ),
        (
            "Labeled Canvas Baskets for Backstock",
            "Tuck spare paper towels, coffee filters, and bulk tea boxes into breathable cotton-linen baskets with chalk-tag clips on upper rafters. "
            "Soft handles slide smoothly without scratching painted drywall. Leave a 2-inch finger gap above each hamper for quick retrieval.",
        ),
        (
            "Pull-Out Wire Drawers for Deep Cabinets",
            "Mount gliding steel baskets along lower cabinet rails so potatoes, onions, and small appliances roll out cleanly into natural light. "
            "Open mesh encourages airflow around produce instead of trapping moisture. Renters on a tighter budget can substitute freestanding rolling carts beside the fridge.",
        ),
        (
            "Magnetic Spice Strips for Narrow Walls",
            "Attach brushed stainless magnetic bars along unused interior wall strips to hold uniform 4-ounce glass spice tins neatly off countertops. "
            "Keeping dried herbs away from stove steam preserves flavor while freeing drawer space. Confirm magnet pull strength before hanging heavier ceramic shakers.",
        ),
    ]
    for idx in range(1, items_count + 1):
        heading, body_copy = item_specs[(idx - 1) % len(item_specs)]
        sections.append(
            f"<h2>{idx}. {heading}</h2>"
            f"<p>{body_copy} Adapting this approach {space_phrase} keeps everyday meal prep calm and predictable.</p>"
        )

    disclosure = "Disclosure: This page may contain affiliate links." if mode == "offer" else ""
    offer_block = (
        "<p>To organize dry goods cleanly, a verified <a href='https://www.amazon.com/dp/B000000000?tag=homewise-20'>OXO Good Grips POP Container Set</a> keeps flour and grains airtight.</p>"
        if mode == "offer"
        else ""
    )

    html = custom_html or (
        f"<p>Finding practical {primary_kw} {space_phrase} starts with measuring shelf clearances and grouping items by daily frequency. "
        "This guide shows how to maximize every inch of a compact pantry without clutter or wasted budget.</p>"
        + "".join(sections)
        + offer_block
        + "<div class='myth-fact'><div class='myth-header'>Common Dilemma</div>"
        "<div class='myth-body'>Buying random bins before measuring shelves causes wasted gaps.</div>"
        "<div class='fact-header'>Practical Solution</div>"
        "<div class='fact-body'>Measure width, height, and 12-inch depth first, then group items by zone.</div></div>"
        "<div class='quick-win'><h3>Practical Daily Action</h3>"
        "<p>Spend 5 minutes resetting your top pantry shelf and placing breakfast staples at eye level.</p></div>"
        "<blockquote>Consistent pantry zoning turns narrow storage alcoves into calm everyday systems.</blockquote>"
        "<p>Remember to store pantry cleaners separately from food containers for household safety, and keep these "
        f"{primary_kw} habits steady with a quick weekly check. Explore our "
        "<a href='#recent-1'>related home guide</a>, <a href='#recent-2'>practical organizing strategy</a>, "
        "<a href='#recent-3'>everyday design tip</a>, <a href='#recent-4'>room styling breakdown</a>, and "
        f"<a href='#recent-5'>explore more {tag} articles</a>.</p>"
        "<section class='scientific-sources'><h2>Helpful Resources & Guides</h2><ul>"
        "<li><a href='https://www.thespruce.com/search?q=pantry+organization' target='_blank' rel='noopener noreferrer'>The Spruce — Pantry Organization Guide</a></li>"
        "<li><a href='https://www.bhg.com/search?q=small+pantry+storage' target='_blank' rel='noopener noreferrer'>Better Homes & Gardens — Small Pantry Storage</a></li>"
        "</ul></section>"
        + disclosure
    )

    faq = custom_faq if custom_faq is not None else [
        {"question": "What is the best depth for small pantry shelves?", "answer": "A 10 to 12 inch shelf depth prevents jars from getting lost in the back."},
        {"question": "How do renters organize a small pantry without drilling?", "answer": "Use freestanding shelf risers, clear bins, and over-the-door tension racks."},
        {"question": "How often should you declutter a pantry?", "answer": "Do a quick 10-minute expiration check once a month before grocery shopping."},
    ]

    return {
        "title": title,
        "slug": slug,
        "meta_description": "Discover 5 practical small pantry storage ideas for tight kitchens with shelf measurements, smart bins, and renter-friendly tips.",
        "html": html,
        "image_query": "organized small kitchen pantry",
        "gallery_queries": [
            "clear pantry storage bins",
            "narrow kitchen shelf organizer",
            "labeled glass pantry jars",
        ],
        "pin_title": "5 Small Pantry Storage Ideas for Tight Kitchens",
        "pin_description": "Maximize narrow shelves with these 5 small pantry storage ideas, smart bins, and renter-friendly tips. Save this pin for your weekend reset!",
        "pin_keywords": "small pantry storage, pantry organization ideas, kitchen storage tips, narrow shelf hacks",
        "alt_text": "Organized small kitchen pantry with clear bins and wooden shelves",
        "tag": tag,
        "faq": faq,
        "pin_educational": {
            "pin_title": "How to Organize Small Pantry Shelves Step by Step",
            "pin_description": "Learn step-by-step small pantry storage ideas with 12-inch shelf zoning and labeled bins. Save this practical guide!",
            "pin_keywords": "small pantry storage, pantry organization guide, kitchen shelf ideas, tidy pantry tips",
        },
        "pin_problem_solution": {
            "pin_title": "Fix Narrow Pantry Clutter With 5 Smart Storage Zones",
            "pin_description": "Struggling with cramped pantry shelves? Use these 5 realistic storage solutions for small kitchens. Save for later!",
            "pin_keywords": "narrow pantry storage, pantry clutter fix, small kitchen storage, shelf dividers",
        },
        "pin_seo_search": {
            "pin_title": "5 Small Pantry Storage Ideas Worth Trying Today",
            "pin_description": "Explore 5 budget-friendly small pantry storage ideas using stackable bins and door racks. Save this kitchen checklist!",
            "pin_keywords": "small pantry storage ideas, pantry hacks, apartment kitchen storage, closet pantry tips",
        },
    }


class TestTitleContentAlignment(unittest.TestCase):
    def setUp(self) -> None:
        self.topic = Topic(
            slug="pantry-organization",
            name="Pantry Organization",
            angle="practical pantry systems for busy families",
            tag="home-organization",
        )

    def test_editorial_brief_structure_and_concept_separation(self) -> None:
        """Editorial Brief gera todos os 17 campos obrigatórios e separa topic, primary_keyword e title."""
        brief = build_editorial_brief(
            topic=self.topic,
            title_hint="5 Small Pantry Storage Ideas for Tight Kitchens",
            mode="info",
            offer=None,
        )
        for field in BRIEF_REQUIRED_FIELDS:
            self.assertIn(field, brief, f"Campo ausente no brief: {field}")

        self.assertEqual(brief["topic_name"], "Pantry Organization")
        self.assertNotEqual(brief["primary_keyword"], brief["title"])
        self.assertIn(brief["search_intent"], ("informational", "commercial_investigation", "transactional", "navigational"))
        self.assertEqual(len(brief["article_outline"]), 5)
        is_valid, issues = validate_editorial_brief(brief)
        self.assertTrue(is_valid, f"Brief válido falhou na validação: {issues}")

    def test_numerical_promise_fulfilled_vs_unfulfilled(self) -> None:
        """Promessa numérica cumprida é aprovada; não cumprida gera falha crítica e REJECTED."""
        brief = build_editorial_brief(self.topic, "5 Small Pantry Storage Ideas for Tight Kitchens", mode="info")
        good_post = _build_complete_article_dict(items_count=5)
        res_good = audit_title_content_consistency(good_post, brief=brief, mode="info")
        self.assertEqual(res_good["critical_failures"], [])
        self.assertIn(res_good["decision"], ("APPROVED", "APPROVED_WITH_WARNINGS"))
        self.assertGreaterEqual(res_good["consistency_score"], 80)

        short_post = _build_complete_article_dict(
            title="7 Small Pantry Storage Ideas for Tight Kitchens",
            items_count=4,
        )
        res_bad = audit_title_content_consistency(short_post, brief=brief, mode="info")
        self.assertEqual(res_bad["decision"], "REJECTED")
        self.assertTrue(any("7" in c and "4" in c for c in res_bad["critical_failures"]))

    def test_small_space_vs_large_room_mismatch_rejected(self) -> None:
        """Título focado em small spaces mas corpo focado em large rooms gera falha crítica."""
        brief = build_editorial_brief(self.topic, "5 Small Pantry Storage Ideas for Tight Kitchens", mode="info")
        mismatched = _build_complete_article_dict(
            title="5 Small Pantry Storage Ideas for Tight Kitchens",
            include_small_spaces=False,
        )
        res = audit_title_content_consistency(mismatched, brief=brief, mode="info")
        self.assertEqual(res["decision"], "REJECTED")
        self.assertTrue(
            any("small" in c.lower() or "large rooms" in c.lower() for c in res["critical_failures"])
        )

    def test_intro_alignment_and_irrelevant_headings_trigger_rejection(self) -> None:
        """Introdução fora do tema e cabeçalhos H2 irrelevantes disparam rejeição crítica."""
        brief = build_editorial_brief(self.topic, "How to Organize Small Pantry Shelves Step by Step", mode="info")
        bad_html = (
            "<p>Choosing luxury patio patio furniture and outdoor fireplace stones takes careful seasonal planning for gardens.</p>"
            "<h2>Outdoor Patio Fire Pits and Stone Pavers</h2><p>Place gravel beneath cedar chairs.</p>"
            "<h2>Swimming Pool Deck Lighting</h2><p>Mount solar lights near water features.</p>"
            "<h2>Garage Tire Rack Wall Anchors</h2><p>Store winter tires on steel brackets.</p>"
            "<div class='myth-fact'><div class='myth-header'>Common Dilemma</div><div class='myth-body'>A</div>"
            "<div class='fact-header'>Practical Solution</div><div class='fact-body'>B</div></div>"
            "<div class='quick-win'><h3>Practical Daily Action</h3><p>Wipe patio table.</p></div>"
            "<blockquote>Keep outdoor zones simple.</blockquote>"
            "<section class='scientific-sources'><h2>Helpful Resources & Guides</h2>"
            "<ul><li><a href='https://www.thespruce.com/search?q=patio'>The Spruce</a></li></ul></section>"
        )
        bad_post = _build_complete_article_dict(
            title="How to Organize Small Pantry Shelves Step by Step",
            custom_html=bad_html,
        )
        res = audit_title_content_consistency(bad_post, brief=brief, mode="info")
        self.assertEqual(res["decision"], "REJECTED")
        self.assertGreaterEqual(len(res["critical_failures"]), 2)

    def test_search_intent_mismatch_howto_and_faq_relevance(self) -> None:
        """Artigo how-to sem passos práticos falha; FAQ fora do tema reduz score de intenção."""
        brief = build_editorial_brief(self.topic, "How to Organize a Small Pantry Step by Step", mode="info")
        no_steps_html = (
            "<p>A small pantry is a nice feature for any apartment kitchen and pantry aesthetics matter deeply.</p>"
            "<h2>Pantry Aesthetics and Mood</h2><p>Warm tones look calm and inviting in kitchens.</p>"
            "<h2>Pantry Color Psychology</h2><p>Cream and sage tones look peaceful on walls.</p>"
            "<h2>Pantry Heritage Styles</h2><p>Vintage vibes feel charming in older homes.</p>"
            "<div class='myth-fact'><div class='myth-header'>Common Dilemma</div><div class='myth-body'>A</div>"
            "<div class='fact-header'>Practical Solution</div><div class='fact-body'>B</div></div>"
            "<div class='quick-win'><h3>Practical Daily Action</h3><p>Enjoy your pantry.</p></div>"
            "<blockquote>Calm homes feel great.</blockquote>"
            "<section class='scientific-sources'><h2>Helpful Resources & Guides</h2>"
            "<ul><li><a href='https://www.thespruce.com/search?q=pantry'>The Spruce</a></li></ul></section>"
        )
        post = _build_complete_article_dict(
            title="How to Organize a Small Pantry Step by Step",
            custom_html=no_steps_html,
            custom_faq=[
                {"question": "What grass grows best in Texas?", "answer": "Bermuda grass handles heat well."},
                {"question": "How often do cats sleep?", "answer": "Cats sleep 12 to 16 hours daily."},
                {"question": "When to prune roses?", "answer": "Prune in late winter."},
            ],
        )
        res = audit_title_content_consistency(post, brief=brief, mode="info")
        self.assertEqual(res["decision"], "REJECTED")
        self.assertTrue(any(i["code"] == "HOWTO_INTENT_MISMATCH" for i in res["issues"]))
        self.assertTrue(any(i["code"] == "IRRELEVANT_FAQ" for i in res["issues"]))

    def test_factual_safety_and_affiliate_rules(self) -> None:
        """Valida segurança doméstica (químicos em garrafa de água, plantas tóxicas) e regras de afiliado."""
        unsafe_post = _build_complete_article_dict()
        unsafe_post["html"] += "<p>Pour leftover bleach cleaner into an old water bottle for quick spraying.</p>"
        safety = validate_factual_and_safety(unsafe_post, mode="info")
        self.assertFalse(safety["passed"])
        self.assertTrue(any("food or beverage containers" in c for c in safety["critical_issues"]))

        # mode=info não pode conter link de afiliado ou disclosure
        leaky_info = _build_complete_article_dict(mode="offer")
        info_check = validate_factual_and_safety(leaky_info, mode="info")
        self.assertFalse(info_check["passed"])

        # mode=offer válido com produto verificado e disclosure
        verified_offer = {
            "product_id": "ho-oxo",
            "name": "OXO Good Grips POP Container Set",
            "link": "https://www.amazon.com/dp/B000000000?tag=homewise-20",
            "verified_price": 49.95,
        }
        valid_offer_post = _build_complete_article_dict(mode="offer")
        offer_check = validate_factual_and_safety(valid_offer_post, mode="offer", verified_offer=verified_offer)
        self.assertTrue(offer_check["passed"])

    def test_generate_article_preserves_json_schema_and_html_requirements(self) -> None:
        """generate_article preserva exatamente as 15 chaves JSON e os blocos HTML exigidos."""
        sample_payload = _build_complete_article_dict()
        mock_client = MagicMock()
        mock_client.generate_json.return_value = sample_payload

        result = generate_article(
            client=mock_client,
            topic=self.topic,
            title_hint="5 Small Pantry Storage Ideas for Tight Kitchens",
            mode="info",
            offer=None,
        )
        expected_keys = {
            "title", "slug", "meta_description", "html", "image_query",
            "gallery_queries", "pin_title", "pin_description", "pin_keywords",
            "alt_text", "tag", "faq", "pin_educational", "pin_problem_solution", "pin_seo_search",
        }
        self.assertTrue(expected_keys.issubset(result.keys()))
        self.assertIn(result["tag"], ALLOWED_TAGS)
        self.assertIn("class='myth-fact'", result["html"])
        self.assertIn("class='quick-win'", result["html"])
        self.assertIn("<blockquote>", result["html"])
        for n in range(1, 6):
            self.assertIn(f"#recent-{n}", result["html"])
        self.assertNotIn("Disclosure: This page may contain affiliate links.", result["html"])

    def test_rewrite_limit_and_pipeline_rejection_handling(self) -> None:
        """Pipeline tenta no máximo 2 reescritas direcionadas e rejeita sem publicar quando falhas críticas persistem."""
        fake_st = types.ModuleType("sentence_transformers")
        fake_st.SentenceTransformer = MagicMock()  # type: ignore[attr-defined]
        fake_st.util = MagicMock()  # type: ignore[attr-defined]
        fake_torch = types.ModuleType("torch")
        fake_torch.cuda = MagicMock()  # type: ignore[attr-defined]

        with patch.dict(sys.modules, {"sentence_transformers": fake_st, "torch": fake_torch}):
            from src.app.run_daily import MAX_REWRITE_ATTEMPTS, generate_and_validate_article_slot

            self.assertEqual(MAX_REWRITE_ATTEMPTS, 2)

            bad_draft = _build_complete_article_dict(
                title="7 Small Pantry Storage Ideas for Tight Kitchens",
                items_count=4,  # Faltam 3 itens prometidos
            )
            good_fix = _build_complete_article_dict(
                title="7 Small Pantry Storage Ideas for Tight Kitchens",
                items_count=7,
            )

            checker = MagicMock()
            checker.check_similarity.return_value = ("ALLOW", 0.25)

            brief = build_editorial_brief(self.topic, "7 Small Pantry Storage Ideas for Tight Kitchens", mode="info")

            with tempfile.TemporaryDirectory() as td:
                report_path = Path(td) / "editorial_audit.json"

                # Caso 1: Falha na 1ª tentativa, corrige na 1ª reescrita e aprova
                client_recovers = MagicMock()
                client_recovers.generate_json.side_effect = [bad_draft, good_fix]
                approved, audit_ok, rej_ok = generate_and_validate_article_slot(
                    client=client_recovers,
                    topic=self.topic,
                    title_hint=brief["title"],
                    mode="info",
                    offer=None,
                    editorial_brief=brief,
                    checker=checker,
                    audit_report_path=report_path,
                    use_semantic_audit=False,
                )
                self.assertIsNotNone(approved)
                self.assertEqual(rej_ok, "")
                self.assertEqual(client_recovers.generate_json.call_count, 2)
                self.assertIn(audit_ok["decision"], ("APPROVED", "APPROVED_WITH_WARNINGS"))

                # Caso 2: Falhas críticas persistem -> exatamente 1 geração + 2 reescritas (total 3) e rejeição
                client_always_fails = MagicMock()
                client_always_fails.generate_json.side_effect = [
                    dict(bad_draft),
                    dict(bad_draft),
                    dict(bad_draft),
                    dict(bad_draft),  # Extra caso chamasse além do limite
                ]
                rejected, audit_fail, rej_reason = generate_and_validate_article_slot(
                    client=client_always_fails,
                    topic=self.topic,
                    title_hint=brief["title"],
                    mode="info",
                    offer=None,
                    editorial_brief=brief,
                    checker=checker,
                    audit_report_path=report_path,
                    use_semantic_audit=False,
                )
                self.assertIsNone(rejected)
                self.assertEqual(client_always_fails.generate_json.call_count, 1 + MAX_REWRITE_ATTEMPTS)
                self.assertEqual(audit_fail["decision"], "REJECTED")
                self.assertTrue(rej_reason)

                saved_report = json.loads(report_path.read_text(encoding="utf-8"))
                self.assertEqual(len(saved_report["pipeline_recent_audits"]), 2)
                self.assertFalse(saved_report["pipeline_recent_audits"][0]["published"])
                self.assertEqual(saved_report["pipeline_recent_audits"][0]["final_decision"], "REJECTED")

    def test_editorial_action_cannibalization_internal_links_and_pinterest(self) -> None:
        """Valida decisão CREATE/UPDATE/SKIP, links internos contextuais e consistência do Pinterest."""
        existing = [
            {
                "slug": "pantry-organization-small-kitchens",
                "title": "Pantry Organization Guide for Small Kitchens",
                "description": "Practical shelf dividers, clear bins, and pantry zones for busy homes.",
                "tag": "home-organization",
                "url": "pantry-organization-small-kitchens",
            },
            {
                "slug": "generic-living-room-tips",
                "title": "Simple Home Living Tips and Everyday Ideas",
                "description": "Simple tips for living spaces.",
                "tag": "decor",
                "url": "generic-living-room-tips",
            },
        ]

        # SKIP quando artigo existente já cobre a mesma intenção
        skip_dec = decide_editorial_action(
            topic_name="Pantry Organization",
            primary_keyword="pantry organization guide",
            search_intent="informational",
            tag="home-organization",
            existing_posts=existing,
        )
        self.assertEqual(skip_dec["action"], "SKIP")

        # UPDATE quando há oportunidade no GSC para a página existente
        update_dec = decide_editorial_action(
            topic_name="Pantry Organization",
            primary_keyword="pantry organization guide",
            search_intent="informational",
            tag="home-organization",
            existing_posts=existing,
            gsc_signals={"available": True, "update_opportunities": [{"signal": "high_impression_low_ctr_articles"}]},
        )
        self.assertEqual(update_dec["action"], "UPDATE")

        # Detecção de canibalização
        cann = detect_keyword_cannibalization(
            title="Pantry Organization Guide for Compact Homes",
            primary_keyword="pantry organization guide",
            search_intent="informational",
            tag="home-organization",
            existing_posts=existing,
        )
        self.assertTrue(cann["has_cannibalization"])

        # Links internos priorizam mesma categoria/tópico em vez de palavras genéricas
        links = get_related_internal_links(
            post_content="Organize narrow pantry shelves with bins.",
            all_posts=existing,
            current_slug="new-pantry-post",
            limit=2,
            current_tag="home-organization",
            current_title="5 Small Pantry Storage Ideas",
            primary_keyword="small pantry storage ideas",
        )
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["slug"], "pantry-organization-small-kitchens")

        # Pinterest não promete 15 itens quando o artigo entrega apenas 5
        post_5 = _build_complete_article_dict(items_count=5)
        post_5["pin_seo_search"]["pin_title"] = "15 Amazing Pantry Hacks You Must See Right Now"
        pins = generate_triple_pins(self.topic, post_5)
        seo_pin = [p for p in pins if p["pin_type"] == "seo_search"][0]
        self.assertNotIn("15", seo_pin["pin_title"])

        pin_consistency = validate_pinterest_consistency(post_5)
        self.assertFalse(pin_consistency["consistent"])

    def test_editorial_audit_report_includes_consistency_fields(self) -> None:
        """editorial_audit.py inclui todos os campos de consistência exigidos na seção 13."""
        with tempfile.TemporaryDirectory() as td:
            docs_dir = Path(td) / "docs"
            docs_dir.mkdir(parents=True)
            report_path = Path(td) / "generated" / "reports" / "editorial_audit.json"

            post = _build_complete_article_dict(items_count=5)
            html_page = (
                f"<html><head><title>{post['title']} | Homewise Living</title></head>"
                f"<body><h1>{post['title']}</h1>"
                f"<!-- ARTICLE_BODY_START -->{post['html']}<!-- ARTICLE_BODY_END --></body></html>"
            )
            (docs_dir / f"{post['slug']}.html").write_text(html_page, encoding="utf-8")
            (docs_dir / "posts.json").write_text(
                json.dumps([{"slug": post["slug"], "title": post["title"], "tag": post["tag"]}]),
                encoding="utf-8",
            )

            report = run_editorial_audit(docs_dir=docs_dir, report_path=report_path)
            self.assertTrue(report_path.exists())
            entry = report["articles"][0]
            for required_key in (
                "article_slug",
                "article_title",
                "primary_keyword",
                "search_intent",
                "consistency_score",
                "scoring_dimensions",
                "critical_failures",
                "warnings",
                "suggested_corrections",
                "final_decision",
            ):
                self.assertIn(required_key, entry)


if __name__ == "__main__":
    unittest.main()
