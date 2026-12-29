"""Quality scores. A dimension score is passed checks / total checks x 100."""


def dimension_scores(rules, results: dict) -> dict:
    totals = {}
    for r in rules:
        checked, failed = totals.get(r.dimension, (0, 0))
        res = results[r.id]
        totals[r.dimension] = (checked + res["checked"], failed + res["failed"])
    return {
        d: {"checked": c, "failed": f, "score": 100.0 * (c - f) / c}
        for d, (c, f) in totals.items() if c > 0
    }


def overall_score(dimensions: dict, weights: dict) -> float | None:
    used = {d: weights[d] for d in dimensions}
    total = sum(used.values())
    return sum(dimensions[d]["score"] * w for d, w in used.items()) / total if total else None











































"""this file calculates the quality score, like a school result. First, each quality dimension gets its own score: passed checks divided by total checks, times 100. Then we combine the five scores into one final score. Completeness and validity have more weight because we consider them more important. We do this before and after cleaning, to see the improvement"""