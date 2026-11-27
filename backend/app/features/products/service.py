from sqlalchemy import select, update
from app.contracts import DomainError
from app.features.sources.service import SourceService
from app.features.products.models import Product
from app.features.transcripts.models import TranscriptHead, TranscriptRevision


def public_product(row):
    return {
        "id": str(row.id),
        "source_id": str(row.source_id),
        "sku": row.sku,
        "name": row.name,
        "keywords": row.keywords,
        "confirmed": row.confirmed,
        "archived": row.archived,
        "version": row.version,
        "segment_ids": row.segment_ids,
        "transcript_revision_id": str(row.transcript_revision_id) if row.transcript_revision_id else None,
    }


async def product_snapshot(session, actor, source_id, transcript_id=None):
    rows = await session.scalars(
        select(Product)
        .where(Product.source_id == source_id, Product.owner_id == actor.user_id, Product.archived.is_(False))
        .order_by(Product.sku, Product.id)
    )
    result = []
    for row in rows:
        item = public_product(row)
        if str(row.transcript_revision_id) != str(transcript_id):
            item["segment_ids"] = []
        result.append(item)
    return result


class ProductService(SourceService):
    async def list(self, actor, source_id):
        async with self.db.session() as session:
            await self.owned(session, actor, source_id)
            head = await session.get(TranscriptHead, source_id)
            return {
                "items": await product_snapshot(session, actor, source_id, head.revision_id if head else None)
            }

    async def save(self, actor, source_id, body, product_id=None):
        async with self.db.session() as session:
            await self.owned(session, actor, source_id, lock=True)
            row = await session.get(Product, product_id) if product_id else None
            if product_id and (row is None or row.owner_id != actor.user_id or row.source_id != source_id):
                raise DomainError(404, "product_not_found", "商品记录不存在")
            if row and row.version != body.expected_version:
                raise DomainError(409, "product_changed", "商品已更新，请刷新后修改")
            duplicate = await session.scalar(
                select(Product).where(Product.source_id == source_id, Product.sku == body.sku)
            )
            if duplicate and duplicate.id != product_id:
                raise DomainError(409, "sku_exists", "本场直播已存在此 SKU")
            if len(body.keywords) > 10 or any(not 1 <= len(k.strip()) <= 40 for k in body.keywords):
                raise DomainError(422, "product_keywords", "每个关键词需为1到40字符，最多10个")
            head = await session.get(TranscriptHead, source_id)
            if body.segment_ids:
                if head is None or body.expected_transcript_revision_id != head.revision_id:
                    raise DomainError(409, "transcript_changed", "请按当前转写版本确认商品归属")
                revision = await session.get(TranscriptRevision, head.revision_id) if head else None
                known = {s["id"] for s in revision.segments} if revision else set()
                if not set(body.segment_ids) <= known:
                    raise DomainError(409, "unknown_segment", "商品关联的台词不属于当前转写")
            if row is None:
                row = Product(owner_id=actor.user_id, source_id=source_id, sku=body.sku, name=body.name)
                session.add(row)
            else:
                row.version += 1
            row.sku, row.name, row.keywords = (
                body.sku,
                body.name,
                list(dict.fromkeys(k.strip() for k in body.keywords)),
            )
            row.confirmed, row.archived, row.segment_ids = body.confirmed, body.archived, body.segment_ids
            row.transcript_revision_id = head.revision_id if head and body.segment_ids else None
            await session.flush()
            if product_id:
                from app.features.clips.models import Clip, ClipRevision

                affected = select(ClipRevision.id).where(
                    ClipRevision.document["product_id"].astext == str(row.id)
                )
                await session.execute(
                    update(Clip)
                    .where(
                        Clip.source_id == source_id,
                        Clip.owner_id == actor.user_id,
                        Clip.revision_id.in_(affected),
                    )
                    .values(approved_revision_id=None)
                )
            return public_product(row)
