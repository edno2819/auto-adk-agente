from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)


class ExamVectorStore:
    """Índice FAISS sobre a base de exames fictícios.

    Carrega os exames do JSON, gera embeddings com Sentence-Transformers
    e indexa vetorialmente para busca semântica por similaridade.
    """

    def __init__(
        self,
        data_path: Path,
        model_name: str,
        index_type: str = "flat_ip",
    ) -> None:
        self._lock = threading.RLock()
        self._data_path = Path(data_path)
        self._model_name = model_name
        self._index_type = index_type

        self._exams: list[dict[str, Any]] = []
        self._code_index: dict[str, int] = {}
        self._model: SentenceTransformer | None = None
        self._index: faiss.Index | None = None

        self._load()

    def _load(self) -> None:
        logger.info("Carregando base de exames de %s", self._data_path)
        with self._data_path.open(encoding="utf-8") as f:
            self._exams = json.load(f)

        if not self._exams:
            raise RuntimeError(
                "Base de exames vazia — abortando inicialização.")

        self._code_index = {e["code"].upper(): i for i,
                            e in enumerate(self._exams)}

        logger.info("Carregando modelo de embeddings: %s", self._model_name)
        self._model = SentenceTransformer(self._model_name)

        texts = [self._to_searchable(e) for e in self._exams]
        logger.info("Gerando embeddings para %d exames", len(texts))
        embeddings = self._model.encode(
            texts,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        ).astype("float32")

        dim = embeddings.shape[1]
        if self._index_type == "flat_l2":
            self._index = faiss.IndexFlatL2(dim)
        else:
            self._index = faiss.IndexFlatIP(dim)
        self._index.add(embeddings)

        logger.info(
            "Índice FAISS pronto — tipo=%s, dim=%d, total=%d",
            self._index_type,
            dim,
            self._index.ntotal,
        )

    @staticmethod
    def _to_searchable(exam: dict[str, Any]) -> str:
        parts: list[str] = [exam.get("name", "")]
        synonyms = exam.get("synonyms") or []
        if synonyms:
            parts.append(" ".join(synonyms))
        if category := exam.get("category"):
            parts.append(category)
        return " | ".join(p for p in parts if p)

    def _encode_query(self, query: str) -> np.ndarray:
        assert self._model is not None
        return self._model.encode(
            [query],
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        ).astype("float32")

    def search(self, query: str, top_k: int = 5) -> list[dict[str, Any]]:
        """Busca semântica por nome de exame. Retorna top_k matches ordenados."""
        if not query or not query.strip():
            return []
        with self._lock:
            assert self._index is not None
            q = self._encode_query(query)
            top_k = max(1, min(top_k, self._index.ntotal))
            scores, indices = self._index.search(q, top_k)

        results: list[dict[str, Any]] = []
        for score, idx in zip(scores[0].tolist(), indices[0].tolist()):
            if idx < 0:
                continue
            exam = dict(self._exams[idx])
            exam["score"] = float(score)
            results.append(exam)
        return results

    def get_by_code(self, code: str) -> dict[str, Any] | None:
        if not code:
            return None
        idx = self._code_index.get(code.strip().upper())
        if idx is None:
            return None
        return dict(self._exams[idx])

    def list_exams(
        self,
        category: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        items = self._exams
        if category:
            needle = category.lower()
            items = [e for e in items if e.get(
                "category", "").lower() == needle]
        total = len(items)
        limit = max(1, min(limit, 100))
        offset = max(0, offset)
        page = [dict(e) for e in items[offset: offset + limit]]
        return {"total": total, "limit": limit, "offset": offset, "items": page}

    def categories(self) -> list[str]:
        seen: dict[str, int] = {}
        for e in self._exams:
            cat = e.get("category", "")
            if cat:
                seen[cat] = seen.get(cat, 0) + 1
        return [f"{cat} ({count})" for cat, count in sorted(seen.items())]

    def count(self) -> int:
        return len(self._exams)
