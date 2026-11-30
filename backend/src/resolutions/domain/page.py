from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .resolution_code import ResolutionCode


class Provenance(StrEnum):
    """Which rung of the cascade produced the answer.

    Recorded on every page so the cost profile of a run is measurable rather than
    assumed, and so a regression in one stage is visible without re-processing.
    """

    TEXT_LAYER = "text_layer"
    OCR_REGION = "ocr_region"
    OCR_FULL_PAGE = "ocr_full_page"
    VISION_MODEL = "vision_model"
    HUMAN_REVIEW = "human_review"
    NONE = "none"


@dataclass(frozen=True, slots=True)
class PageClassification:
    """What the pipeline concluded about a single page."""

    page_number: int
    code: ResolutionCode | None
    confidence: float = 0.0
    provenance: Provenance = Provenance.NONE
    ambiguous: bool = False
    #: The document's own name, read from the page that declares the code.
    title: str | None = None
    #: Qué plantilla mostró la página -- «resolución de rectoría», «oficio»,
    #: «tabla»... -- por lo que trae impreso (``plantilla_de_pagina``).
    plantilla: str | None = None
    #: Las resoluciones que abren en esta misma hoja detrás de la suya: la hoja
    #: de un libro manuscrito que trae la Número 2 y la Número 3 (UPD3859705,
    #: 2026-11-30). Va en el PDF de cada una y se cuenta en la de ``code``.
    tambien_abre: tuple[ResolutionCode, ...] = ()

