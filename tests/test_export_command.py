"""验证 export 命令在任务未完成时的分支。

这条路径以前没有测试。它读的完成状态集合曾经是内联的一份副本，改回常量引用后又出现过
"函数末尾才 import、前面已经在用"的顺序错误——两种情况都只在真正调 export 时才暴露。
"""

from __future__ import annotations

from typing import Any, Dict

import pytest

import importlib

from patsight_cli.clients.patsight import SUCCESS_JOB_STATUS, PatSightClient

# patsight_cli.cli 把命令函数 main 导出成了同名属性，会盖住子模块；
# 用 importlib 拿真正的模块对象，才能 monkeypatch 里面的名字。
cli_main = importlib.import_module("patsight_cli.cli.main")
from patsight_cli.exceptions import ExportError


class FakeClient(PatSightClient):
    """继承真实客户端，跳过 __init__ 和 login，只保留 export 路径要用的方法。

    cmd_export 里有 isinstance 检查，假类必须是它的子类才走得下去。
    """

    def __init__(self, status: str) -> None:
        self.status = status
        self.folder_id = 0
        self.exported: list[Any] = []

    def login(self) -> None:
        return None

    def get_job_status_for_job_id(self, **kwargs: Any) -> Dict[str, Any]:
        return {"status": self.status, "job_id": "job-1", "task_info": {"file_name": "a.pdf"}}

    def export_task(self, task_id: str, **kwargs: Any) -> str:
        self.exported.append(task_id)
        return "/tmp/out.csv"


def make_args(client: FakeClient, monkeypatch: pytest.MonkeyPatch) -> Any:
    """参数：client、monkeypatch；返回：解析好的 argparse 命名空间；描述：复用真实解析器。"""
    monkeypatch.setattr(cli_main, "create_client_from_args", lambda args: client)
    parser = cli_main.build_parser()
    return parser.parse_args(["export", "--job-id", "job-1", "--job-type", "structure"])


@pytest.mark.parametrize("status", ["processing", "submitted", "pending", "running", "unknown"])
def test_export_refuses_unfinished_job(status: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """参数：status；返回：None；描述：任何非完成状态都必须报 Job not finished。"""
    client = FakeClient(status)

    with pytest.raises(ExportError) as exc:
        cli_main.cmd_export(make_args(client, monkeypatch))

    assert "Job not finished" in str(exc.value)
    assert client.exported == []


def test_export_accepts_every_success_status(monkeypatch: pytest.MonkeyPatch) -> None:
    """参数：无；返回：None；描述：成功状态一个都不能被误判成未完成。"""
    for status in sorted(SUCCESS_JOB_STATUS):
        client = FakeClient(status)
        cli_main.cmd_export(make_args(client, monkeypatch))
        assert client.exported, f"{status} 被当成未完成，跳过了导出"
