import re
from pydantic import ValidationError
from app.contracts import DomainError
from app.features.analysis.schemas import Candidate
from app.jobs.service import digest
from app.media.timebase import canonical_interval


def normalize(text):
    return re.sub(r"\s+", " ", text).strip()


def ground(value, segments, products, owned_ids, duration_ms):
    try:
        item = Candidate.model_validate(value).model_dump()
    except ValidationError:
        raise DomainError(422, "candidate_schema", "候选内容结构不正确") from None
    lookup = {s["id"]: s for s in segments}
    indexes = {s["id"]: i for i, s in enumerate(segments)}
    ids = item["segment_ids"]
    if len(set(ids)) != len(ids) or not set(ids) <= lookup.keys() or not set(ids) <= set(owned_ids):
        raise DomainError(422, "candidate_reference", "候选引用未知台词或只属于上下文的台词")
    ids = sorted(ids, key=indexes.get)
    positions = [indexes[sid] for sid in ids]
    if positions != list(range(min(positions), max(positions) + 1)):
        raise DomainError(422, "candidate_gap", "候选台词必须连续，不能跳过中间商品讲解")
    selected = [lookup[sid] for sid in ids]
    start = min(s["start_ms"] for s in selected)
    end = max(s["end_ms"] for s in selected)
    canonical_interval(start, end, duration_ms)
    if end - start > 60000:
        raise DomainError(422, "candidate_duration", "候选片段最长60秒")
    text = " ".join(s["text"] for s in selected)
    if normalize(item["title"]) not in normalize(text):
        raise DomainError(422, "unsupported_title", "自动标题必须来自所选原话，不能添加无证据卖点")
    for evidence in item["evidence_quotes"]:
        if evidence["segment_id"] not in ids or normalize(evidence["quote"]) not in normalize(
            lookup[evidence["segment_id"]]["text"]
        ):
            raise DomainError(422, "unsupported_evidence", "引用文字与原话不一致")
    labels = {p["id"] for p in products if p.get("confirmed") and set(p.get("segment_ids", [])) & set(ids)}
    if len(labels) > 1:
        raise DomainError(422, "cross_product", "候选跨越多个已确认商品")
    product_id = item["product_id"]
    known = {p["id"]: p for p in products}
    flags = []
    if product_id is not None:
        if product_id not in known:
            raise DomainError(422, "unknown_product", "候选引用的商品不存在")
        if labels and product_id not in labels:
            raise DomainError(422, "product_mismatch", "商品建议与已确认台词归属不同")
        keywords = known[product_id].get("keywords", []) + [
            known[product_id]["name"],
            known[product_id]["sku"],
        ]
        if not labels and not any(k.casefold() in text.casefold() for k in keywords if k):
            raise DomainError(422, "unsupported_product", "商品建议缺少台词证据")
    if not product_id or product_id not in labels:
        flags.append("product_confirmation_needed")
    if any(s["timing_source"] in {"chunk", "provider_segment"} for s in selected):
        flags.append("coarse_timing_review")
    if re.search(
        r"昨天|曾经|去年|上次|历史|yesterday|previous|last\s+(week|month|year)", text, re.I
    ) and re.search(r"元|块|折|优惠|价格|价|\d|price|discount|rupee", text, re.I):
        flags.append("historical_offer_unconfirmed")
    score = (
        40
        + 20 * all(s["timing_source"] == "provider_word" for s in selected)
        + 20 * bool(labels and product_id in labels)
        + 10 * (not flags)
        + 10 * (8000 <= end - start <= 45000)
    )
    evidence = [{"segment_id": s["id"], "quote": s["text"][:200]} for s in selected]
    return {
        "id": digest({"ids": ids, "title": item["title"], "product": product_id})[:24],
        **item,
        "segment_ids": ids,
        "start_ms": start,
        "end_ms": end,
        "evidence_quotes": evidence,
        "review_flags": flags,
        "rank_score": score,
        "rank_basis": "原话时间、商品确认状态与可复核性；不是曝光、转化或GMV预测",
    }
