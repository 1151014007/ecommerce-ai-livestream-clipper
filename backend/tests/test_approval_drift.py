from tests.test_export_delivery import package_fixture


async def test_rights_drift_rejects_a_previously_displayed_review_and_clears_current_badge(
    authorized, db, settings, user, tmp_path
):
    source, clips, approvals, *_ = await package_fixture(authorized, db, settings, user, tmp_path)
    clip = clips[0]
    displayed = (await authorized.get(f"/api/v1/clips/{clip['id']}/export-review")).json()
    old = (await authorized.get(f"/api/v1/sources/{source['id']}")).json()
    update = await authorized.patch(
        f"/api/v1/sources/{source['id']}/rights",
        json={
            "expected_rights_version": old["rights_version"],
            "rights": {"status": "self_owned", "note": "更新来源说明"},
        },
    )
    assert update.status_code == 200
    approval = await authorized.post(
        f"/api/v1/clips/{clip['id']}/approve",
        json={
            "expected_revision_id": clip["revision_id"],
            "artifact_id": displayed["artifact"]["id"],
            "review_digest": displayed["review_digest"],
            "reviewed_content": True,
            "reviewed_rights": True,
        },
    )
    assert approval.status_code == 409
    current = (await authorized.get(f"/api/v1/clips/{clip['id']}")).json()
    assert current["approved_revision_id"] is None
    listed = (await authorized.get(f"/api/v1/approvals?source_id={source['id']}")).json()
    assert all(not item["current"] for item in listed["items"])


async def test_product_edit_clears_badge_and_invalidates_the_bound_approval(
    authorized, db, settings, user, tmp_path
):
    source, clips, approvals, *_ = await package_fixture(
        authorized, db, settings, user, tmp_path, with_product=True
    )
    product = (await authorized.get(f"/api/v1/sources/{source['id']}/products")).json()["items"][0]
    changed = await authorized.patch(
        f"/api/v1/products/{product['id']}",
        json={
            "expected_version": product["version"],
            "sku": product["sku"],
            "name": "更新后的相机资料",
            "confirmed": True,
            "segment_ids": product["segment_ids"],
            "expected_transcript_revision_id": product["transcript_revision_id"],
        },
    )
    assert changed.status_code == 200, changed.text
    clip = (await authorized.get(f"/api/v1/clips/{clips[0]['id']}")).json()
    assert clip["approved_revision_id"] is None
    assert (
        await authorized.post("/api/v1/exports/quote", json={"approval_ids": [approvals[0]["id"]]})
    ).status_code == 409
