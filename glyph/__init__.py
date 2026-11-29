"""Experimental explicit concept-state codec and bounded request interpreter."""

from .codec import GlyphError, Record, decode, encode
from .interpreter import available_forms, realization_request

__all__ = ["GlyphError", "Record", "decode", "encode", "available_forms", "realization_request"]
