"""Provider-independent abstraction enforcing zero paid API consumption by default."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Protocol


class PaidProviderBlockedError(RuntimeError):
    """Raised when a remote or paid model provider is requested under offline policy."""


@dataclass(frozen=True)
class ProviderRequest:
    """Normalized request passed by agents to any synthesis/reasoning provider."""

    agent_name: str
    task_kind: str
    context: dict[str, Any]
    constraints: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProviderResponse:
    """Structured response returned by an AnalysisProvider."""

    provider_name: str
    model_id: str
    offline: bool
    payload: dict[str, Any]
    metadata: dict[str, Any] = field(default_factory=dict)


class AnalysisProvider(Protocol):
    """Protocol implemented by all modernization reasoning providers."""

    name: str
    is_offline: bool
    is_paid: bool

    def synthesize(self, request: ProviderRequest) -> ProviderResponse:
        """Produce deterministic structured synthesis from verified context facts."""


class ProviderRegistry:
    """Factory/registry ensuring provider independence and offline policy enforcement."""

    def __init__(self) -> None:
        self._factories: dict[str, Callable[[], AnalysisProvider]] = {}

    def register(self, name: str, factory: Callable[[], AnalysisProvider]) -> None:
        self._factories[name] = factory

    def available(self) -> list[str]:
        return sorted(self._factories)

    def create(self, name: str, *, allow_paid_apis: bool = False) -> AnalysisProvider:
        if name not in self._factories:
            raise KeyError(f"Unknown provider {name!r}; available: {self.available()}")
        provider = self._factories[name]()
        if getattr(provider, "is_paid", True) and not allow_paid_apis:
            raise PaidProviderBlockedError(
                f"Provider {name!r} is marked as paid/online and is blocked in offline mode"
            )
        if not getattr(provider, "is_offline", False) and not allow_paid_apis:
            raise PaidProviderBlockedError(
                f"Provider {name!r} requires network access and is blocked in offline mode"
            )
        return provider
