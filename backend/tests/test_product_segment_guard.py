from tests.test_transcript_timeline import ready


async def test_product_association_cannot_confirm_against_an_outdated_transcript(authorized, settings):
    item = await ready(authorized, settings)
    sid = item["id"]
    original = (
        await authorized.put(
            f"/api/v1/sources/{sid}/transcript",
            json={
                "expected_revision_id": None,
                "segments": [{"id": "a", "start_ms": 0, "end_ms": 1500, "text": "相机"}],
            },
        )
    ).json()
    product = (
        await authorized.post(
            f"/api/v1/sources/{sid}/products", json={"sku": "CAM1", "name": "相机", "keywords": ["相机"]}
        )
    ).json()
    await authorized.put(
        f"/api/v1/sources/{sid}/transcript",
        json={
            "expected_revision_id": original["id"],
            "segments": [{"id": "a", "start_ms": 0, "end_ms": 1500, "text": "另一款商品"}],
        },
    )
    response = await authorized.patch(
        f"/api/v1/products/{product['id']}",
        json={
            "expected_version": 0,
            "sku": "CAM1",
            "name": "相机",
            "keywords": ["相机"],
            "confirmed": True,
            "segment_ids": ["a"],
            "expected_transcript_revision_id": original["id"],
        },
    )
    assert response.status_code == 409, response.text
