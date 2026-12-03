"""Pixel heuristics for embedded images (used to spot text baked into images).

Example:
    >>> from ats_parser.ingest.images import is_text_like
    >>> is_text_like(b"not an image")
    False
"""

from __future__ import annotations

import logging

import pymupdf as fitz

log = logging.getLogger(__name__)


def is_text_like(data: bytes) -> bool:
    """Heuristic: an image is 'text-like' when it is wide-ish, mostly light background
    with a small share of dark pixels and very few mid-tones (typical of rendered text).

    Example: ``is_text_like(png_bytes_of_a_photo)`` -> ``False``.
    """
    try:
        pix = fitz.Pixmap(data)  # type: ignore[no-untyped-call]
    except (RuntimeError, ValueError, TypeError) as exc:
        log.debug("cannot decode image: %s", exc)
        return False
    if pix.alpha or pix.n != 1:
        try:
            pix = fitz.Pixmap(fitz.csGRAY, pix)  # type: ignore[no-untyped-call]
        except (RuntimeError, ValueError) as exc:
            log.debug("cannot convert image: %s", exc)
            return False
    w, h = pix.width, pix.height
    if w < 120 or h < 20 or w < h:
        return False
    samples = pix.samples
    step = max(1, len(samples) // 40000)
    vals = samples[::step]
    n = len(vals)
    if n == 0:
        return False
    light = sum(1 for v in vals if v > 200) / n
    dark = sum(1 for v in vals if v < 90) / n
    mid = 1.0 - light - dark
    return light > 0.55 and 0.01 < dark < 0.35 and mid < 0.2
