from fastapi import FastAPI
from fastapi.testclient import TestClient

from qc.api.system import create_router


def test_features_route_uses_injected_provider() -> None:
    app = FastAPI()
    app.include_router(
        create_router(
            get_current_user=lambda _request: {"username": "alice"},
            get_status=lambda _user: {"ok": True},
            feature_provider=lambda: {"voice_clone": True},
        )
    )

    response = TestClient(app).get("/api/features")

    assert response.status_code == 200
    assert response.json() == {"voice_clone": True}
