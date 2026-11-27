from copy import deepcopy
from uuid import UUID
from sqlalchemy import func, select
from app.contracts import DomainError
from app.features.clips.models import Clip, ClipRevision, ClipOutput
from app.features.clips.schemas import ClipDocument
from app.features.products.models import Product
from app.features.sources.service import SourceService
from app.features.sources.models import SourceRevision
from app.features.transcripts.service import TranscriptService
from app.jobs.service import digest


def relative_cues(doc):
    start, end = doc["range"]["start_ms"], doc["range"]["end_ms"]
    return [
        {**c, "start_ms": max(start, c["start_ms"]) - start, "end_ms": min(end, c["end_ms"]) - start}
        for c in doc["cues"]
        if c["end_ms"] > start and c["start_ms"] < end
    ]


def view(row, rev):
    return {
        "id": str(row.id),
        "source_id": str(row.source_id),
        "revision_id": str(rev.id),
        "number": rev.number,
        "document": rev.document,
        "document_hash": rev.document_hash,
        "active_render_id": str(row.active_render_id) if row.active_render_id else None,
        "approved_revision_id": str(row.approved_revision_id) if row.approved_revision_id else None,
        "created_at": row.created_at.isoformat(),
    }


class ClipService(SourceService):
    async def owned_clip(self, session, actor, clip_id, lock=False):
        stmt = select(Clip).where(Clip.id == clip_id, Clip.owner_id == actor.user_id)
        if lock:
            stmt = stmt.with_for_update()
        row = await session.scalar(stmt)
        if row is None:
            raise DomainError(404, "clip_not_found", "切片不存在")
        return row

    async def get(self, actor, clip_id, revision_id=None):
        async with self.db.session() as session:
            row = await self.owned_clip(session, actor, clip_id)
            rev = await session.get(ClipRevision, revision_id or row.revision_id)
            if not rev or rev.clip_id != row.id:
                raise DomainError(404, "revision_not_found", "版本不存在")
            return view(row, rev)

    async def list(self, actor, source_id=None, q="", offset=0, limit=50):
        async with self.db.session() as session:
            cond = [Clip.owner_id == actor.user_id, ClipRevision.id == Clip.revision_id]
            if source_id:
                cond.append(Clip.source_id == source_id)
            if q:
                cond.append(ClipRevision.document["title"].astext.icontains(q, autoescape=True))
            total = await session.scalar(select(func.count()).select_from(Clip, ClipRevision).where(*cond))
            rows = (
                await session.execute(
                    select(Clip, ClipRevision)
                    .where(*cond)
                    .order_by(Clip.created_at.desc(), Clip.id)
                    .offset(offset)
                    .limit(limit)
                )
            ).all()
            return {"items": [view(a, b) for a, b in rows], "total": total, "offset": offset, "limit": limit}

    async def validate_document(self, session, actor, source, doc):
        value = doc.model_dump(mode="json", by_alias=True)
        start, end = value["range"]["start_ms"], value["range"]["end_ms"]
        if str(source.id) != value["source_id"] or not source.revision_id:
            raise DomainError(409, "source_changed", "需要已准备的原视频")
        if end > (source.duration_ms or 0) or not start <= value["cover_ms"] < end:
            raise DomainError(422, "clip_out_of_range", "切片或封面时间超出原片范围")
        if doc.transcript_revision_id:
            transcript = await TranscriptService(self.db, self.cfg).get(
                actor, source.id, doc.transcript_revision_id
            )
            known = {s["id"] for s in transcript["segments"]}
            if not set(doc.segment_ids) <= known:
                raise DomainError(422, "unknown_segment", "引用台词不存在")
        elif doc.segment_ids:
            raise DomainError(422, "transcript_required", "引用台词需要指定转写版本")
        if doc.product_id:
            product = await session.scalar(
                select(Product).where(
                    Product.id == doc.product_id,
                    Product.source_id == source.id,
                    Product.owner_id == actor.user_id,
                )
            )
            if (
                not product
                or not product.confirmed
                or product.archived
                or product.transcript_revision_id != doc.transcript_revision_id
                or not set(doc.segment_ids) <= set(product.segment_ids)
                or not doc.segment_ids
            ):
                raise DomainError(409, "product_unconfirmed", "商品讲解归属需要重新确认")
        cues = []
        ids = set()
        for cue in value["cues"]:
            if cue["id"] in ids or cue["end_ms"] <= cue["start_ms"]:
                raise DomainError(422, "invalid_cues", "字幕标识或时间不正确")
            ids.add(cue["id"])
            if cue["end_ms"] > start and cue["start_ms"] < end:
                cues.append(
                    {
                        **cue,
                        "start_ms": max(start, cue["start_ms"]),
                        "end_ms": min(end, cue["end_ms"]),
                        "text": cue["text"].replace("\r\n", "\n").replace("\r", "\n"),
                    }
                )
        value["cues"] = sorted(cues, key=lambda c: (c["start_ms"], c["end_ms"], c["id"]))
        return value

    async def save(self, actor, source_id, doc, clip_id=None, expected_revision_id=None):
        async with self.db.session() as session:
            source = await self.owned(session, actor, source_id, lock=True)
            if not source.revision_id and source.mode == "local":
                manifest = {
                    "source_sha256": source.sha256,
                    "duration_ms": source.duration_ms,
                    "verification": "client_reported",
                    "origin": "manual_clip",
                }
                source.revision += 1
                media_revision = SourceRevision(
                    owner_id=actor.user_id,
                    source_id=source.id,
                    number=source.revision,
                    manifest=manifest,
                    input_hash=digest(manifest),
                )
                session.add(media_revision)
                await session.flush()
                source.revision_id = media_revision.id
            if clip_id:
                row = await self.owned_clip(session, actor, clip_id, lock=True)
                if row.source_id != source.id or row.revision_id != expected_revision_id:
                    raise DomainError(409, "clip_changed", "切片已被修改，请刷新后保存")
            else:
                row = Clip(owner_id=actor.user_id, source_id=source.id)
                session.add(row)
                await session.flush()
            value = await self.validate_document(session, actor, source, doc)
            rev = ClipRevision(
                clip_id=row.id,
                owner_id=actor.user_id,
                number=row.number + 1,
                document=value,
                document_hash=digest(value),
            )
            session.add(rev)
            await session.flush()
            row.number = rev.number
            row.revision_id = rev.id
            row.active_render_id = None
            row.approved_revision_id = None
            return view(row, rev)

    async def history(self, actor, clip_id):
        async with self.db.session() as session:
            row = await self.owned_clip(session, actor, clip_id)
            revs = await session.scalars(
                select(ClipRevision)
                .where(ClipRevision.clip_id == row.id)
                .order_by(ClipRevision.number.desc())
                .limit(200)
            )
            return {
                "items": [
                    {
                        "revision_id": str(r.id),
                        "number": r.number,
                        "document": r.document,
                        "document_hash": r.document_hash,
                    }
                    for r in revs
                ]
            }

    async def adopt(self, actor, clip_id, old_id, expected):
        old = await self.get(actor, clip_id, old_id)
        return await self.save(
            actor, UUID(old["source_id"]), ClipDocument.model_validate(old["document"]), clip_id, expected
        )

    async def draft(self, actor, source_id, body):
        transcript = await TranscriptService(self.db, self.cfg).get(
            actor, source_id, body.transcript_revision_id
        )
        rows = [s for s in transcript["segments"] if s["id"] in body.segment_ids]
        if len(rows) != len(set(body.segment_ids)):
            raise DomainError(422, "unknown_segment", "引用台词不存在")
        start = min(s["start_ms"] for s in rows)
        end = max(s["end_ms"] for s in rows)
        if end - start > 60000:
            raise DomainError(422, "clip_too_long", "所选台词超过60秒，请缩小范围")
        return ClipDocument(
            source_id=source_id,
            transcript_revision_id=body.transcript_revision_id,
            segment_ids=body.segment_ids,
            range={"start_ms": start, "end_ms": end},
            title=body.title or rows[0]["text"][:200],
            cover_ms=start,
            cues=[{k: s[k] for k in ("id", "start_ms", "end_ms", "text")} for s in rows],
        ).model_dump(mode="json", by_alias=True)

    async def record_output(self, actor, clip_id, base_revision_id, kind, value, session=None):
        # Trusted worker/service boundary only; no public endpoint accepts unverified artifact IDs.
        if session is None:
            async with self.db.session() as transaction:
                return await self.record_output(actor, clip_id, base_revision_id, kind, value, transaction)
        row = await self.owned_clip(session, actor, clip_id, lock=True)
        revision = await session.get(ClipRevision, base_revision_id)
        if not revision or revision.clip_id != row.id:
            raise DomainError(404, "revision_not_found", "版本不存在")
        out = ClipOutput(
            clip_id=row.id,
            owner_id=actor.user_id,
            base_revision_id=base_revision_id,
            kind=kind,
            value=deepcopy(value),
        )
        session.add(out)
        await session.flush()
        adopted = row.revision_id == base_revision_id
        if adopted and kind == "render":
            row.active_render_id = UUID(value["artifact_id"])
        return {"id": str(out.id), "adopted": adopted, "base_revision_id": str(base_revision_id)}
