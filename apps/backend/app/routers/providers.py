from fastapi import APIRouter

from app.core.config import settings
from app.providers.registry import provider_statuses

router = APIRouter(prefix="/providers", tags=["provider configuration"])


@router.get("/status")
def get_provider_status() -> dict[str, object]:
    return {
        "mock_mode": settings.mock_mode,
        "note": "A configured credential is not proof of connectivity. Status reports configuration only; live provider calls are tested separately and may be affected by key permissions, quotas, plan limits or network access.",
        "providers": [item.as_dict() for item in provider_statuses()],
    }
