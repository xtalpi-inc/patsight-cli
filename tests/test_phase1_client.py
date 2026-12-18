"""新命令只调用现有接口，路径和参数必须稳定。"""

from __future__ import annotations

import json
from typing import Any

import requests

from patsight_cli.clients.patsight import PatSightClient


class RecordingSession:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.headers: dict[str, str] = {}
        self.calls: list[dict[str, Any]] = []
        self.payload = payload

    def request(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        self.calls.append({"method": method, "url": url, "kwargs": kwargs})
        response = requests.Response()
        response.status_code = 200
        response.url = url
        response._content = json.dumps(self.payload).encode("utf-8")
        return response


def test_default_workdir_is_resolved_when_the_client_is_created(monkeypatch, tmp_path) -> None:
    """.env 在 CLI 导入 clients 之后才加载，因此默认 workdir 不能在导入时固化。"""
    monkeypatch.setenv("PATSIGHT_CLI_WORKDIR", str(tmp_path / "exports"))
    client = PatSightClient(
        session=RecordingSession({}),
        api_key="xak_test",
        job_store=None,
    )

    assert client.workdir == str(tmp_path / "exports")


def test_structure_and_activity_client_use_existing_v3_endpoints() -> None:
    session = RecordingSession({"code": 1, "data": {"structures": [], "compounds": []}})
    client = PatSightClient(
        session=session,
        api_key="xak_test",
        patsight_url="https://patsight.example",
        job_store=None,
    )

    client.get_task_structures(101, sub_structure="CCO")
    client.get_task_compounds(101, bioactivity_data_type=1, mode="properties")

    structures_call, compounds_call = session.calls
    assert structures_call["method"] == "GET"
    assert structures_call["url"] == "https://patsight.example/patent/api/v3/extractor/task/101/structures"
    assert structures_call["kwargs"]["params"] == {"sub_structure": "CCO"}

    assert compounds_call["method"] == "GET"
    assert compounds_call["url"] == "https://patsight.example/patent/api/v3/extractor/task/101/compounds"
    assert compounds_call["kwargs"]["params"] == {
        "bioactivity_data_type": 1,
        "mode": "properties",
    }
