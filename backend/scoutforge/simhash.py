"""64-bit SimHash for near-duplicate text detection (independent implementation of Charikar 2002)."""
from __future__ import annotations
import hashlib
import re

_TOK = re.compile(r"[a-z0-9]{2,}")


def simhash(text: str, shingle: int = 3) -> int:
    toks = _TOK.findall(text.lower())
    if not toks:
        return 0
    grams = [" ".join(toks[i:i + shingle]) for i in range(max(1, len(toks) - shingle + 1))]
    v = [0] * 64
    for g in grams:
        h = int.from_bytes(hashlib.blake2b(g.encode(), digest_size=8).digest(), "big")
        for i in range(64):
            v[i] += 1 if (h >> i) & 1 else -1
    out = 0
    for i in range(64):
        if v[i] > 0:
            out |= 1 << i
    return out


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


class SimIndex:
    """Near-dup lookup with 4 x 16-bit band buckets (pigeonhole: distance<=3 shares one identical band)."""
    def __init__(self, max_dist: int = 3):
        self.max_dist = max_dist
        self.bands: list[dict[int, list[int]]] = [{} for _ in range(4)]

    def find(self, h: int) -> int | None:
        for i in range(4):
            for c in self.bands[i].get((h >> (16 * i)) & 0xFFFF, ()):
                if hamming(h, c) <= self.max_dist:
                    return c
        return None

    def add(self, h: int) -> None:
        for i in range(4):
            self.bands[i].setdefault((h >> (16 * i)) & 0xFFFF, []).append(h)
