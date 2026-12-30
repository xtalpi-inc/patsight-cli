"""PatSight 页面地址需要指向真实任务，并符合无界路由同步格式。"""

from __future__ import annotations

from typing import Any
import pytest

from patsight_cli.clients.patsight import PatSightClient, PatSightConfig

_ORIGIN = "https://patsight.example"


def _config() -> PatSightConfig:
    return PatSightConfig(
        patsight_origin=_ORIGIN,
        base_url=f"{_ORIGIN}/patent/api",
        ops_token_url="https://ops.example/api/v2/public/token",
        verify_url="https://ops.example/api/public/token/verify",
    )


class _ResultClient(PatSightClient):
    def __init__(self, status_payload: dict[str, Any]) -> None:
        self.config = _config()
        self.folder_id = 0
        self.status_payload = status_payload

    def get_job_status_for_job_id(self, **_: Any) -> dict[str, Any]:
        return self.status_payload

    def get_task_statistics(self, task_id: str) -> dict[str, Any]:
        return {}

    def export_task(self, *args: Any, **kwargs: Any) -> str:
        return "/tmp/result.csv"


class _StatusClient(PatSightClient):
    def __init__(self, task: dict[str, Any]) -> None:
        self.config = _config()
        self.folder_id = 0
        self.task = task

    def list_tasks(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return {"data": {"task_info": [self.task]}}


@pytest.mark.parametrize(
    ("job_type", "expected_path"),
    [
        ("structure", "/iupac?iupac=%2Fpatent-result%2Foverview%3FfileId%3Dtask-id-123"),
        (
            "structureAndActivity",
            "/patsight?patsight-app=%2Fview-results%2Foverview%3FfileId%3Dtask-id-123",
        ),
        (
            "structureAndActivityReaction",
            "/patsight?patsight-app=%2Fview-results%2Foverview%3FfileId%3Dtask-id-123",
        ),
        ("reaction", "/patsight?patsight-app=%2Freaction-results%2Foverview%3FfileId%3Dtask-id-123"),
        ("iupac", "/iupac?iupac=%2Fpatent-result%2Foverview%3FfileId%3Dtask-id-123"),
        (
            "iupacAndStructure",
            "/iupac?iupac=%2Fpatent-result%2Foverview%3FfileId%3Dtask-id-123",
        ),
    ],
)
def test_result_site_address_uses_task_id(job_type: str, expected_path: str) -> None:
    status_payload = {
        "job_id": "remote-job-id",
        "status": "Done",
        "task_info": {
            "id": "task-id-123",
            "action": "2",
            "file_name": "demo.pdf",
        },
    }
    client = _ResultClient(status_payload)

    result = client.get_job_result("remote-job-id", data_type=job_type)

    assert result.result["site_address"] == f"{_ORIGIN}{expected_path}"


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        (
            "0",
            f"{_ORIGIN}/patsight?patsight-app=%2Fpatent-list%3FactiveMenu%3Dall%26isNode%3D0",
        ),
        (
            "26",
            f"{_ORIGIN}/iupac?iupac=%2Fiupac%3FactiveMenu%3Dall%26isNode%3D0",
        ),
        (
            "2",
            f"{_ORIGIN}/iupac?iupac=%2Fiupac%3FactiveMenu%3Dall%26isNode%3D0",
        ),
        (
            "6",
            f"{_ORIGIN}/iupac?iupac=%2Fiupac%3FactiveMenu%3Dall%26isNode%3D0",
        ),
    ],
)
def test_status_site_address_encodes_subapp_route(
    action: str, expected: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _StatusClient(
        {
            "id": "task-id-123",
            "task_id": None,
            "action": action,
            "pdf_url": "",
            "status": "Done",
        }
    )
    monkeypatch.setattr("patsight_cli.clients.patsight.time.sleep", lambda _: None)

    status = client.get_job_status(job_id="task-id-123", folder_id=0)

    assert status["site_address"] == expected
