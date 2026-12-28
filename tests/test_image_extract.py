"""MolVision 图片识别命令：走现有鉴权接口，默认 label=molvision。"""

from __future__ import annotations

import importlib
import json
from typing import Any

import pytest
import requests

from patsight_cli.clients.patsight import PatSightClient, PatSightError

cli_main = importlib.import_module("patsight_cli.cli.main")


class RecordingSession:
    """记录 multipart 请求的 session，不访问网络。"""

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


def test_extract_image_uploads_to_existing_authenticated_endpoint(tmp_path) -> None:
    image = tmp_path / "structure.v2.png"
    image.write_bytes(b"fake-png")
    session = RecordingSession({"code": 1, "data": [{"smiles": "CCO", "sdf_str": None}]})
    client = PatSightClient(
        session=session,
        api_key="xak_test",
        patsight_url="https://patsight.example",
        job_store=None,
    )

    response = client.extract_molecules_from_image(str(image))

    assert response["code"] == 1
    call = session.calls[0]
    assert call["method"] == "POST"
    assert call["url"] == "https://patsight.example/patent/api/v1/u/extractor/image/molecules"
    assert call["kwargs"]["data"] == {"label": "molvision"}
    name, data, content_type = call["kwargs"]["files"]["image"]
    # 后端按最后一个点切扩展名，文件名先归一化，避免原始文件名里的多个点被判非法。
    assert name == "image.png"
    assert data == b"fake-png"
    assert content_type == "image/png"
    assert call["kwargs"].get("json") is None


def test_extract_image_retry_reuses_image_bytes(tmp_path, monkeypatch) -> None:
    image = tmp_path / "structure.png"
    image.write_bytes(b"fake-png")

    class RetryingSession(RecordingSession):
        def __init__(self) -> None:
            super().__init__({"code": 1, "data": [{"smiles": "CCO"}]})
            self.remaining = [503, 200]

        def request(self, method: str, url: str, **kwargs: Any) -> requests.Response:
            self.calls.append({"method": method, "url": url, "kwargs": kwargs})
            response = requests.Response()
            response.status_code = self.remaining.pop(0)
            response.url = url
            if response.status_code == 200:
                response._content = json.dumps(self.payload).encode("utf-8")
            else:
                response._content = b'{"code": 503, "message": "retry"}'
            return response

    session = RetryingSession()
    client = PatSightClient(
        session=session,
        api_key="xak_test",
        patsight_url="https://patsight.example",
        job_store=None,
    )
    monkeypatch.setattr(client, "_sleep_backoff", lambda attempt: None)

    response = client.extract_molecules_from_image(str(image))

    assert response["code"] == 1
    assert len(session.calls) == 2
    for call in session.calls:
        assert call["kwargs"]["files"]["image"][1] == b"fake-png"


def test_extract_image_rejects_missing_or_extensionless_file(tmp_path) -> None:
    session = RecordingSession({"code": 1, "data": []})
    client = PatSightClient(
        session=session,
        api_key="xak_test",
        patsight_url="https://patsight.example",
        job_store=None,
    )

    with pytest.raises(PatSightError, match="not found"):
        client.extract_molecules_from_image(str(tmp_path / "missing.png"))

    no_ext = tmp_path / "structure"
    no_ext.write_bytes(b"fake")
    with pytest.raises(PatSightError, match="no extension"):
        client.extract_molecules_from_image(str(no_ext))
    assert session.calls == []


def test_image_extract_cli_prints_response(monkeypatch, capsys) -> None:
    calls: list[tuple[str, str]] = []

    class FakeClient:
        def extract_molecules_from_image(self, image_path: str, *, label: str):
            calls.append((image_path, label))
            return {"code": 1, "data": [{"smiles": "CCO"}]}

    monkeypatch.setattr(
        cli_main,
        "create_patsight_client_for_command",
        lambda args, command_name: FakeClient(),
    )
    args = cli_main.build_parser().parse_args(
        ["image", "extract", "--image-path", "structure.png"]
    )
    cli_main.cmd_image_extract(args)

    assert calls == [("structure.png", "molvision")]
    assert json.loads(capsys.readouterr().out)["data"][0]["smiles"] == "CCO"


def test_image_extract_surfaces_backend_error(monkeypatch) -> None:
    class FakeClient:
        def extract_molecules_from_image(self, image_path: str, *, label: str):
            return {"code": 0, "data": {}, "message": "Image could not be parsed"}

    monkeypatch.setattr(
        cli_main,
        "create_patsight_client_for_command",
        lambda args, command_name: FakeClient(),
    )
    args = cli_main.build_parser().parse_args(
        ["image", "extract", "--image-path", "structure.png"]
    )

    with pytest.raises(Exception, match="Image could not be parsed"):
        cli_main.cmd_image_extract(args)
