import pytest
from scripts.seed_demo import seed

from obligation_graph.core.config import Settings
from tests.conftest import Api

pytestmark = pytest.mark.integration


async def test_seed_is_idempotent_and_usable(api: Api, settings: Settings) -> None:
    assert await seed(settings, "demo-password") == {"users": 4, "acts": 3}
    assert await seed(settings, "demo-password") == {"users": 4, "acts": 0}
    r = await api.client.post("/api/v1/auth/login", json={"email": "officer@demo.example", "password": "demo-password"})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    obligations = (await api.client.get("/api/v1/obligations", headers=headers)).json()
    assert len(obligations) == 2
    gaps = (await api.client.get("/api/v1/graph/gaps", headers=headers)).json()
    assert len(gaps["uncontrolled_obligations"]) == 1
