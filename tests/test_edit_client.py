"""写接口：异常响应不重试，并区分确定失败与结果未知。"""

from __future__ import annotations

import pytest
import requests

from patsight_cli.clients.patsight import (
    PatSightAuthError,
    PatSightClient,
    PatSightWriteError,
    PatSightWriteOutcomeUnknown,
)


class FakeResponse:
    def __init__(self, status_code: int, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self, outcome):
        self.headers = {"Authorization": "Bearer token"}
        self.outcome = outcome
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def make_client(outcome) -> tuple[PatSightClient, FakeSession]:
    session = FakeSession(outcome)
    client = PatSightClient(
        session=session,
        api_key="xak_test",
        base_url="https://example.test/patent/api",
    )
    return client, session


def test_iupac_conversion_uses_the_existing_service() -> None:
    client, session = make_client(FakeResponse(200, {"code": 1, "data": {"smiles": "CCC"}}))

    response = client.convert_iupac_to_smiles(" propane ")

    assert response["data"]["smiles"] == "CCC"
    assert len(session.calls) == 1
    method, url, kwargs = session.calls[0]
    assert (method, url) == ("POST", "https://example.test/patent/api/v1/u/iupac2smiles")
    assert kwargs["json"] == {"iupac_name": "propane"}


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_ambiguous_write_is_not_retried_or_called_success(status) -> None:
    client, session = make_client(FakeResponse(status, text="busy"))

    with pytest.raises(PatSightWriteOutcomeUnknown):
        client.update_task_structure(1, 9, smiles="CCO", sdf_str="sdf")

    assert len(session.calls) == 1


@pytest.mark.parametrize("status", [501, 505, 520, 522, 524])
def test_other_server_errors_may_have_applied(status) -> None:
    client, session = make_client(FakeResponse(status, text="proxy error"))

    with pytest.raises(PatSightWriteOutcomeUnknown):
        client.update_task_structure(1, 9, smiles="CCO", sdf_str="sdf")

    assert len(session.calls) == 1


def test_write_timeout_is_outcome_unknown() -> None:
    client, session = make_client(requests.Timeout("slow"))

    with pytest.raises(PatSightWriteOutcomeUnknown):
        client.update_task_structure(1, 9, smiles="CCO", sdf_str="sdf")

    assert len(session.calls) == 1


def test_definite_write_rejection_is_write_failed() -> None:
    client, session = make_client(FakeResponse(400, text="bad smiles"))

    with pytest.raises(PatSightWriteError):
        client.update_task_structure(1, 9, smiles="CCO", sdf_str="sdf")

    assert len(session.calls) == 1


def test_write_auth_failure_is_not_retried() -> None:
    client, session = make_client(FakeResponse(401, text="expired"))

    with pytest.raises(PatSightAuthError):
        client.update_task_structure(1, 9, smiles="CCO", sdf_str="sdf")

    assert len(session.calls) == 1


def test_compound_structure_write_requires_both_representations() -> None:
    client, session = make_client(FakeResponse(200, {"code": 1, "data": {}}))

    with pytest.raises(Exception, match="require both"):
        client.update_compound_structure(1, 5, 9, smiles="CCO", sdf_str="")

    assert session.calls == []
