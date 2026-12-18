def test_admin_cache_summary_and_file_listing_require_admin(client):
    summary = client.get("/api/admin/cache/summary")
    assert summary.status_code == 200
    keys = {item["key"] for item in summary.json()["roots"]}
    assert {"temp", "models", "legacy_modelscope"}.issubset(keys)
    assert "subtitle_removal" not in keys

    files = client.get("/api/admin/cache/files", params={"root": "temp"})
    assert files.status_code == 200
    assert files.json()["root"]["key"] == "temp"


def test_admin_cache_config_can_be_saved_and_restored(client):
    original = client.get("/api/admin/cache/config").json()
    try:
        response = client.put(
            "/api/admin/cache/config",
            json={
                "enabled": False,
                "interval_hours": 12,
                "retention_days": 3,
                "roots": {"temp": True, "job_videos": False},
            },
        )
        assert response.status_code == 200
        assert response.json()["enabled"] is False
        assert response.json()["interval_hours"] == 12
    finally:
        client.put("/api/admin/cache/config", json=original)
