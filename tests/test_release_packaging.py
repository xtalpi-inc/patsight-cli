"""发布附件的生成规则。矩阵少一个目标、包里少一个 skill，都会让用户拿到装不上的包。"""

from __future__ import annotations

import importlib.util
import os
import tarfile
import tomllib
import zipfile
from pathlib import Path

import pytest
import yaml

import patsight_cli

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "release.yml"


def load_release_module():
    """参数：无；返回：scripts/package_release.py 模块；描述：workflow 和测试共用同一份打包实现。"""
    spec = importlib.util.spec_from_file_location("package_release", REPO_ROOT / "scripts" / "package_release.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release = load_release_module()


def make_fake_binary(tmp_path: Path) -> Path:
    """参数：tmp_path；返回：假的可执行文件；描述：只给打包函数用，不执行。"""
    binary = tmp_path / "fake-binary"
    binary.write_text("not a real executable\n", encoding="utf-8")
    binary.chmod(0o755)
    return binary


def workflow_entries() -> dict[str, str]:
    """参数：无；返回：target 到 runner 的映射；描述：从 release workflow 读取构建矩阵。"""
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return {
        entry["target"]: entry["os"]
        for entry in workflow["jobs"]["build"]["strategy"]["matrix"]["include"]
    }


def test_release_workflow_builds_every_supported_target() -> None:
    """参数：无；返回：None；描述：四个平台目标都在原生 runner 上构建，发布任务等全部构建完成。"""
    assert workflow_entries() == {
        "windows-x64": "windows-latest",
        "linux-x64": "ubuntu-22.04",
        "macos-arm64": "macos-15",
        "macos-x64": "macos-15-intel",
    }

    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert workflow["jobs"]["release"]["needs"] == "build"
    assert workflow["jobs"]["release"]["if"] == (
        "github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')"
    )


def test_release_workflow_does_not_interpolate_ref_name_into_shell() -> None:
    """发布 job 有写权限，tag 名不能直接插进 shell 脚本，必须通过环境变量传入。"""
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    publish = next(
        step
        for step in workflow["jobs"]["release"]["steps"]
        if step["name"] == "Publish GitHub release"
    )

    assert "${{ github.ref_name }}" not in publish["run"]
    assert 'tag="$GITHUB_REF_NAME"' in publish["run"]


def test_release_tag_mismatch_message_names_the_package_version(
    monkeypatch, tmp_path: Path
) -> None:
    """错误信息不能把 v{version} 模板当成版本号原样打印。"""
    binary = tmp_path / "dist" / "patsight-cli"
    binary.parent.mkdir(parents=True)
    binary.write_text("fake", encoding="utf-8")
    monkeypatch.setattr(release, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(release, "_validate_host", lambda target: None)
    monkeypatch.setattr(release, "verify_binary", lambda path: "0.2.0")
    monkeypatch.setenv("RELEASE_TAG", "v0.3.0-rc.1")

    with pytest.raises(SystemExit) as excinfo:
        release.main(["--target", "linux-x64"])

    assert "v0.2.0-rc.1" in str(excinfo.value)


def test_release_tag_accepts_the_version_and_prereleases_only() -> None:
    """参数：无；返回：None；描述：tag 必须指向当前版本；预发布后缀可用于验证构建。"""
    assert release._release_tag_matches_version("v0.2.0", "0.2.0")
    assert release._release_tag_matches_version("v0.2.0-rc.1", "0.2.0")
    assert not release._release_tag_matches_version("v0.2.0-", "0.2.0")
    assert not release._release_tag_matches_version("v0.2.1-rc.1", "0.2.0")
    assert not release._release_tag_matches_version("0.2.0", "0.2.0")


@pytest.mark.skipif(os.name == "nt", reason="tar 执行位只在 POSIX 上有意义")
def test_linux_release_archive_keeps_skills_docs_and_executable_bit(tmp_path: Path) -> None:
    """参数：tmp_path；返回：None；描述：Linux 包的二进制可执行，且 skill 和说明文件一起交付。"""
    staging = tmp_path / "staging"
    release.stage_payload(
        staging,
        repo_root=REPO_ROOT,
        binary=make_fake_binary(tmp_path),
        target="linux-x64",
    )
    archive_path = tmp_path / "patsight-cli-9.9.9-linux-x64.tar.gz"
    release.create_archive(staging, archive_path, "linux-x64")

    with tarfile.open(archive_path) as archive:
        names = set(archive.getnames())
        mode = archive.getmember("patsight-cli").mode

    assert {
        "patsight-cli",
        "README.md",
        "LICENSE",
        ".env.example",
        "skills/patsight/SKILL.md",
        "skills/patsight-en/SKILL.md",
    } <= names
    assert mode & 0o111


def test_windows_release_archive_uses_the_exe_name_and_zip(tmp_path: Path) -> None:
    """参数：tmp_path；返回：None；描述：Windows 包是 zip，入口名为 patsight-cli.exe。"""
    staging = tmp_path / "staging"
    release.stage_payload(
        staging,
        repo_root=REPO_ROOT,
        binary=make_fake_binary(tmp_path),
        target="windows-x64",
    )
    archive_path = tmp_path / "patsight-cli-9.9.9-windows-x64.zip"
    release.create_archive(staging, archive_path, "windows-x64")

    with zipfile.ZipFile(archive_path) as archive:
        names = set(archive.namelist())

    assert "patsight-cli.exe" in names
    assert "skills/patsight/scripts/preflight.ps1" in names
    assert "README.md" in names


@pytest.mark.skipif(os.name == "nt", reason="需要 sh 脚本作为假 CLI")
def test_verify_binary_rejects_clients_json_that_is_not_an_object(tmp_path: Path) -> None:
    """参数：tmp_path；返回：None；描述：clients 输出是合法 JSON 但不是对象时报错，不是 AttributeError。"""
    binary = tmp_path / "fake-binary"
    binary.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "--version" ]; then echo "patsight-cli 0.2.0"; exit 0; fi\n'
        'if [ "$1" = "clients" ]; then echo "[1, 2, 3]"; exit 0; fi\n'
        "exit 1\n",
        encoding="utf-8",
    )
    binary.chmod(0o755)

    with pytest.raises(SystemExit) as excinfo:
        release.verify_binary(binary)
    assert "must be a JSON object" in str(excinfo.value)


def test_pyproject_version_matches_the_package_version() -> None:
    """参数：无；返回：None；描述：pip 元数据与 --version 必须报同一个版本。

    版本号在 pyproject.toml 和 src/patsight_cli/__init__.py 各有一份；release 只校验
    tag 与冻结产物，这里把两处的一致性补上。
    """
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == patsight_cli.__version__
