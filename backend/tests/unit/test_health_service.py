import pytest

from app.core.errors import ApplicationError, ErrorCode
from app.services.health_service import HealthService


class FakeHealthRepository:
    def __init__(self, database_is_reachable: bool) -> None:
        self._database_is_reachable = database_is_reachable

    def is_database_reachable(self) -> bool:
        return self._database_is_reachable


def test_reports_ok_when_database_reachable() -> None:
    service = HealthService(FakeHealthRepository(True))  # type: ignore[arg-type]
    assert service.get_health().status == "ok"


def test_raises_service_unavailable_when_database_unreachable() -> None:
    service = HealthService(FakeHealthRepository(False))  # type: ignore[arg-type]
    with pytest.raises(ApplicationError) as raised:
        service.get_health()
    assert raised.value.status_code == 503
    assert raised.value.error_code is ErrorCode.SERVICE_UNAVAILABLE
