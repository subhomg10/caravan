from dataclasses import dataclass
from typing import Any, Protocol


class ProviderNotImplementedError(RuntimeError):
    """Raised when a provider interface has not yet been connected to a live API."""


class TravelProvider(Protocol):
    name: str

    async def autocomplete(
        self, *, query: str, language_code: str, session_token: str
    ) -> list[dict[str, Any]]: ...
    async def resolve(
        self, *, place_id: str, language_code: str, session_token: str | None
    ) -> dict[str, Any]: ...
    async def search_places(self, *, latitude: float, longitude: float, category: str, radius_m: int = 3000) -> list[dict[str, Any]]: ...
    async def get_place_details(self, provider_place_id: str) -> dict[str, Any]: ...
    async def compute_route(self, *, origin: tuple[float, float], destination: tuple[float, float], mode: str) -> dict[str, Any]: ...
    async def get_weather(self, *, latitude: float, longitude: float, date_range: tuple[str, str] | None = None) -> dict[str, Any]: ...
    async def search_events(self, *, latitude: float, longitude: float, date_range: tuple[str, str] | None = None) -> list[dict[str, Any]]: ...


@dataclass(frozen=True)
class ProviderStatus:
    provider: str
    capabilities: tuple[str, ...]
    credentials_required: bool
    credentials_configured: bool | None
    adapter_state: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "capabilities": list(self.capabilities),
            "credentials_required": self.credentials_required,
            "credentials_configured": self.credentials_configured,
            "adapter_state": self.adapter_state,
        }


class AIProvider(Protocol):
    """Replaceable text/structured-output model provider boundary."""

    name: str

    async def generate_structured(
        self,
        *,
        model: str,
        system_instruction: str,
        messages: list[dict[str, Any]],
        response_schema: dict[str, Any],
    ) -> dict[str, Any]: ...
