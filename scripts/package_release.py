#!/usr/bin/env python3
"""把某个平台上的 PyInstaller 产物打成 release 附件。

PyInstaller 不能交叉编译，所以这个脚本只在目标平台上运行（CI 的每个 matrix job
各跑一次）。它负责跑一次冻结后 CLI 的 smoke test、检查 tag、组织文件并生成压缩包；
真正的二进制构建由 workflow 里的 `pyinstaller patsight-cli.spec --noconfirm` 完成。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

APP_NAME = "patsight-cli"
REPO_ROOT = Path(__file__).resolve().parents[1]

# target 名 -> (sys.platform, 允许的 platform.machine())。
# PyInstaller 只能产出当前运行环境的二进制，这里再确认一次，防止把 x64 的产物错标成 arm64。
TARGETS: dict[str, tuple[str, set[str]]] = {
    "windows-x64": ("win32", {"AMD64", "x86_64"}),
    "linux-x64": ("linux", {"x86_64", "AMD64"}),
    "macos-arm64": ("darwin", {"arm64"}),
    "macos-x64": ("darwin", {"x86_64"}),
}


def _release_tag_matches_version(tag: str, version: str) -> bool:
    """参数：tag、version；返回：bool；描述：正式 tag 必须等于 v{version}，允许预发布后缀。"""
    expected = f"v{version}"
    if tag == expected:
        return True
    return tag.startswith(f"{expected}-") and len(tag) > len(expected) + 1


def _binary_name(target: str) -> str:
    """参数：target；返回：产物文件名；描述：Windows 的 exe 带后缀，其他平台没有。"""
    return f"{APP_NAME}.exe" if target.startswith("windows-") else APP_NAME


def _archive_suffix(target: str) -> str:
    """参数：target；返回：压缩包后缀；描述：Windows 用 zip，macOS/Linux 用保留执行位的 tar.gz。"""
    return "zip" if target.startswith("windows-") else "tar.gz"


def _validate_host(target: str) -> None:
    """参数：target；返回：None；描述：确认当前机器确实是目标平台和架构。"""
    expected_platform, allowed_machines = TARGETS[target]
    machine = platform.machine()
    if sys.platform != expected_platform or machine not in allowed_machines:
        raise SystemExit(
            f"target {target} must be built natively, expected "
            f"{expected_platform}/{sorted(allowed_machines)}, got {sys.platform}/{machine}"
        )


def _run_cli(binary: Path, *args: str) -> str:
    """参数：binary、args；返回：stdout；描述：运行冻结后的 CLI，失败时带上 stderr 报错。"""
    try:
        completed = subprocess.run(
            [str(binary), *args],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except OSError as exc:
        raise SystemExit(f"cannot run frozen CLI {binary}: {exc}") from exc
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip() or f"exit {completed.returncode}"
        raise SystemExit(f"frozen CLI failed ({binary} {' '.join(args)}): {detail}")
    return completed.stdout


def verify_binary(binary: Path) -> str:
    """参数：binary；返回：版本号；描述：跑 --version 和 clients，确保冻结产物本身可用。"""
    version_output = _run_cli(binary, "--version").strip()
    if not version_output:
        raise SystemExit(f"{binary} --version produced no output")
    version = version_output.split()[-1]

    try:
        payload = json.loads(_run_cli(binary, "clients"))
    except ValueError as exc:
        raise SystemExit(f"{binary} clients did not output valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise SystemExit(f"{binary} clients output must be a JSON object: {payload!r}")
    clients = payload.get("clients")
    if not isinstance(clients, list) or "patsight" not in clients:
        raise SystemExit(f"{binary} clients does not list the patsight client: {clients!r}")
    return version


def stage_payload(staging: Path, *, repo_root: Path, binary: Path, target: str) -> None:
    """参数：staging/repo_root/binary/target；返回：None；描述：准备压缩包根目录下的全部文件。"""
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    shutil.copy2(binary, staging / _binary_name(target))

    for name in ("LICENSE", "README.md", ".env.example"):
        source = repo_root / name
        if not source.is_file():
            raise SystemExit(f"missing release file: {source}")
        shutil.copy2(source, staging / name)

    source = repo_root / "skills"
    if not source.is_dir():
        raise SystemExit(f"missing skills directory: {source}")
    shutil.copytree(source, staging / "skills")


def _create_zip(staging: Path, archive_path: Path) -> None:
    """参数：staging、archive_path；返回：None；描述：生成 Windows 发布 zip。"""
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(staging.rglob("*")):
            archive.write(path, path.relative_to(staging).as_posix())


def _create_tar_gz(staging: Path, archive_path: Path) -> None:
    """参数：staging、archive_path；返回：None；描述：生成保留 Unix 执行位的 tar.gz。"""
    with tarfile.open(archive_path, "w:gz") as archive:
        for path in sorted(staging.rglob("*")):
            archive.add(path, arcname=path.relative_to(staging).as_posix(), recursive=False)


def create_archive(staging: Path, archive_path: Path, target: str) -> None:
    """参数：staging、archive_path、target；返回：None；描述：按平台选择压缩格式。"""
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    if target.startswith("windows-"):
        _create_zip(staging, archive_path)
    else:
        _create_tar_gz(staging, archive_path)


def sha256_file(path: Path) -> str:
    """参数：path；返回：十六进制摘要；描述：流式计算附件的 SHA256，避免把大文件读进内存。"""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_github_output(values: dict[str, str]) -> None:
    """参数：values；返回：None；描述：把版本和附件路径写给后续 workflow step。"""
    output_path = os.environ.get("GITHUB_OUTPUT", "")
    if not output_path:
        return
    with open(output_path, "a", encoding="utf-8") as handle:
        for key, value in values.items():
            handle.write(f"{key}={value}\n")


def main(argv: list[str] | None = None) -> int:
    """参数：argv；返回：退出码；描述：验证产物、检查 tag 并生成 release 压缩包。"""
    parser = argparse.ArgumentParser(description="Package a frozen patsight-cli release artifact")
    parser.add_argument("--target", required=True, choices=sorted(TARGETS))
    args = parser.parse_args(argv)
    target = args.target

    _validate_host(target)

    dist_dir = REPO_ROOT / "dist"
    binary = dist_dir / _binary_name(target)
    if not binary.is_file():
        raise SystemExit(f"frozen CLI not found: {binary}; run pyinstaller first")

    version = verify_binary(binary)

    tag = os.environ.get("RELEASE_TAG", "").strip()
    if tag and not _release_tag_matches_version(tag, version):
        raise SystemExit(
            f"release tag {tag} does not match packaged version v{version} "
            f"(pre-release suffixes such as v{version}-rc.1 are allowed); "
            "update pyproject.toml and src/patsight_cli/__init__.py first"
        )

    name = f"{APP_NAME}-{version}-{target}"
    archive_path = dist_dir / f"{name}.{_archive_suffix(target)}"
    staging = REPO_ROOT / "build" / "release" / name
    stage_payload(staging, repo_root=REPO_ROOT, binary=binary, target=target)
    create_archive(staging, archive_path, target)

    digest = sha256_file(archive_path)
    relative_archive = archive_path.relative_to(REPO_ROOT).as_posix()
    print(f"Packaged {relative_archive}")
    print(f"SHA256 {digest}  {archive_path.name}")
    _write_github_output(
        {
            "version": version,
            "archive": relative_archive,
            "sha256": digest,
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
