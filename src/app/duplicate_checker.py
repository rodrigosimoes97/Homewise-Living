from __future__ import annotations

import json
import logging
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

LOG = logging.getLogger(__name__)

# Thresholds semânticos (embeddings) e lexicais (títulos)
EMBEDDING_BLOCK_THRESHOLD = 0.82
EMBEDDING_REWRITE_THRESHOLD = 0.68
TITLE_BLOCK_JACCARD = 0.80
TITLE_BLOCK_SEQUENCE = 0.88
TITLE_REWRITE_JACCARD = 0.60

_TITLE_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "best", "but", "by", "can",
    "easy", "for", "from", "guide", "home", "homes", "how", "ideas", "in",
    "into", "is", "it", "just", "make", "modern", "more", "new", "of", "on",
    "or", "our", "practical", "quick", "simple", "smart", "so", "that", "the",
    "their", "these", "this", "tips", "to", "top", "try", "up", "ways", "will",
    "with", "worth", "you", "your",
}


def normalize_slug(slug: str) -> str:
    clean = (slug or "").strip().lower().replace(".html", "").lstrip("/")
    clean = re.sub(r"[^a-z0-9]+", "-", clean)
    return re.sub(r"-+", "-", clean).strip("-")


def normalize_title(title: str) -> str:
    """Normaliza título removendo pontuação, números iniciais e stopwords de ruído."""
    low = (title or "").lower()
    low = re.sub(r"['’`\"“”]", "", low)
    low = re.sub(r"[^a-z0-9\s]+", " ", low)
    tokens = [tok for tok in low.split() if tok and not tok.isdigit()]
    return " ".join(tokens)


def extract_title_tokens(title: str) -> set[str]:
    norm = normalize_title(title)
    return {
        tok for tok in norm.split()
        if len(tok) >= 3 and tok not in _TITLE_STOPWORDS
    }


def compute_title_similarity(title_a: str, title_b: str) -> dict[str, float]:
    """Calcula similaridade normalizada exata, SequenceMatcher e Jaccard de tokens."""
    norm_a = normalize_title(title_a)
    norm_b = normalize_title(title_b)
    if not norm_a or not norm_b:
        return {"exact": 0.0, "sequence": 0.0, "jaccard": 0.0, "combined": 0.0}

    if norm_a == norm_b:
        return {"exact": 1.0, "sequence": 1.0, "jaccard": 1.0, "combined": 1.0}

    seq_ratio = SequenceMatcher(None, norm_a, norm_b).ratio()
    tok_a = extract_title_tokens(title_a)
    tok_b = extract_title_tokens(title_b)
    if tok_a and tok_b:
        jaccard = len(tok_a & tok_b) / max(len(tok_a | tok_b), 1)
    else:
        jaccard = 0.0

    combined = max(seq_ratio, jaccard)
    return {
        "exact": 0.0,
        "sequence": round(seq_ratio, 4),
        "jaccard": round(jaccard, 4),
        "combined": round(combined, 4),
    }


def remove_slug_from_index_file(index_path: Path, slug: str) -> bool:
    """Remove um slug de content_index.json sem precisar carregar o modelo ML."""
    target = normalize_slug(slug)
    if not target or not index_path.exists():
        return False
    try:
        raw = json.loads(index_path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return False
        kept = [item for item in raw if normalize_slug(str(item.get("slug") or "")) != target]
        if len(kept) == len(raw):
            return False
        index_path.write_text(json.dumps(kept, indent=2, ensure_ascii=False), encoding="utf-8")
        return True
    except Exception as exc:
        LOG.error("Error removing slug '%s' from %s: %s", slug, index_path, exc)
        return False


class DuplicateChecker:
    def __init__(
        self,
        index_path: Path,
        model_name: str = "all-MiniLM-L6-v2",
        *,
        load_model: bool = True,
    ):
        self.index_path = Path(index_path)
        self.model_name = model_name
        self.model: Any = None
        self.last_match: dict[str, Any] = {}
        if load_model:
            from sentence_transformers import SentenceTransformer
            import torch

            device = "cuda" if torch.cuda.is_available() else "cpu"
            self.model = SentenceTransformer(model_name, device=device)
        self.index: list[dict[str, Any]] = self._load_index()

    def _load_index(self) -> list[dict[str, Any]]:
        """Loads the content index from a JSON file."""
        if self.index_path.exists():
            try:
                data = json.loads(self.index_path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    return list(data.values()) if data else []
                return []
            except Exception as e:
                LOG.error("Error loading index from %s: %s", self.index_path, e)
                return []
        return []

    def _save_index(self) -> None:
        """Saves the content index to a JSON file."""
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.index_path.write_text(
                json.dumps(self.index, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception as e:
            LOG.error("Error saving index to %s: %s", self.index_path, e)

    def _strip_html(self, html_content: str) -> str:
        """Strips HTML tags and returns clean text content."""
        soup = BeautifulSoup(html_content or "", "html.parser")
        for script_or_style in soup(["script", "style"]):
            script_or_style.decompose()
        return soup.get_text(separator=" ", strip=True)

    def _known_entries(
        self, existing_posts: list[dict[str, Any]] | None = None
    ) -> list[dict[str, str]]:
        """Mescla entradas do índice com posts.json para checagem de slug/título."""
        merged: list[dict[str, str]] = []
        seen_slugs: set[str] = set()
        for source in (self.index, existing_posts or []):
            for item in source:
                if not isinstance(item, dict):
                    continue
                slug = normalize_slug(str(item.get("slug") or item.get("url") or ""))
                title = str(item.get("title") or "").strip()
                if not slug and not title:
                    continue
                key = slug or normalize_title(title)
                if key in seen_slugs:
                    continue
                seen_slugs.add(key)
                merged.append({"slug": slug, "title": title})
        return merged

    def check_candidate(
        self,
        title: str,
        meta_description: str,
        html_content: str,
        slug: str = "",
        existing_posts: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Verifica duplicidade em camadas:
        1. Slug exato normalizado
        2. Título normalizado exato / quase-idêntico (SequenceMatcher + Jaccard)
        3. Similaridade semântica de conteúdo via embeddings (all-MiniLM-L6-v2)
        """
        cand_slug = normalize_slug(slug)
        cand_title = (title or "").strip()
        known = self._known_entries(existing_posts)

        if not known:
            result = {
                "status": "ALLOW",
                "score": 0.0,
                "layer": "empty",
                "matched_slug": "",
                "matched_title": "",
                "reason": "",
            }
            self.last_match = result
            return result

        # ── Camada 1: Slug exato ──────────────────────────────────────────────
        if cand_slug:
            for item in known:
                if item["slug"] and item["slug"] == cand_slug:
                    result = {
                        "status": "BLOCK",
                        "score": 1.0,
                        "layer": "slug",
                        "matched_slug": item["slug"],
                        "matched_title": item["title"],
                        "reason": f"Slug já existente: '{item['slug']}'",
                    }
                    self.last_match = result
                    return result

        # ── Camada 2: Título exato ou muito parecido ──────────────────────────
        best_title_hit: dict[str, Any] | None = None
        best_title_score = 0.0
        for item in known:
            if not item["title"] or not cand_title:
                continue
            sim = compute_title_similarity(cand_title, item["title"])
            if sim["exact"] >= 1.0:
                result = {
                    "status": "BLOCK",
                    "score": 1.0,
                    "layer": "title_exact",
                    "matched_slug": item["slug"],
                    "matched_title": item["title"],
                    "reason": f"Título idêntico ao post '{item['slug']}' ('{item['title']}')",
                }
                self.last_match = result
                return result
            if (
                sim["jaccard"] >= TITLE_BLOCK_JACCARD
                or sim["sequence"] >= TITLE_BLOCK_SEQUENCE
            ):
                score = max(sim["jaccard"], sim["sequence"])
                if score > best_title_score:
                    best_title_score = score
                    best_title_hit = {
                        "status": "BLOCK",
                        "score": round(score, 4),
                        "layer": "title_similar",
                        "matched_slug": item["slug"],
                        "matched_title": item["title"],
                        "reason": (
                            f"Título muito parecido com '{item['slug']}' "
                            f"(jaccard={sim['jaccard']:.2f}, seq={sim['sequence']:.2f})"
                        ),
                    }
            elif sim["jaccard"] >= TITLE_REWRITE_JACCARD and sim["jaccard"] > best_title_score:
                best_title_score = sim["jaccard"]
                best_title_hit = {
                    "status": "REWRITE",
                    "score": round(sim["jaccard"], 4),
                    "layer": "title_overlap",
                    "matched_slug": item["slug"],
                    "matched_title": item["title"],
                    "reason": (
                        f"Título com sobreposição moderada com '{item['slug']}' "
                        f"(jaccard={sim['jaccard']:.2f})"
                    ),
                }

        if best_title_hit and best_title_hit["status"] == "BLOCK":
            self.last_match = best_title_hit
            return best_title_hit

        # ── Camada 3: Similaridade semântica do conteúdo (embeddings) ─────────
        max_similarity = 0.0
        matched_item: dict[str, Any] = {}
        if self.model is not None and self.index:
            try:
                import torch
                from sentence_transformers import util

                text_to_embed = f"{cand_title} {meta_description} {self._strip_html(html_content)}"
                new_embedding = self.model.encode(text_to_embed, convert_to_tensor=True)

                valid_items = [
                    item for item in self.index
                    if isinstance(item.get("embedding"), list) and item["embedding"]
                ]
                if valid_items:
                    emb_dim = len(new_embedding)
                    dim_matched = [
                        item for item in valid_items if len(item["embedding"]) == emb_dim
                    ]
                    if dim_matched:
                        existing_embeddings = torch.tensor(
                            [item["embedding"] for item in dim_matched],
                            dtype=new_embedding.dtype,
                        ).to(new_embedding.device)
                        similarities = util.cos_sim(new_embedding, existing_embeddings)[0]
                        best_idx = int(torch.argmax(similarities).item())
                        max_similarity = float(similarities[best_idx].item())
                        matched_item = dim_matched[best_idx]
            except Exception as exc:
                LOG.error("Error during similarity comparison: %s", exc)

        if max_similarity >= EMBEDDING_BLOCK_THRESHOLD:
            result = {
                "status": "BLOCK",
                "score": round(max_similarity, 4),
                "layer": "embedding",
                "matched_slug": str(matched_item.get("slug") or ""),
                "matched_title": str(matched_item.get("title") or ""),
                "reason": (
                    f"Conteúdo muito semelhante a '{matched_item.get('slug', '')}' "
                    f"(similaridade semântica: {max_similarity * 100:.1f}%)"
                ),
            }
            self.last_match = result
            return result

        if max_similarity >= EMBEDDING_REWRITE_THRESHOLD:
            result = {
                "status": "REWRITE",
                "score": round(max_similarity, 4),
                "layer": "embedding",
                "matched_slug": str(matched_item.get("slug") or ""),
                "matched_title": str(matched_item.get("title") or ""),
                "reason": (
                    f"Conteúdo próximo de '{matched_item.get('slug', '')}' "
                    f"(similaridade semântica: {max_similarity * 100:.1f}%)"
                ),
            }
            self.last_match = result
            return result

        if best_title_hit:
            self.last_match = best_title_hit
            return best_title_hit

        result = {
            "status": "ALLOW",
            "score": round(max(max_similarity, best_title_score), 4),
            "layer": "embedding" if self.model is not None else "lexical",
            "matched_slug": str(matched_item.get("slug") or ""),
            "matched_title": str(matched_item.get("title") or ""),
            "reason": "",
        }
        self.last_match = result
        return result

    def check_similarity(
        self,
        title: str,
        meta_description: str,
        html_content: str,
        slug: str = "",
        existing_posts: list[dict[str, Any]] | None = None,
    ) -> tuple[str, float]:
        """
        Compares new content against the index using slug, title, and semantic similarity.
        Returns (status, similarity_score).
        """
        res = self.check_candidate(
            title=title,
            meta_description=meta_description,
            html_content=html_content,
            slug=slug,
            existing_posts=existing_posts,
        )
        return str(res["status"]), float(res["score"])

    def add_to_index(
        self,
        title: str,
        slug: str,
        meta_description: str,
        html_content: str,
        keywords: list[str] | None = None,
    ) -> None:
        """Adds or updates content in the index (idempotente por slug)."""
        if self.model is None:
            raise RuntimeError("Embedding model not loaded; cannot compute new embedding.")
        text_to_embed = f"{title} {meta_description} {self._strip_html(html_content)}"
        embedding = self.model.encode(text_to_embed).tolist()
        norm_slug = normalize_slug(slug)

        entry = {
            "title": title,
            "slug": slug,
            "keywords": keywords or [],
            "embedding": embedding,
        }
        for i, existing in enumerate(self.index):
            if normalize_slug(str(existing.get("slug") or "")) == norm_slug and norm_slug:
                self.index[i] = entry
                self._save_index()
                LOG.info("Updated indexed post: %s (Total: %d)", slug, len(self.index))
                return

        self.index.append(entry)
        self._save_index()
        LOG.info("Indexed post: %s (Total: %d)", slug, len(self.index))

    def remove_from_index(self, slug: str) -> bool:
        target = normalize_slug(slug)
        if not target:
            return False
        kept = [item for item in self.index if normalize_slug(str(item.get("slug") or "")) != target]
        if len(kept) == len(self.index):
            return False
        self.index = kept
        self._save_index()
        LOG.info("Removed post from index: %s (Total: %d)", slug, len(self.index))
        return True

    def sync_with_posts(self, existing_posts: list[dict[str, Any]]) -> int:
        """Remove do índice slugs que não existem mais em posts.json (evita fantasmas)."""
        if not existing_posts:
            return 0
        valid_slugs = {
            normalize_slug(str(p.get("slug") or p.get("url") or ""))
            for p in existing_posts
            if isinstance(p, dict)
        }
        valid_slugs.discard("")
        kept = [
            item for item in self.index
            if normalize_slug(str(item.get("slug") or "")) in valid_slugs
        ]
        removed = len(self.index) - len(kept)
        if removed > 0:
            self.index = kept
            self._save_index()
            LOG.info("Synced content index: removed %d stale entries (Total: %d)", removed, len(self.index))
        return removed


def audit_existing_duplicates(
    posts_path: Path,
    index_path: Path | None = None,
    embedding_threshold: float = EMBEDDING_REWRITE_THRESHOLD,
) -> dict[str, Any]:
    """Audita posts.json e content_index.json (somente leitura) em busca de duplicados."""
    posts = json.loads(posts_path.read_text(encoding="utf-8")) if posts_path.exists() else []
    slug_counts: dict[str, int] = {}
    title_counts: dict[str, list[str]] = {}
    for p in posts:
        s = normalize_slug(str(p.get("slug") or ""))
        if s:
            slug_counts[s] = slug_counts.get(s, 0) + 1
        nt = normalize_title(str(p.get("title") or ""))
        if nt:
            title_counts.setdefault(nt, []).append(s)

    duplicate_slugs = [s for s, c in slug_counts.items() if c > 1]
    duplicate_titles = [slugs for slugs in title_counts.values() if len(slugs) > 1]

    similar_title_pairs: list[dict[str, Any]] = []
    for i in range(len(posts)):
        for j in range(i + 1, len(posts)):
            sim = compute_title_similarity(
                str(posts[i].get("title") or ""),
                str(posts[j].get("title") or ""),
            )
            if sim["jaccard"] >= TITLE_REWRITE_JACCARD or sim["sequence"] >= TITLE_BLOCK_SEQUENCE:
                similar_title_pairs.append({
                    "a": posts[i].get("slug"),
                    "b": posts[j].get("slug"),
                    "jaccard": sim["jaccard"],
                    "sequence": sim["sequence"],
                })

    similar_embedding_pairs: list[dict[str, Any]] = []
    stale_index_slugs: list[str] = []
    missing_from_index: list[str] = []
    if index_path and index_path.exists():
        import numpy as np

        idx = json.loads(index_path.read_text(encoding="utf-8"))
        p_slugs = {normalize_slug(str(p.get("slug") or "")) for p in posts}
        i_slugs = {normalize_slug(str(x.get("slug") or "")) for x in idx}
        stale_index_slugs = sorted(i_slugs - p_slugs)
        missing_from_index = sorted(p_slugs - i_slugs)

        valid = [x for x in idx if isinstance(x.get("embedding"), list) and x["embedding"]]
        if len(valid) >= 2:
            embs = np.array([x["embedding"] for x in valid], dtype=float)
            norms = np.linalg.norm(embs, axis=1, keepdims=True)
            embs_n = embs / np.clip(norms, 1e-12, None)
            sim_mat = embs_n @ embs_n.T
            for i in range(len(valid)):
                for j in range(i + 1, len(valid)):
                    score = float(sim_mat[i, j])
                    if score >= embedding_threshold:
                        similar_embedding_pairs.append({
                            "a": valid[i].get("slug"),
                            "b": valid[j].get("slug"),
                            "similarity": round(score, 4),
                        })
            similar_embedding_pairs.sort(key=lambda x: x["similarity"], reverse=True)

    return {
        "total_posts": len(posts),
        "duplicate_slugs": duplicate_slugs,
        "duplicate_titles": duplicate_titles,
        "similar_title_pairs": similar_title_pairs,
        "similar_embedding_pairs": similar_embedding_pairs,
        "stale_index_slugs": stale_index_slugs,
        "missing_from_index": missing_from_index,
    }


def main() -> None:
    report = audit_existing_duplicates(
        posts_path=Path("docs/posts.json"),
        index_path=Path("generated/content_index.json"),
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
