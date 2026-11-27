def deduplicate(candidates):
    kept = []
    for item in sorted(
        candidates,
        key=lambda c: (c.get("origin") != "operator_review", -c["rank_score"], c["start_ms"], c["id"]),
    ):
        duplicate = False
        for old in kept:
            intersection = max(0, min(old["end_ms"], item["end_ms"]) - max(old["start_ms"], item["start_ms"]))
            minimum = min(old["end_ms"] - old["start_ms"], item["end_ms"] - item["start_ms"])
            if (
                old["category"] == item["category"]
                and old["product_id"] == item["product_id"]
                and minimum > 0
                and intersection / minimum >= 0.8
            ):
                duplicate = True
                break
        if not duplicate:
            kept.append(item)
    return kept[:50]
