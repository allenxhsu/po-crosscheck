"""Line-item matching between two documents.

Order of attempts: part number -> exact price (1:1) -> bundle (one line equals the sum of
2-4 lines on the other side) -> description similarity. Matching by description alone is
the last resort, because the same words are often used for different items (e.g. an
"Assembly Cell System" line on a PO vs a "Custom Assembly Cell" line on an SO).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations
from typing import Optional

from .normalize import close, norm_id, similarity
from .schemas import LineItem


def line_amount(line: LineItem) -> Optional[float]:
    if line.extended_price is not None:
        return line.extended_price
    if line.unit_price is not None:
        return round(line.unit_price * (line.quantity if line.quantity is not None else 1), 2)
    return None


@dataclass
class Match:
    a: list[int]
    b: list[int]
    method: str  # part_number | price | bundle | description
    score: float = 1.0


@dataclass
class MatchResult:
    matches: list[Match] = field(default_factory=list)
    unmatched_a: list[int] = field(default_factory=list)
    unmatched_b: list[int] = field(default_factory=list)

    def partner_of_a(self, i: int) -> Optional[Match]:
        return next((m for m in self.matches if i in m.a), None)


def match_lines(a: list[LineItem], b: list[LineItem], max_bundle: int = 4,
                min_similarity: float = 0.55) -> MatchResult:
    free_a, free_b = set(range(len(a))), set(range(len(b)))
    res = MatchResult()

    def take(ai: list[int], bi: list[int], method: str, score: float = 1.0):
        res.matches.append(Match(sorted(ai), sorted(bi), method, score))
        free_a.difference_update(ai)
        free_b.difference_update(bi)

    # 1. Part number
    for i in sorted(free_a):
        pa = norm_id(a[i].part_number)
        if not pa:
            continue
        j = next((j for j in sorted(free_b) if norm_id(b[j].part_number) == pa), None)
        if j is not None:
            take([i], [j], "part_number")

    # 2. Exact price, 1:1 (ties broken by description similarity)
    for i in sorted(free_a, key=lambda k: -(line_amount(a[k]) or 0)):
        amt = line_amount(a[i])
        if not amt:
            continue
        cands = [j for j in free_b if close(line_amount(b[j]), amt)]
        if cands:
            j = max(cands, key=lambda k: similarity(a[i].description, b[k].description))
            take([i], [j], "price")

    # 3. Bundles in both directions
    def bundle(src: list[LineItem], free_src: set, dst: list[LineItem], free_dst: set, flip: bool):
        for i in sorted(free_src):
            amt = line_amount(src[i])
            if not amt or i not in free_src:
                continue
            pool = [j for j in sorted(free_dst) if line_amount(dst[j])]
            for size in range(2, max_bundle + 1):
                hit = next((c for c in combinations(pool, size)
                            if close(sum(line_amount(dst[j]) for j in c), amt)), None)
                if hit:
                    take(list(hit), [i], "bundle") if flip else take([i], list(hit), "bundle")
                    break

    bundle(a, free_a, b, free_b, flip=False)
    bundle(b, free_b, a, free_a, flip=True)

    # 4. Description similarity (greedy, best pairs first)
    pairs = sorted(((similarity(a[i].description, b[j].description), i, j)
                    for i in free_a for j in free_b), reverse=True)
    for score, i, j in pairs:
        if score < min_similarity:
            break
        if i in free_a and j in free_b:
            take([i], [j], "description", score)

    res.unmatched_a, res.unmatched_b = sorted(free_a), sorted(free_b)
    res.matches.sort(key=lambda m: (m.a[0] if m.a else 0))
    return res
