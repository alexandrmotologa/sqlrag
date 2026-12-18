"""Deterministic 384-dimensional vector embeddings and cosine similarity helpers."""

from __future__ import annotations

import hashlib
import math
import re

VECTOR_DIM = 384

_CONCEPT_CLUSTERS: dict[str, tuple[str, ...]] = {
    "sla_breach": ("sla", "credit", "penalty", "remedy", "breach", "compensation", "entitled"),
    "p1_outage": ("p1", "priority", "outage", "incident", "downtime", "degradation", "critical"),
    "billing_invoice": ("invoice", "billing", "payment", "overdue", "open", "grace", "net", "eur"),
    "renewal_term": ("renewal", "renew", "auto", "notice", "termination", "cancel", "subscription"),
    "force_majeure": ("force", "majeure", "maintenance", "exclusion", "approval", "finance", "claim"),
    "region_de": ("german", "germany", "de", "frankfurt", "munich", "hamburg", "rhein", "bavaria"),
}


def _tokenize(text: str) -> list[str]:
    lowered = text.lower()
    tokens = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)?", lowered)
    return tokens


def embed_text(text: str) -> list[float]:
    """Build a normalized 384-dim feature-hashed embedding vector."""
    vec = [0.0] * VECTOR_DIM
    tokens = _tokenize(text)
    if not tokens:
        vec[0] = 1.0
        return vec

    features: list[tuple[str, float]] = []
    for idx, tok in enumerate(tokens):
        features.append((f"u:{tok}", 1.4))
        if idx + 1 < len(tokens):
            features.append((f"b:{tok}_{tokens[idx + 1]}", 1.1))
        if len(tok) >= 4:
            for j in range(len(tok) - 2):
                features.append((f"c:{tok[j:j + 3]}", 0.35))

    token_set = set(tokens)
    for cluster_name, keywords in _CONCEPT_CLUSTERS.items():
        overlap = sum(1 for kw in keywords if kw in token_set)
        if overlap > 0:
            features.append((f"concept:{cluster_name}", 2.2 * overlap))

    for feat, weight in features:
        digest = hashlib.sha256(feat.encode("utf-8")).digest()
        bucket = int.from_bytes(digest[:4], "big") % VECTOR_DIM
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[bucket] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        vec[0] = 1.0
        return vec
    return [round(v / norm, 6) for v in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute exact cosine similarity between two equal-length vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a <= 1e-12 or norm_b <= 1e-12:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


def format_pgvector(vec: list[float]) -> str:
    """Serialize float vector into pgvector literal string '[0.1,0.2,...]'."""
    return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"


def chunk_markdown_document(text: str, max_chars: int = 550) -> list[tuple[str, str]]:
    """Split a Markdown contract into (section_ref, content) chunks."""
    sections: list[tuple[str, str]] = []
    current_heading = "Section 1 - General Terms"
    buf: list[str] = []

    def _flush() -> None:
        nonlocal buf
        joined = "\n".join(line.strip() for line in buf if line.strip()).strip()
        if not joined:
            buf = []
            return
        if len(joined) <= max_chars:
            sections.append((current_heading, joined))
        else:
            start = 0
            part = 1
            while start < len(joined):
                piece = joined[start : start + max_chars].strip()
                if piece:
                    ref = current_heading if part == 1 else f"{current_heading} (Part {part})"
                    sections.append((ref, piece))
                start += max_chars - 60
                part += 1
        buf = []

    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            _flush()
            current_heading = stripped.lstrip("#").strip()[:120] or current_heading
        elif not stripped:
            _flush()
        else:
            buf.append(stripped)

    _flush()
    return sections
