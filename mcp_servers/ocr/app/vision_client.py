"""Wrapper fino sobre a Google Cloud Vision API.

Responsável por:
    - Inicializar o cliente respeitando o modo de autenticação configurado
      (API key ou service account JSON).
    - Expor uma única função `extract_text` com dois modos:
        * "document" → `document_text_detection` (ideal para pedidos médicos
          e textos densos; preserva estrutura de página/bloco/parágrafo).
        * "text"     → `text_detection` (textos esparsos ou curtos).
    - Normalizar a resposta num dicionário serializável (JSON).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from google.oauth2.credentials import Credentials
from google.cloud import vision

logger = logging.getLogger("mcp-ocr.vision")

_VALID_MODES = frozenset({"document", "text"})


class VisionConfigError(RuntimeError):
    """Falha de configuração — credenciais ausentes ou inválidas."""


class VisionOCRClient:
    """Cliente que encapsula a autenticação e a chamada ao Vision."""

    def __init__(
        self,
        *,
        credentials: Credentials | None = None,
        credentials_path: Path | str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self._timeout = timeout

        if credentials is not None:
            logger.info("Vision client inicializado com credentials object (env JSON).")
            self._client = vision.ImageAnnotatorClient(credentials=credentials)
            self._auth_mode = "service_account_json_env"
            return

        if credentials_path:
            path = Path(credentials_path)
            if not path.is_file():
                raise VisionConfigError(
                    f"GOOGLE_APPLICATION_CREDENTIALS aponta para arquivo inexistente: {path}"
                )
            logger.info("Vision client inicializado com service account file: %s", path)
            # A lib google-cloud usa GOOGLE_APPLICATION_CREDENTIALS automaticamente via ADC
            self._client = vision.ImageAnnotatorClient()
            self._auth_mode = "service_account_file"
            return

        # Opção 3: ADC puro (GCE metadata, Cloud Run, gcloud auth application-default)
        logger.info("Vision client inicializado via Application Default Credentials (ADC).")
        self._client = vision.ImageAnnotatorClient()
        self._auth_mode = "application_default_credentials"

    @property
    def auth_mode(self) -> str:
        return self._auth_mode

    def extract_text(
        self,
        *,
        image_bytes: bytes | None = None,
        image_uri: str | None = None,
        mode: str = "document",
        language_hints: list[str] | None = None,
    ) -> dict[str, Any]:
        """Executa OCR e devolve um dicionário serializável.

        Exatamente uma das fontes (`image_bytes` ou `image_uri`) deve ser
        fornecida. `mode` controla o tipo de detecção; `language_hints` é
        opcional e melhora a acurácia para idiomas conhecidos (ex.: ["pt"]).
        """

        if mode not in _VALID_MODES:
            raise ValueError(
                f"Modo inválido: '{mode}'. Use um de: {sorted(_VALID_MODES)}."
            )
        if bool(image_bytes) == bool(image_uri):
            raise ValueError(
                "Forneça exatamente uma entrada: 'image_bytes' ou 'image_uri'."
            )

        image = vision.Image()
        if image_bytes is not None:
            image.content = image_bytes
        else:
            image.source.image_uri = image_uri  # type: ignore[assignment]

        image_context = (
            vision.ImageContext(language_hints=language_hints)
            if language_hints
            else None
        )

        if mode == "document":
            response = self._client.document_text_detection(
                image=image,
                image_context=image_context,
                timeout=self._timeout,
            )
        else:
            response = self._client.text_detection(
                image=image,
                image_context=image_context,
                timeout=self._timeout,
            )

        if response.error.message:
            raise RuntimeError(
                f"Vision API retornou erro: {response.error.message}"
            )

        return _normalize_response(response, mode=mode)


def _normalize_response(response: Any, *, mode: str) -> dict[str, Any]:
    """Converte a resposta do Vision num dict estável para JSON."""

    full = response.full_text_annotation
    text = full.text if full and full.text else ""

    languages: list[dict[str, float]] = []
    pages_out: list[dict[str, Any]] = []
    if full and full.pages:
        for page in full.pages:
            detected = [
                {"language": lang.language_code, "confidence": round(lang.confidence, 4)}
                for lang in page.property.detected_languages
            ] if page.property else []
            pages_out.append(
                {
                    "width": page.width,
                    "height": page.height,
                    "confidence": round(page.confidence, 4),
                    "blocks": len(page.blocks),
                    "languages": detected,
                }
            )
            languages.extend(detected)

    # `text_annotations[0]` é o agregado; os demais são palavras individuais.
    # Retornamos apenas o bounding box do agregado para manter a resposta enxuta.
    bounding_box: list[dict[str, int]] | None = None
    if response.text_annotations:
        vertices = response.text_annotations[0].bounding_poly.vertices
        bounding_box = [{"x": v.x, "y": v.y} for v in vertices]

    # Dedup de languages (mantendo a maior confiança por idioma).
    dedup: dict[str, float] = {}
    for entry in languages:
        lang = entry["language"]
        dedup[lang] = max(dedup.get(lang, 0.0), entry["confidence"])
    languages_flat = [
        {"language": k, "confidence": v}
        for k, v in sorted(dedup.items(), key=lambda kv: -kv[1])
    ]

    return {
        "mode": mode,
        "text": text,
        "char_count": len(text),
        "languages": languages_flat,
        "pages": pages_out,
        "bounding_box": bounding_box,
    }
