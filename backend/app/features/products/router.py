from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, Request
from app.contracts import Actor, DomainError
from app.dependencies.auth import get_actor
from app.features.products.models import Product
from app.features.products.schemas import NewProduct, EditProduct
from app.features.products.service import ProductService

router = APIRouter(prefix="/api/v1", tags=["products"])
Owner = Annotated[Actor, Depends(get_actor)]


def service(request):
    return ProductService(request.app.state.db, request.app.state.settings)


@router.get("/sources/{source_id}/products")
async def products(source_id: UUID, request: Request, actor: Owner):
    return await service(request).list(actor, source_id)


@router.post("/sources/{source_id}/products", status_code=201)
async def create(source_id: UUID, body: NewProduct, request: Request, actor: Owner):
    return await service(request).save(actor, source_id, body)


@router.patch("/products/{product_id}")
async def update(product_id: UUID, body: EditProduct, request: Request, actor: Owner):
    async with request.app.state.db.session() as session:
        row = await session.get(Product, product_id)
        if row is None or row.owner_id != actor.user_id:
            raise DomainError(404, "product_not_found", "商品记录不存在")
        source_id = row.source_id
    return await service(request).save(actor, source_id, body, product_id)
