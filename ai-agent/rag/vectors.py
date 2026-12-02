"""Vector helpers (pure, standard library only): L2-normalize, float32 packing, dot product."""

from __future__ import annotations

import math
import sys
from array import array


def normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(math.fsum(x * x for x in vec))
    if norm == 0 or not math.isfinite(norm):
        raise ValueError("cannot normalize a zero or non-finite vector")
    return [x / norm for x in vec]


def pack(vec: list[float]) -> bytes:
    """float32 little-endian bytes of an L2-normalized vector."""
    arr = array("f", normalize(vec))
    if sys.byteorder != "little":  # pragma: no cover - big-endian hosts
        arr.byteswap()
    return arr.tobytes()


def unpack(blob: bytes) -> array:
    arr = array("f")
    arr.frombytes(blob)
    if sys.byteorder != "little":  # pragma: no cover
        arr.byteswap()
    return arr


def dot(a, b) -> float:
    """Cosine similarity for normalized vectors. ``math.sumprod`` is C-speed (Python 3.12+)."""
    if len(a) != len(b):
        return -1.0
    return float(math.sumprod(a, b))
