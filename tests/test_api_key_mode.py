"""验证 API Key 模式：不登录 OPS、不刷新 token、Key 被拒时不再重试。

Key 模式的意义是让 Agent 直接用 Key 调接口。如果它仍会尝试登录或刷新，
缺账号密码的环境会在真正发请求之前就失败，而且报错会指向登录而不是 Key。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import os
from typing import Any

import pytest
import requests

from patsight_cli.clients.patsight import PatSightClient
from patsight_cli.exceptions import LoginError
from patsight_cli.clients.patsight import PatSightAuthError, PatSightError


class FakeSession:
    """记录请求，按预设脚本返回状态码，不发网络。"""

    def __init__(self, status_codes: Optional[List[int]] = None) -> None:
        self.headers: Dict[str, str] = {}
        self.status_codes = list(status_codes or [200])
        self.calls: List[Dict[str, Any]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        self.calls.append({"method": method, "url": url, "headers": dict(self.headers)})
        code = self.status_codes.pop(0) if len(self.status_codes) > 1 else self.status_codes[0]
        response = requests.Response()
        response.status_code = code
        response.url = url
        response._content = b'{"code": 0, "data": {}}'
        return response


def make_client(monkeypatch, session: FakeSession, **kwargs: Any) -> PatSightClient:
    for name in (
        "PATSIGHT_TOKEN",
        "PATSIGHT_API_KEY",
        "PATSIGHT_ACCOUNT",
        "PATSIGHT_OPS_ACCOUNT",
        "PATSIGHT_PASSWORD",
        "PATSIGHT_OPS_PASSWORD",
    ):
        monkeypatch.delenv(name, raising=False)
    kwargs.setdefault("job_store", None)
    return PatSightClient(session=session, **kwargs)


def test_api_key_is_sent_without_logging_in(monkeypatch) -> None:
    """参数：无；返回：None；描述：Key 模式下直接把 Key 放进 Authorization，不调 OPS。"""
    session = FakeSession([200])
    client = make_client(monkeypatch, session, api_key="xak_abc")

    assert client.sess.headers["Authorization"] == "xak_abc"

    client._request("GET", "https://example.com/anything")

    assert session.calls[0]["headers"]["Authorization"] == "xak_abc"
    assert all("xops" not in call["url"] for call in session.calls)


def test_explicit_token_is_not_overridden_by_env_api_key(monkeypatch) -> None:
    """显式 token 不能被环境中的 API key 悄悄替换账号。"""
    monkeypatch.setenv("PATSIGHT_API_KEY", "xak_env")
    session = FakeSession([200])
    monkeypatch.setattr(PatSightClient, "verify_ops_token", lambda self, token: {"code": 0})

    client = PatSightClient(session=session, token="explicit-token", job_store=None)

    assert client.api_key is None
    assert client.sess.headers["Authorization"] == "explicit-token"


def test_explicit_api_key_still_overrides_env(monkeypatch) -> None:
    """显式 api_key 仍优先于环境 Key。"""
    monkeypatch.setenv("PATSIGHT_API_KEY", "xak_env")
    session = FakeSession([200])

    client = PatSightClient(session=session, api_key="xak_explicit", job_store=None)

    assert client.api_key == "xak_explicit"
    assert client.sess.headers["Authorization"] == "xak_explicit"


def test_explicit_api_key_is_trimmed(monkeypatch) -> None:
    """参数：无；返回：None；描述：误带空白或换行的 Key 不应原样塞进请求头。"""
    session = FakeSession([200])
    client = make_client(monkeypatch, session, api_key=" xak_trimmed\n")

    assert client.api_key == "xak_trimmed"
    assert client.sess.headers["Authorization"] == "xak_trimmed"


def test_whitespace_env_api_key_does_not_enter_key_mode(monkeypatch) -> None:
    """参数：无；返回：None；描述：纯空白的 PATSIGHT_API_KEY 不能压过登录凭证。"""
    for name in (
        "PATSIGHT_TOKEN",
        "PATSIGHT_ACCOUNT",
        "PATSIGHT_OPS_ACCOUNT",
        "PATSIGHT_PASSWORD",
        "PATSIGHT_OPS_PASSWORD",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PATSIGHT_API_KEY", "   \n")
    monkeypatch.setattr(PatSightClient, "login", lambda self: None)
    session = FakeSession([200])

    client = PatSightClient(session=session, job_store=None)

    assert client.api_key is None


@pytest.mark.parametrize(
    "credentials",
    [{"account": "explicit-account"}, {"password": "explicit-password"}],
    ids=["account", "password"],
)
def test_explicit_legacy_credentials_are_not_overridden_by_env_api_key(
    monkeypatch, credentials
) -> None:
    """参数：credentials；返回：None；描述：显式账号或密码不能被环境 Key 悄悄换掉。"""
    monkeypatch.setenv("PATSIGHT_API_KEY", "xak_env")
    monkeypatch.setattr(PatSightClient, "login", lambda self: None)
    session = FakeSession([200])

    client = PatSightClient(session=session, job_store=None, **credentials)

    assert client.api_key is None


def test_api_key_is_read_from_env(monkeypatch) -> None:
    """参数：无；返回：None；描述：PATSIGHT_API_KEY 与 --api-key 等价。"""
    monkeypatch.setenv("PATSIGHT_API_KEY", "xak_from_env")
    session = FakeSession([200])

    client = PatSightClient(session=session, job_store=None)

    assert client.api_key == "xak_from_env"
    assert client.sess.headers["Authorization"] == "xak_from_env"


def test_api_key_mode_needs_no_account_or_password(monkeypatch) -> None:
    """参数：无；返回：None；描述：没有账号密码也不该报登录错误。"""
    session = FakeSession([200])

    client = make_client(monkeypatch, session, api_key="xak_abc")

    assert client.account is None
    assert client.password is None


def test_rejected_key_is_not_retried(monkeypatch) -> None:
    """参数：无；返回：None；描述：401 说明 Key 失效，重试只会重复失败。"""
    session = FakeSession([401])
    client = make_client(monkeypatch, session, api_key="xak_abc")

    with pytest.raises(PatSightAuthError) as exc:
        client._request("GET", "https://example.com/anything")

    assert len(session.calls) == 1
    assert "HTTP 401" in str(exc.value)


def test_token_mode_second_401_is_an_auth_error(monkeypatch) -> None:
    """参数：无；返回：None；描述：刷新后仍 401 必须保持认证错误，不能让上层把它当成单任务失败。"""
    session = FakeSession([401, 401])
    monkeypatch.setattr(PatSightClient, "verify_ops_token", lambda self, token: {"code": 0})
    client = make_client(monkeypatch, session, token="jwt-token")
    refreshed: List[bool] = []

    monkeypatch.setattr(client, "refresh_token", lambda: refreshed.append(True))

    with pytest.raises(PatSightAuthError) as exc:
        client._request("GET", "https://example.com/anything")

    assert refreshed == [True]
    assert len(session.calls) == 2
    assert "HTTP 401" in str(exc.value)


def test_token_mode_still_refreshes_once(monkeypatch) -> None:
    """参数：无；返回：None；描述：JWT 路径的原有行为不变。"""
    session = FakeSession([401, 200])
    # login() 会先校验既有 token，这里让它通过，才能走到 401 刷新分支
    monkeypatch.setattr(PatSightClient, "verify_ops_token", lambda self, token: {"code": 0})
    client = make_client(monkeypatch, session, token="jwt-token")
    refreshed: List[bool] = []

    monkeypatch.setattr(client, "refresh_token", lambda: refreshed.append(True))

    client._request("GET", "https://example.com/anything")

    assert refreshed == [True]
    assert len(session.calls) == 2


def test_login_without_key_or_credentials_still_fails(monkeypatch) -> None:
    """参数：无；返回：None；描述：两种凭据都没有时，仍然必须报登录错误。"""
    session = FakeSession([200])

    with pytest.raises(LoginError):
        make_client(monkeypatch, session)


def test_api_key_is_never_persisted(monkeypatch) -> None:
    """参数：无；返回：None；描述：Key 只用于本次请求，不写进 token 存储也不进环境变量。

    Key 长期有效且能消耗组织额度，落盘就多一份泄露面。store 在构造前就挂上，
    这样构造期那次 login() 也在观测范围内。
    """
    session = FakeSession([200])
    saved: List[Any] = []

    class RecordingStore:
        def get_token(self, key: str) -> None:
            return None

        def save_token(self, key: str, value: str) -> None:
            saved.append((key, value))

    client = make_client(monkeypatch, session, api_key="xak_secret", job_store=RecordingStore())

    assert client.sess.headers["Authorization"] == "xak_secret"
    assert client.token is None
    assert "PATSIGHT_TOKEN" not in os.environ
    assert saved == []


def test_profile_api_key_overrides_the_env_var_only_when_non_empty(tmp_path, monkeypatch):
    """参数：无；返回：None；描述：pin 住配置文件的 api_key 与 PATSIGHT_API_KEY 的优先级。

    这条优先级是运维会踩的坑：留在已提交文件里的旧 key 会静默压过运维设的环境变量，
    现象像"key 错了"，实际是"读错了文件"。空串和 null 不算设了值——它们没有覆盖能力，
    否则想临时取消文件里的配置就只能改文件。
    """
    import yaml

    from patsight_cli.clients.patsight import PatSightClient
    from patsight_cli.config import load_yaml_config, merge_client_kwargs

    monkeypatch.setenv("PATSIGHT_API_KEY", "xak_from_env")

    def effective_key(body):
        # 用 CLI 读的那种结构：profile = {client_type, params:{...}}，只有 params 进客户端。
        # 第一个参数传空字典，因为这里只比"文件值与环境变量"的优先级，命令行覆盖不参与。
        path = tmp_path / "profile.yaml"
        params = {"base_url": "https://x"}
        if body is not _MISSING:
            params["api_key"] = body
        data = {"profiles": {"p": {"client_type": "patsight", "params": params}}}
        path.write_text(yaml.safe_dump(data), encoding="utf-8")
        profile = load_yaml_config(str(path))["profiles"]["p"]
        kwargs = merge_client_kwargs({}, profile.get("params", {}))
        return PatSightClient(**kwargs).api_key

    assert effective_key("xak_from_file") == "xak_from_file"
    assert effective_key("") == "xak_from_env"
    assert effective_key(None) == "xak_from_env"
    assert effective_key(_MISSING) == "xak_from_env"


_MISSING = object()


def test_example_profile_only_uses_kwargs_the_client_accepts():
    """参数：无；返回：None；描述：docs/examples/profile.yaml 里的键必须都是客户端认的。

    示例是用户第一次照抄的东西，写错一个键名（api-key、apikey）只会表现为"配置没生效"，
    而且是在他们自己的环境里。这条把示例和加载代码绑在一起：客户端不认的键在这里就报错。
    """
    import pathlib

    import yaml

    import inspect
    import re

    from patsight_cli.clients.patsight import PatSightClient

    example = pathlib.Path(__file__).resolve().parent.parent / "docs" / "examples" / "profile.yaml"
    profiles = yaml.safe_load(example.read_text(encoding="utf-8"))["profiles"]
    assert profiles, "示例里一个 profile 都没有"

    # 用签名校验而不是真的构造：构造会去登录，而这里只想确认键名拼对了。
    accepted = set(inspect.signature(PatSightClient.__init__).parameters) - {"self"}
    assert "api_key" in accepted, "客户端不再收 api_key，示例里的用法过期了"

    for name, profile in profiles.items():
        params = profile.get("params", {})
        unknown = set(params) - accepted
        assert not unknown, f"示例 profile {name!r} 用了客户端不接受的键：{sorted(unknown)}"

    # 注释掉的行才是用户真正会照抄的（api_key 就是注释着的，safe_load 读不到它）。
    # 只认形如 "# key: value" 的注释，散文行以大写字母或非键名开头，不会被当成键。
    documented = {
        match.group(1)
        for match in re.finditer(
            r"^\s*#\s*([a-z_][a-z0-9_]*)\s*:", example.read_text(encoding="utf-8"), re.MULTILINE
        )
    }
    assert "api_key" in documented, "示例里没有 api_key 的用法示范"
    unknown = documented - accepted
    assert not unknown, f"示例注释里的键名客户端不接受：{sorted(unknown)}"


def test_auth_failure_has_one_exit_code_whichever_layer_raises_it(monkeypatch):
    """同一个 401，无论从哪一层冒出来，退出码都要一样。

    _request 直接抛的 PatSightAuthError 以前落进顶层 `except Exception`，exit 3
    "unexpected error"；而 submit_job 用 `except Exception` 把它包成 SubmitError，
    走 ClientError 分支 exit 2。同一件事两种退出码，按退出码判断的脚本会分叉。
    """
    import importlib

    # patsight_cli.cli 的 __init__ 导出了同名函数，from ... import main 拿到的是函数
    # 而不是模块，patch 会打不到 setup_logging。
    main_module = importlib.import_module("patsight_cli.cli.main")
    from patsight_cli.clients.patsight import PatSightAuthError, PatSightError
    from patsight_cli.exceptions import SubmitError

    def run_with(exc):
        # func 挂在类上会被当成方法，调用时多传一个 self
        def boom(_self, _args):
            raise exc

        monkeypatch.setattr(main_module, "setup_logging", lambda *_: None)
        monkeypatch.setattr(main_module, "build_parser", lambda: type("P", (), {"parse_args": lambda _self: type("A", (), {"func": boom, "verbose": False})()})())
        try:
            main_module.main()
        except SystemExit as e:
            return e.code
        raise AssertionError("main() 没有退出")

    direct = run_with(PatSightAuthError("PatSight rejected the request (HTTP 401)"))
    permanent = run_with(PatSightError("Request failed: GET /api/tasks (HTTP 403)"))
    wrapped = run_with(SubmitError("submit_job failed: PatSight rejected the request (HTTP 401)"))

    assert direct == permanent == wrapped == 2, (
        f"直接抛出={direct}, 永久失败={permanent}, 被包装={wrapped}：同一种失败退出码不一致"
    )


def test_a_permanent_4xx_is_reported_at_once_instead_of_retried(monkeypatch):
    """4xx 不该被当成网络抖动重试。

    raise_for_status 抛的 HTTPError 也是 requests.RequestException，原先被同一条
    except 接住，于是 400/404/422 都会按 max_retries 退避重试一遍——默认配置下
    白等十几秒，报出来的还是同一个结果。分支已经按 AUTH_STATUS / RETRY_STATUS
    分过流，剩下的 4xx 重试没有意义。
    """
    session = FakeSession([404])
    client = make_client(monkeypatch, session, api_key="xak_" + "A" * 32)
    monkeypatch.setattr(client, "_sleep_backoff", lambda _attempt: None)

    with pytest.raises(PatSightError):
        client.list_tasks(folder_id=0)

    assert len(session.calls) == 1, (
        f"404 应该只发 1 次请求，实际发了 {len(session.calls)} 次"
    )


def test_a_retryable_status_still_retries(monkeypatch):
    """上一条的对照：503 仍然要重试，别把"不重试 4xx"做成"什么都不重试"。"""
    session = FakeSession([503])
    client = make_client(monkeypatch, session, api_key="xak_" + "A" * 32)
    monkeypatch.setattr(client, "_sleep_backoff", lambda _attempt: None)

    with pytest.raises(PatSightError, match="HTTP 503"):
        client.list_tasks(folder_id=0)

    assert len(session.calls) == client.config.max_retries + 1, (
        "503 应该按 max_retries 退避重试到上限"
    )


def test_a_non_retryable_5xx_is_not_retried(monkeypatch):
    """501/505 不在 RETRY_STATUS 里，不该因为不是 4xx 就被当成暂时性故障。"""
    session = FakeSession([501])
    client = make_client(monkeypatch, session, api_key="xak_" + "A" * 32)
    monkeypatch.setattr(client, "_sleep_backoff", lambda _attempt: None)

    with pytest.raises(PatSightError, match="HTTP 501"):
        client.list_tasks(folder_id=0)

    assert len(session.calls) == 1


def test_api_key_mode_does_not_read_or_keep_stored_token(monkeypatch) -> None:
    class Store:
        def get_token(self, _key):
            raise AssertionError("API-key mode must not read the legacy token store")

    monkeypatch.setenv("PATSIGHT_TOKEN", "legacy-token")
    session = FakeSession([200])

    client = PatSightClient(session=session, api_key="xak_abc", job_store=Store())

    assert client.token is None
    assert client.sess.headers["Authorization"] == "xak_abc"
