"""验证 PatSight CLI 本地 SQLite 持久化行为。"""

from __future__ import annotations

from pathlib import Path

from patsight_cli import store as store_module
from patsight_cli.store import JobStatusEnum, JobStore


def _clear_db_env(monkeypatch) -> None:
    """参数：monkeypatch；返回：None；描述：清掉三种 DB 路径环境变量，逼到默认路径分支。"""
    for name in ("PATSIGHT_CLI_CLIENT_DB", "XCLI_CLIENT_DB", "PATSIGHT_CLIENT_DB"):
        monkeypatch.delenv(name, raising=False)


def test_default_state_dir_uses_localappdata_on_windows(tmp_path: Path) -> None:
    """参数：tmp_path；返回：None；描述：Windows 上落 %LOCALAPPDATA%，不写 ~/.local/share。"""
    assert store_module._state_dir_for("nt", str(tmp_path), tmp_path) == tmp_path / "patsight-cli"


def test_default_state_dir_falls_back_to_xdg_when_localappdata_missing(tmp_path: Path) -> None:
    """参数：tmp_path；返回：None；描述：LOCALAPPDATA 缺失时回退 ~/.local/share，不报错。"""
    assert store_module._state_dir_for("nt", "", tmp_path) == (
        tmp_path / ".local" / "share" / "patsight-cli"
    )


def test_default_state_dir_ignores_localappdata_outside_windows(tmp_path: Path) -> None:
    """参数：tmp_path；返回：None；描述：非 Windows 平台即使有 LOCALAPPDATA 也走 XDG 路径。"""
    assert store_module._state_dir_for("posix", str(tmp_path), tmp_path) == (
        tmp_path / ".local" / "share" / "patsight-cli"
    )


def test_default_db_path_uses_state_dir(monkeypatch, tmp_path: Path) -> None:
    """参数：monkeypatch、tmp_path；返回：None；描述：未显式指定时数据库落在状态目录下。"""
    _clear_db_env(monkeypatch)
    monkeypatch.setattr(store_module, "default_state_dir", lambda: tmp_path)

    assert store_module._default_db_path() == str(tmp_path / "tasks.db")


def test_windows_legacy_database_is_copied_to_localappdata(monkeypatch, tmp_path: Path) -> None:
    _clear_db_env(monkeypatch)
    old_home = tmp_path / "home"
    legacy = old_home / ".local" / "share" / "patsight-cli" / "tasks.db"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"legacy-db")
    target = tmp_path / "localappdata" / "patsight-cli" / "tasks.db"
    monkeypatch.setattr(store_module.os, "name", "nt")
    monkeypatch.setattr(store_module.Path, "home", lambda: old_home)
    monkeypatch.setattr(store_module, "default_state_dir", lambda: target.parent)

    assert store_module._default_db_path() == str(target)
    assert target.read_bytes() == b"legacy-db"


def test_default_db_path_env_override_wins(monkeypatch, tmp_path: Path) -> None:
    """参数：monkeypatch、tmp_path；返回：None；描述：显式设了环境变量时优先用它。"""
    _clear_db_env(monkeypatch)
    monkeypatch.setenv("PATSIGHT_CLI_CLIENT_DB", str(tmp_path / "custom.db"))

    assert store_module._default_db_path() == str(tmp_path / "custom.db")


def test_job_store_saves_token_and_job_metadata(tmp_path: Path) -> None:
    """
    参数：(tmp_path: Path)
    返回值：None
    描述：验证 token 和任务元数据可写入并读取。
    """
    store = JobStore(db_path=str(tmp_path / "tasks.db"))

    store.save_token("patsight:default", "token-001")
    store.create_job(
        job_id="job-001",
        client_type="patsight",
        job_type="structureAndActivity",
        input_json='{"job_id": "job-001"}',
        remote_id="demo.pdf",
        status=JobStatusEnum.PENDING.value,
    )

    job = store.get_job("job-001")
    cached = store.get_job_by_remote_id("demo.pdf", "patsight")

    assert store.get_token("patsight:default") == "token-001"
    assert job is not None
    assert job.status == JobStatusEnum.PENDING.value
    assert cached is not None
    assert cached.job_id == "job-001"


def test_job_store_updates_existing_job(tmp_path: Path) -> None:
    """
    参数：(tmp_path: Path)
    返回值：None
    描述：验证重复 job_id 会更新已有任务记录。
    """
    store = JobStore(db_path=str(tmp_path / "tasks.db"))

    store.create_job(
        job_id="job-002",
        client_type="patsight",
        job_type="reaction",
        input_json="{}",
        remote_id="old.pdf",
        status=JobStatusEnum.PENDING.value,
    )
    store.create_job(
        job_id="job-002",
        client_type="patsight",
        job_type="reaction",
        input_json='{"updated": true}',
        remote_id="new.pdf",
        status=JobStatusEnum.DONE.value,
    )

    job = store.get_job("job-002")

    assert job is not None
    assert job.remote_id == "new.pdf"
    assert job.status == JobStatusEnum.DONE.value
