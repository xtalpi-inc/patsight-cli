"""skills 是可交付物，不是随手写的说明。这里锁住几条会静默坏掉的约定。

文档和 CLI 一旦对不上，agent 会照着文档传一个不存在的类型、或者按一个不存在的报错文本
去匹配。报错信息指向的是"类型不存在"或"没匹配上"，看不出根因是文档过期了。

中英两份 skill 是同一套内容的两个语言版本，结构必须一致；这里对两份都跑同一组检查，
另外加一条"英文版里不许出现中文"，免得翻译做了一半留下半句中文。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from patsight_cli.clients.patsight import (
    FAILED_JOB_STATUS,
    JOB_TYPE_TO_API_ACTION,
    SUCCESS_JOB_STATUS,
)

SKILLS_DIR = Path(__file__).resolve().parents[1] / "skills"

_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")

_FIRST_CELL = re.compile(r"^\|\s*`([A-Za-z,]+)`\s*\|", re.MULTILINE)
_BACKTICKED = re.compile(r"`([^`]+)`")


@dataclass(frozen=True)
class Pack:
    """一份可安装的 skill：中英各一份，结构相同、文案各自成文。"""

    lang: str
    skill_dir: Path
    install_doc: Path
    job_type_markers: tuple[str, str]
    command_markers: tuple[str, str]
    done_marker: str
    failed_marker: str
    status_heading: str
    status_heading_split: str


PACKS = [
    Pack(
        lang="zh",
        skill_dir=SKILLS_DIR / "patsight",
        install_doc=SKILLS_DIR / "INSTALL.md",
        job_type_markers=("`--job-type` 决定抽取什么", "只抽部分页面"),
        command_markers=("job-type 取值", "输出 JSON 里主要字段"),
        done_marker="- 完成：",
        failed_marker="- 失败：",
        status_heading="### `status` 是",
        status_heading_split="是",
    ),
    Pack(
        lang="en",
        skill_dir=SKILLS_DIR / "patsight-en",
        install_doc=SKILLS_DIR / "INSTALL.en.md",
        job_type_markers=(
            "`--job-type` decides what is extracted",
            "Use `--pages` for partial documents",
        ),
        command_markers=("job-type values", "Main fields in the JSON output"),
        done_marker="- Done:",
        failed_marker="- Failed:",
        status_heading="### `status` is",
        status_heading_split="is",
    ),
]

PACK_IDS = [pack.lang for pack in PACKS]


def code_block_lines(text: str) -> list[str]:
    """参数：markdown 文本；返回：所有 ``` 围栏内的行；描述：只校验真正会被执行的部分。"""
    lines = text.splitlines()
    inside = False
    collected: list[str] = []
    for line in lines:
        if line.startswith("```"):
            inside = not inside
            continue
        if inside:
            collected.append(line)
    return collected


def read_frontmatter(path: Path) -> dict:
    """参数：path；返回：frontmatter 字典；描述：SKILL.md 头部必须是合法 YAML。"""
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{path} 必须以 --- 开头"
    _, frontmatter, _ = text.split("---", 2)
    return yaml.safe_load(frontmatter)


def slice_between(text: str, start_marker: str, end_marker: str) -> str:
    """参数：文本与两个锚点；返回：中间片段；描述：用来只检查某一节，避免误抓别的表格。"""
    start = text.index(start_marker)
    end = text.index(end_marker, start)
    return text[start:end]


def documented_job_types(text: str, start_marker: str, end_marker: str) -> set[str]:
    """参数：文档与该节锚点；返回：表格首列里的任务类型；描述：从 job-type 表取值。"""
    return set(_FIRST_CELL.findall(slice_between(text, start_marker, end_marker)))


def pack_docs(pack: Pack) -> list[Path]:
    """参数：pack；返回：这份 skill 的正文文档；描述：几条文档规则要覆盖的全集。"""
    return [
        pack.skill_dir / "SKILL.md",
        pack.skill_dir / "references" / "commands.md",
        pack.skill_dir / "references" / "troubleshooting.md",
    ]


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_skill_frontmatter_declares_name_and_cli_range(pack: Pack) -> None:
    """参数：pack；返回：None；描述：name 与 CLI 版本约束必须存在且格式正确。"""
    meta = read_frontmatter(pack.skill_dir / "SKILL.md")

    # 装到 skills 目录后目录名就是 skill 名，两者不一致客户端会加载不到
    assert meta["name"] == pack.skill_dir.name
    assert meta["description"].strip()
    assert meta["metadata"]["patsight-cli"].startswith(">=")


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_referenced_files_exist(pack: Pack) -> None:
    """参数：pack；返回：None；描述：SKILL.md 指到的文件都要真的在。"""
    for relative in (
        "references/commands.md",
        "references/troubleshooting.md",
        "scripts/preflight.sh",
        "scripts/preflight.ps1",
    ):
        path = pack.skill_dir / relative
        assert path.is_file(), f"{pack.lang}: 缺少 {relative}"
        assert path.stat().st_size > 0, f"{pack.lang}: {relative} 是空的"


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_install_doc_points_at_the_skill_directory(pack: Pack) -> None:
    """参数：pack；返回：None；描述：安装说明里的拷贝源必须和实际目录一致。"""
    install = pack.install_doc.read_text(encoding="utf-8")

    assert f"skills/{pack.skill_dir.name}" in install
    assert "preflight.sh" in install


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_install_doc_lists_every_prebuilt_platform(pack: Pack) -> None:
    """参数：pack；返回：None；描述：安装说明要给出所有 release 平台，不能让用户猜包名。"""
    install = pack.install_doc.read_text(encoding="utf-8")

    for target in ("windows-x64", "macos-arm64", "macos-x64", "linux-x64"):
        assert target in install, f"{pack.lang}: 安装说明缺少 {target}"


def test_both_languages_have_the_same_layout() -> None:
    """参数：无；返回：None；描述：两份 skill 的文件集合必须一致。

    少拷一个文件不会报错，只会让另一个语言的 agent 找不到先决条件。
    """
    layouts = {}
    for pack in PACKS:
        layouts[pack.lang] = {
            path.relative_to(pack.skill_dir) for path in pack.skill_dir.rglob("*") if path.is_file()
        }

    zh, en = (layouts[pack.lang] for pack in PACKS)
    assert zh == en, f"两份 skill 文件不一致：只在中文 {zh - en}，只在英文 {en - zh}"


def test_english_pack_contains_no_chinese() -> None:
    """参数：无；返回：None；描述：英文版里不许残留中文。

    翻译漏一段是最常见的坏法：英文用户照着中文段落去操作，等于没翻译。
    """
    en = next(pack for pack in PACKS if pack.lang == "en")
    offenders = []
    for path in [en.install_doc, *en.skill_dir.rglob("*")]:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for line_no, line in enumerate(text.splitlines(), 1):
            if _CJK.search(line):
                offenders.append(f"{path.relative_to(SKILLS_DIR)}:{line_no}: {line.strip()}")

    assert not offenders, "英文版里出现了中文：\n" + "\n".join(offenders)


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_documented_job_types_match_the_cli_exactly(pack: Pack) -> None:
    """参数：pack；返回：None；描述：文档里的任务类型与 CLI 支持的必须一模一样。

    查的是相等，不是包含：文档多写一个 CLI 已删掉的类型同样是坏文档。
    """
    expected = set(JOB_TYPE_TO_API_ACTION)
    skill_start, skill_end = pack.job_type_markers
    command_start, command_end = pack.command_markers

    in_skill = documented_job_types(
        (pack.skill_dir / "SKILL.md").read_text(encoding="utf-8"),
        skill_start,
        skill_end,
    )
    in_commands = documented_job_types(
        (pack.skill_dir / "references" / "commands.md").read_text(encoding="utf-8"),
        command_start,
        command_end,
    )

    assert in_skill == expected, f"{pack.lang} SKILL.md 与 CLI 不一致：{in_skill ^ expected}"
    assert in_commands == expected, f"{pack.lang} commands.md 与 CLI 不一致：{in_commands ^ expected}"


@pytest.mark.parametrize(
    "pack,marker,expected",
    [
        (pack, marker, expected)
        for pack in PACKS
        for marker, expected in (
            (pack.done_marker, SUCCESS_JOB_STATUS),
            (pack.failed_marker, FAILED_JOB_STATUS),
        )
    ],
    ids=[f"{pack.lang}-{name}" for pack in PACKS for name in ("done", "failed")],
)
def test_documented_job_status_sets_match_the_cli(pack: Pack, marker: str, expected: set[str]) -> None:
    """参数：pack、marker、expected；返回：None；描述：status 取值也要和 CLI 的归类一致。"""
    skill = (pack.skill_dir / "SKILL.md").read_text(encoding="utf-8")
    line = next(line for line in skill.splitlines() if line.startswith(marker))

    assert set(_BACKTICKED.findall(line)) == set(expected)


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_preflight_is_executable_and_syntactically_valid(pack: Pack) -> None:
    """参数：pack；返回：None；描述：自检脚本要能被执行，且 bash 语法正确。"""
    script = pack.skill_dir / "scripts" / "preflight.sh"
    assert script.is_file()

    if os.name == "nt":
        pytest.skip("执行位在 Windows 上没有意义")
    assert script.stat().st_mode & 0o111, f"{pack.lang}: preflight.sh 没有执行权限"

    bash = shutil.which("bash")
    if not bash:
        pytest.skip("本机没有 bash，跳过语法检查")
    subprocess.run([bash, "-n", str(script)], check=True)


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_troubleshooting_lists_the_same_failure_states(pack: Pack) -> None:
    """参数：pack；返回：None；描述：两处文档写的失败终态必须一致。"""
    troubleshooting = (pack.skill_dir / "references" / "troubleshooting.md").read_text(encoding="utf-8")
    heading = next(
        line for line in troubleshooting.splitlines() if line.startswith(pack.status_heading)
    )

    # 标题里的 `status` 是字段名，不是取值，从字段名之后开始取
    values = heading.split(pack.status_heading_split, 1)[1]

    assert set(_BACKTICKED.findall(values)) == set(FAILED_JOB_STATUS)


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_declared_cli_range_covers_the_package_version(pack: Pack) -> None:
    """参数：pack；返回：None；描述：frontmatter 的下界必须等于当前包的 major.minor。

    升到 0.3 时忘了改 SKILL.md，自检会把所有人判成版本不符；反过来写成更宽松的
    约束，等于没检查。
    """
    import patsight_cli

    meta = read_frontmatter(pack.skill_dir / "SKILL.md")
    constraint = meta["metadata"]["patsight-cli"]
    lower = re.match(r">=\s*([0-9]+\.[0-9]+)", constraint)

    assert lower, f"{pack.lang}: 版本约束写法无法解析：{constraint}"
    assert lower.group(1) == ".".join(patsight_cli.__version__.split(".")[:2]), (
        f"{pack.lang}: SKILL.md 要求 {constraint}，但包版本是 {patsight_cli.__version__}"
    )


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_docs_match_errors_by_substring_not_whole_sentence(pack: Pack) -> None:
    """参数：pack；返回：None；描述：文档不能把整句报错当成匹配锚点。

    报错文本是 CLI 的实现细节，措辞会变；让 agent 拿整句去对，改一次措辞文档就静默失效。
    """
    # 整句报错不能当匹配锚点：措辞一改，文档就静默失效
    banned = ("`PatSight rejected the request (HTTP 401)`",)

    for doc in pack_docs(pack):
        text = doc.read_text(encoding="utf-8")
        for phrase in banned:
            assert phrase not in text, f"{doc.name} 把整句报错当成了匹配锚点：{phrase}"


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_prose_does_not_repeat_a_version_number(pack: Pack) -> None:
    """参数：pack；返回：None；描述：版本约束只有 frontmatter 一份。

    正文里再写一遍 "0.2.x"，升级时就会漏改，而漏改的那份正是 agent 会读的。
    """
    docs = [pack.install_doc, pack.skill_dir / "references" / "commands.md", pack.skill_dir / "references" / "troubleshooting.md"]
    for doc in docs:
        assert not re.search(r"0\.[0-9]+\.x", doc.read_text(encoding="utf-8")), (
            f"{doc.name} 里又写了一遍版本号；只保留 SKILL.md frontmatter 那份"
        )


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_no_doc_hands_out_a_relative_script_path(pack: Pack) -> None:
    """参数：pack；返回：None；描述：agent 的工作目录是用户项目，相对路径必然找不到脚本。

    路径必须要么带占位符（由 agent 替换），要么是绝对风格；裸的 scripts/preflight.sh
    作为命令出现就是错的。
    """
    docs = [*pack_docs(pack), pack.install_doc]
    for doc in docs:
        # 只看代码块里的行：正文里提到 `bash scripts/preflight.sh` 是在说它错，不是让人去执行
        for command in code_block_lines(doc.read_text(encoding="utf-8")):
            if "preflight.sh" not in command or not command.strip().startswith("bash"):
                continue
            assert "<" in command, f"{doc.name} 里的调用没有占位符，可能是裸相对路径：{command.strip()}"


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_documented_preflight_paths_resolve_to_the_script(pack: Pack) -> None:
    """参数：pack；返回：None；描述：代码块里的自检路径必须按"相对所在文档"真的能拼到脚本。

    troubleshooting 在 references/ 下，占位符是"本文件所在目录"；只检查有占位符不够，
    少了 ``..`` 一样会指向一个不存在的 references/scripts/preflight.ps1。
    """
    docs = [*pack_docs(pack), pack.install_doc]
    checked = 0
    for doc in docs:
        for command in code_block_lines(doc.read_text(encoding="utf-8")):
            if "preflight.sh" not in command and "preflight.ps1" not in command:
                continue
            assert "<" in command and ">" in command, (
                f"{doc.name} 里的自检调用没有占位符：{command.strip()}"
            )
            # 占位符代表"这份文档所在目录"；把它换成 . 后按文档位置解析路径
            resolved_line = re.sub(r"<[^>]+>", ".", command).replace("\\", "/")
            token = next((part.strip('"\'') for part in resolved_line.split()
                          if "preflight." in part), "")
            assert token, f"{doc.name} 里的自检调用解析不出路径：{command.strip()}"
            assert (doc.parent / token).is_file(), (
                f"{doc.name} 里的路径解析到 {doc.parent / token}，文件不存在：{command.strip()}"
            )
            checked += 1
    assert checked > 0, f"{pack.lang}: 文档里找不到任何自检调用"


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_preflight_reads_the_version_from_the_cli_itself(pack: Pack) -> None:
    """参数：pack；返回：None；描述：冻结成 exe 后没有解释器可问，必须先问 CLI 自己的 --version。

    只有 console script 那条路可走时，Windows 上装 exe 的用户会被判成"取不到版本"。
    """
    script = (pack.skill_dir / "scripts" / "preflight.sh").read_text(encoding="utf-8")

    assert "--version" in script


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_powershell_preflight_reads_version_and_gates_on_key(pack: Pack) -> None:
    """参数：pack；返回：None；描述：PowerShell 自检要能识别 exe、支持 --version，并检查 Key 形状。"""
    script = (pack.skill_dir / "scripts" / "preflight.ps1").read_text(encoding="utf-8")

    assert "patsight-cli.exe" in script
    assert "--version" in script
    assert "PATSIGHT_API_KEY" in script
    assert "xak_" in script


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_docs_offer_a_windows_native_preflight(pack: Pack) -> None:
    """参数：pack；返回：None；描述：Windows 没装 bash 时文档必须给出 preflight.ps1 这条路。"""
    install = pack.install_doc.read_text(encoding="utf-8")
    skill = (pack.skill_dir / "SKILL.md").read_text(encoding="utf-8")

    assert "preflight.ps1" in install
    assert "preflight.ps1" in skill


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_powershell_docs_match_script_failure_messages(pack: Pack) -> None:
    """参数：pack；返回：None；描述：PowerShell 脚本里也要有文档承诺的 Key 失败前缀。"""
    troubleshooting = (pack.skill_dir / "references" / "troubleshooting.md").read_text(encoding="utf-8")
    headings = [
        line[len("### `FAIL: "):].rstrip("`")
        for line in troubleshooting.splitlines()
        if line.startswith("### `FAIL: ")
    ]
    script = (pack.skill_dir / "scripts" / "preflight.ps1").read_text(encoding="utf-8")
    for heading in headings:
        assert heading in script, f"{pack.lang}: PowerShell 自检里找不到 {heading}"


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_powershell_preflight_is_utf8_with_bom_for_windows_5_1(pack: Pack) -> None:
    """参数：pack；返回：None；描述：中文 Windows PowerShell 5.1 需要 BOM 才能正确读取脚本。"""
    script = (pack.skill_dir / "scripts" / "preflight.ps1").read_bytes()

    assert script.startswith(b"\xef\xbb\xbf")
    assert b"patsight-cli.exe" in script


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_documented_failure_headings_appear_in_preflight_output(pack: Pack) -> None:
    """参数：pack；返回：None；描述：troubleshooting 的标题必须是自检真正会打出来的前缀。

    标题是 agent 的匹配锚点，写错就等于这条排障指引不存在。每种语言各自成对：英文文档
    配英文脚本。
    """
    troubleshooting = (pack.skill_dir / "references" / "troubleshooting.md").read_text(encoding="utf-8")
    # 标题里的 "FAIL: " 是脚本 printf 前缀，真正写死在消息里的是它之后的部分
    headings = [
        line[len("### `FAIL: "):].rstrip("`")
        for line in troubleshooting.splitlines()
        if line.startswith("### `FAIL: ")
    ]
    assert headings, f"{pack.lang}: troubleshooting 里没有自检失败项"

    script = (pack.skill_dir / "scripts" / "preflight.sh").read_text(encoding="utf-8")
    for heading in headings:
        # 标题写到冒号为止的消息前缀，脚本里必须以它开头
        assert heading in script, f"{pack.lang}: troubleshooting 的标题在 preflight.sh 里找不到：{heading}"


def test_export_and_result_use_one_not_finished_message() -> None:
    """参数：无；返回：None；描述：两条命令的"任务没完成"必须是同一句话。

    措辞一旦分叉，文档就得解释差异，而解释本身又会随代码过期。
    """
    source = (SKILLS_DIR.parent / "src" / "patsight_cli").rglob("*.py")
    messages = set()
    for path in source:
        for line in path.read_text(encoding="utf-8").splitlines():
            if "not finished" in line and "raise" in line:
                match = re.search(r'f"(Job(?: is)? not finished)', line)
                if match:
                    messages.add(match.group(1))

    assert messages == {"Job not finished"}, f"报错文本不统一：{messages}"


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_preflight_bash_variables_are_braced_before_non_ascii(pack: Pack) -> None:
    """参数：pack；返回：None；描述：macOS 自带 Bash 3.2 会把紧贴变量的全角字符首字节吃进变量名。"""
    script = (pack.skill_dir / "scripts" / "preflight.sh").read_text(encoding="utf-8")
    offenders = [
        line
        for line in script.splitlines()
        if re.search(r"\$[A-Za-z_][A-Za-z0-9_]*[^\x00-\x7F]", line)
    ]

    assert not offenders, "变量后紧跟非 ASCII 字符时要用 ${var}：" + "; ".join(offenders)


@pytest.mark.parametrize("pack", PACKS, ids=PACK_IDS)
def test_preflight_version_compare_does_not_use_sort_v(pack: Pack, tmp_path: Path) -> None:
    """参数：pack、tmp_path；返回：None；描述：版本比较不能依赖 GNU sort -V。

    macOS 自带 BSD sort 不认 -V，失败后 stdout 为空，旧实现会把任何版本判成不满足。
    用一个遇到 -V 就报错的假 sort 跑 preflight.sh，确保版本比较仍然正确。
    """
    bash = shutil.which("bash")
    if os.name == "nt" or not bash:
        pytest.skip("Windows 下不跑这个 bash 回归")
    script = pack.skill_dir / "scripts" / "preflight.sh"
    text = script.read_text(encoding="utf-8")

    # 确认实现里不再调用 sort -V（注释里提到它是允许的）
    assert "| sort -V" not in text and "sort -V |" not in text

    # 把新版 CLI 和旧版 CLI 的 --version 输出都写进假 CLI，确认上下界两侧都判对
    import patsight_cli

    fake_cli = tmp_path / "patsight-cli"

    # 假 sort：遇到 -V 就模拟 BSD 的拒绝
    real_sort = shutil.which("sort")
    assert real_sort, "本机找不到 sort，无法构造 macOS 回归环境"
    fake_sort = tmp_path / "sort"
    fake_sort.write_text(
        "#!/bin/sh\n"
        "for a in \"$@\"; do case \"$a\" in -V) echo 'sort: illegal option -- V' >&2; exit 2;; esac; done\n"
        f"exec {real_sort} \"$@\"\n",
        encoding="utf-8",
    )
    fake_sort.chmod(0o755)

    # 把假 CLI 和假 sort 放在 PATH 前面，其余沿用真实环境
    env = dict(os.environ)
    env["PATH"] = f"{tmp_path}:{env.get('PATH', '')}"
    env["PATSIGHT_API_KEY"] = "xak_" + "A" * 16

    current = patsight_cli.__version__
    major = int(current.split(".")[0])
    cases = [
        (current, True, ""),  # 包版本必须落在 >=0.2,<0.3 里
        (f"{major}.0.1", False, ""),  # 低于下界
        (f"{major + 1}.0.0", False, ""),  # 不低于上界
        (
            f"{current}a1",
            True,
            "无法比较" if pack.lang == "zh" else "cannot compare version",
        ),  # 与 PowerShell 一样跳过不可解析的版本，不能按字典序误判
        (
            f"{current}.dev1",
            True,
            "无法比较" if pack.lang == "zh" else "cannot compare version",
        ),  # 非数字的第四段也不能被悄悄截断成前三段
        (
            f"{current}.0",
            True,
            "无法比较" if pack.lang == "zh" else "cannot compare version",
        ),  # 纯数字四段版本要真正走到段数校验，不能被当成三段放过
        (f"{current}\r", True, ""),  # 路径/终端带 CR 时先清洗，不能误成不可比较版本
    ]
    for version, should_pass, expected_warning in cases:
        fake_cli.write_text(
            "#!/bin/sh\n"
            "if [ \"$1\" = 'clients' ]; then echo '{}'; exit 0; fi\n"
            f"if [ \"$1\" = '--version' ]; then echo 'patsight-cli {version}'; exit 0; fi\n"
            "exit 0\n",
            encoding="utf-8",
        )
        fake_cli.chmod(0o755)
        completed = subprocess.run(
            [bash, str(script)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
        )
        passed = completed.returncode == 0
        assert passed == should_pass, (
            f"{version}: 预期 {'通过' if should_pass else '不通过'}，"
            f"实际退出码 {completed.returncode}：{completed.stdout}{completed.stderr}"
        )
        warning_text = "无法比较" if pack.lang == "zh" else "cannot compare version"
        if expected_warning:
            assert expected_warning in completed.stderr
        else:
            assert warning_text not in completed.stderr
