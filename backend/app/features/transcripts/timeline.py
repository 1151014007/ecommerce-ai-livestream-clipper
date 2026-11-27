import re
from app.jobs.service import digest
from app.media.timebase import canonical_interval, chunk_interval


def key(text):
    return re.sub(r"\W", "", text).casefold()


def join(words):
    result = ""
    for word in words:
        value = word["text"]
        if result and re.search(r"[A-Za-z0-9]$", result) and re.match(r"^[A-Za-z0-9]", value):
            result += " "
        result += value
    return result.strip()


def normalize_batches(batches, source):
    duration = source["duration_ms"]
    tokens = []
    for batch in sorted(batches, key=lambda b: b["sequence"]):
        start, end = batch["start_ms"], batch["end_ms"]
        canonical_interval(start, end, duration)
        for span in batch["normalized"]["spans"]:
            a, b = chunk_interval(span["start_ms"], span["end_ms"], start, end)
            token = {
                **span,
                "start_ms": a,
                "end_ms": b,
                "sequence": batch["sequence"],
                "chunk_id": batch["chunk_id"],
                "provider_step_id": batch.get("provider_step_id"),
            }
            duplicate = next(
                (
                    old
                    for old in reversed(tokens[-60:])
                    if old["sequence"] != token["sequence"]
                    and key(old["text"]) == key(token["text"])
                    and abs(old["start_ms"] - token["start_ms"]) <= 500
                    and old["start_ms"] < token["end_ms"]
                    and token["start_ms"] < old["end_ms"]
                ),
                None,
            )
            if duplicate is None:
                tokens.append(token)
    tokens.sort(key=lambda t: (t["start_ms"], t["end_ms"], t["sequence"]))
    groups, group = [], []
    for token in tokens:
        if group and (
            token["timing_source"] != group[-1]["timing_source"]
            or token["timing_source"] != "provider_word"
            or token["start_ms"] - group[-1]["end_ms"] > 800
            or token["end_ms"] - group[0]["start_ms"] > 8000
            or len(join(group)) + len(token["text"]) > 48
        ):
            groups.append(group)
            group = []
        group.append(token)
        if token["text"].rstrip().endswith(("。", "！", "？", ".", "!", "?")):
            groups.append(group)
            group = []
    if group:
        groups.append(group)
    result = []
    for group in groups:
        start = min(w["start_ms"] for w in group)
        end = max(w["end_ms"] for w in group)
        provenance = {
            "chunk_ids": sorted({w["chunk_id"] for w in group}),
            "provider_step_ids": sorted({w["provider_step_id"] for w in group if w["provider_step_id"]}),
        }
        result.append(
            {
                "id": digest(
                    {
                        "source_revision": source["revision_id"],
                        "start": start,
                        "end": end,
                        "text": join(group),
                    }
                )[:24],
                "start_ms": start,
                "end_ms": end,
                "text": join(group),
                "timing_source": group[0]["timing_source"],
                "words": [{k: w[k] for k in ["start_ms", "end_ms", "text"]} for w in group]
                if group[0]["timing_source"] == "provider_word"
                else [],
                "provenance": provenance,
            }
        )
    return result
