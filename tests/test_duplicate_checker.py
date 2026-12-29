from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.app.duplicate_checker import (
    DuplicateChecker,
    audit_existing_duplicates,
    compute_title_similarity,
    normalize_slug,
    normalize_title,
    remove_slug_from_index_file,
)
from src.app.topics import Topic, pick_topic


class TestDuplicateChecker(unittest.TestCase):
    def test_slug_and_title_exact_and_near_duplicate_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            idx_path = Path(td) / "content_index.json"
            existing_posts = [
                {
                    "slug": "7-smart-closet-storage-ideas",
                    "title": "7 Smart Closet Storage Ideas for Small Bedrooms",
                }
            ]
            checker = DuplicateChecker(index_path=idx_path, load_model=False)

            # 1. Slug duplicado
            res_slug = checker.check_candidate(
                title="Completely Different Title About Laundry",
                meta_description="Laundry tips",
                html_content="<p>Laundry text</p>",
                slug="7-smart-closet-storage-ideas",
                existing_posts=existing_posts,
            )
            self.assertEqual(res_slug["status"], "BLOCK")
            self.assertEqual(res_slug["layer"], "slug")

            # 2. Título normalizado exato (número diferente)
            res_exact = checker.check_candidate(
                title="5 Smart Closet Storage Ideas for Small Bedrooms",
                meta_description="Closet tips",
                html_content="<p>Closet text</p>",
                slug="5-smart-closet-storage-ideas",
                existing_posts=existing_posts,
            )
            self.assertEqual(res_exact["status"], "BLOCK")
            self.assertEqual(res_exact["layer"], "title_exact")

            # 3. Título quase idêntico
            res_near = checker.check_candidate(
                title="Smart Closet Storage Solutions for Small Bedrooms",
                meta_description="Closet tips",
                html_content="<p>Closet text</p>",
                slug="closet-storage-solutions-small-bedrooms",
                existing_posts=existing_posts,
            )
            self.assertIn(res_near["status"], {"BLOCK", "REWRITE"})

            # 4. Título totalmente distinto
            res_ok = checker.check_candidate(
                title="How to Build a Raised Herb Garden on a Balcony",
                meta_description="Balcony herbs",
                html_content="<p>Herb gardening text</p>",
                slug="raised-herb-garden-balcony",
                existing_posts=existing_posts,
            )
            self.assertEqual(res_ok["status"], "ALLOW")

    def test_title_similarity_normalization(self) -> None:
        self.assertEqual(
            normalize_title("7 Smart Patio Ideas!"),
            normalize_title("5 Smart Patio Ideas"),
        )
        self.assertEqual(normalize_slug("/My-Post.HTML"), "my-post")
        sim = compute_title_similarity(
            "7 Smart Closet Storage Ideas",
            "5 Smart Closet Storage Ideas",
        )
        self.assertEqual(sim["exact"], 1.0)

    def test_index_sync_and_remove_slug(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            idx_path = Path(td) / "content_index.json"
            idx_path.write_text(
                json.dumps([
                    {"slug": "keep-me", "title": "Keep Me", "embedding": [1.0, 0.0]},
                    {"slug": "delete-me", "title": "Delete Me", "embedding": [0.0, 1.0]},
                ]),
                encoding="utf-8",
            )
            self.assertTrue(remove_slug_from_index_file(idx_path, "delete-me"))
            data = json.loads(idx_path.read_text(encoding="utf-8"))
            self.assertEqual([item["slug"] for item in data], ["keep-me"])

            # sync_with_posts remove fantasmas
            idx_path.write_text(
                json.dumps([
                    {"slug": "keep-me", "title": "Keep Me", "embedding": [1.0, 0.0]},
                    {"slug": "ghost-post", "title": "Ghost", "embedding": [0.5, 0.5]},
                ]),
                encoding="utf-8",
            )
            checker = DuplicateChecker(index_path=idx_path, load_model=False)
            removed = checker.sync_with_posts([{"slug": "keep-me", "title": "Keep Me"}])
            self.assertEqual(removed, 1)
            self.assertEqual([item["slug"] for item in checker.index], ["keep-me"])

    def test_add_to_index_is_idempotent_by_slug(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            idx_path = Path(td) / "content_index.json"
            checker = DuplicateChecker(index_path=idx_path, load_model=False)
            fake_model = MagicMock()
            fake_vec = MagicMock()
            fake_vec.tolist.return_value = [0.1, 0.2, 0.3]
            fake_model.encode.return_value = fake_vec
            checker.model = fake_model

            checker.add_to_index("Title One", "post-one", "Meta", "<p>Body</p>")
            checker.add_to_index("Title One Updated", "post-one", "Meta 2", "<p>Body 2</p>")
            self.assertEqual(len(checker.index), 1)
            self.assertEqual(checker.index[0]["title"], "Title One Updated")

    def test_pick_topic_skips_exhausted_tags(self) -> None:
        topic = pick_topic(
            recent_topics=[],
            recent_tags=[],
            tag_counts={"pets": 1, "garden": 4, "kitchen": 5, "decor": 10, "home-organization": 7, "home-office": 4},
            excluded_slugs=set(),
            topic_rotation={},
            excluded_tags={"pets"},
        )
        self.assertNotEqual(topic.tag, "pets")
        self.assertEqual(topic.tag, "garden")

    def test_generate_slot_defer_index_and_slug_block(self) -> None:
        from src.app.run_daily import generate_and_validate_article_slot

        with tempfile.TemporaryDirectory() as td:
            idx_path = Path(td) / "content_index.json"
            checker = DuplicateChecker(index_path=idx_path, load_model=False)
            topic = Topic("patio-lighting", "Patio Lighting", "warm outdoor lighting", "garden")
            brief = {
                "topic_name": topic.name,
                "primary_keyword": "patio lighting ideas",
                "search_intent": "informational",
                "article_type": "ideas_and_inspiration",
                "title": "5 Patio Lighting Ideas for Cozy Evenings",
                "must_cover": ["string lights", "solar lanterns"],
                "must_avoid": [],
                "suggested_word_range": {"min": 700, "max": 1200},
            }
            fake_post = {
                "slug": "existing-patio-lighting",
                "title": "5 Patio Lighting Ideas for Cozy Evenings",
                "meta_description": "Practical patio lighting tips.",
                "html": "<p>Lighting guide.</p>",
                "tag": "garden",
            }
            fake_audit = {
                "consistency_score": 95,
                "decision": "APPROVED",
                "critical_failures": [],
            }
            with patch("src.app.run_daily.generate_article", return_value=fake_post), \
                 patch("src.app.run_daily._validate_quality", return_value=(True, "ok")), \
                 patch("src.app.run_daily.validate_factual_and_safety", return_value={"passed": True, "critical_issues": []}), \
                 patch("src.app.run_daily.audit_title_content_consistency", return_value=fake_audit):
                post, _, reason = generate_and_validate_article_slot(
                    client=MagicMock(),
                    topic=topic,
                    title_hint=topic.name,
                    mode="info",
                    offer=None,
                    editorial_brief=brief,
                    checker=checker,
                    use_semantic_audit=False,
                    existing_posts=[{"slug": "existing-patio-lighting", "title": "Old Patio Lighting Guide"}],
                    defer_index=True,
                )
            self.assertIsNone(post)
            self.assertIn("Slug já existente", reason)
            self.assertEqual(len(checker.index), 0)

    def test_audit_existing_duplicates_runs_on_repo_data(self) -> None:
        report = audit_existing_duplicates(
            posts_path=Path("docs/posts.json"),
            index_path=Path("generated/content_index.json"),
        )
        self.assertEqual(report["duplicate_slugs"], [])
        self.assertEqual(report["duplicate_titles"], [])
        self.assertEqual(report["stale_index_slugs"], [])
        self.assertEqual(report["missing_from_index"], [])


if __name__ == "__main__":
    unittest.main()
