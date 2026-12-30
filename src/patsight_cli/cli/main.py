"""PatSight CLI 入口，负责参数解析并调度远程任务与共享文件夹命令。"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Callable, Mapping

from dotenv import find_dotenv, load_dotenv

import patsight_cli.clients  # noqa: F401 — register built-in clients
from patsight_cli import __version__
from patsight_cli.base import RemoteJobClient
from patsight_cli.clients.patsight import (
    CLI_JOB_TYPE_CHOICES,
    SUCCESS_JOB_STATUS,
    PatSightAuthError,
    PatSightClient,
    PatSightError,
)
from patsight_cli.activity_rows import (
    activity_rows_from_response,
    filter_activity_rows,
    validate_activity_value_filter,
    write_activity_rows_csv,
)
from patsight_cli.config import load_yaml_config, merge_client_kwargs, resolve_profile
from patsight_cli.edit_ops import (
    EditResult,
    confirm_change,
    find_assay,
    find_molecule,
    molecule_identity,
    preview_diff,
    write_and_readback,
)
from patsight_cli.structure_convert import structure_input_from_smiles
from patsight_cli.exceptions import ClientError, ExportError
from patsight_cli.export.batch_zip import export_patents_to_zip
from patsight_cli.patent_filters import (
    apply_patent_filters,
    has_client_filters,
    has_last_operation_filters,
    patent_rows_from_response,
    task_matches_last_operation_filters,
    validate_last_operation_date_filters,
    with_patent_rows,
)
from patsight_cli.logging_utils import configure_stdout_utf8, setup_logging
from patsight_cli.registry import ClientRegistry
from patsight_cli.reporting.html import generate_patsight_report
from patsight_cli.store import JobStore
from patsight_cli.structure_rows import (
    structure_rows_from_molecules_response,
    structure_rows_from_response,
    write_structure_rows_csv,
)

# 从用户当前工作目录往上找 .env。默认的 find_dotenv() 在非冻结进程里会从调用方
# 文件的目录开始找：console script 位于 site-packages/bin，和用户的工作目录无关，
# 用户放在项目里的 .env 会读不到；exe 冻结后的行为和这里一致。
_env = find_dotenv(usecwd=True)
if _env and os.path.isfile(_env):
    load_dotenv(_env)


def parse_json_or_text(value: str | None) -> Any:
    if value is None:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


def _reject_payload_submit_flag_conflicts(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：阻止 payload 模式下静默忽略结构化 submit 参数。
    """
    if not (getattr(args, "payload_file", None) or getattr(args, "payload", None)):
        return
    conflict_flags = {
        "--pdf-path": getattr(args, "pdf_path", None),
        "--action": getattr(args, "action", None),
        "--job-type": getattr(args, "job_type", None),
        "--folder-id": getattr(args, "folder_id", None),
        "--shared-folder-id": getattr(args, "shared_folder_id", None),
        "--pages": getattr(args, "pages", None),
    }
    used_flags = [flag_name for flag_name, value in conflict_flags.items() if value is not None]
    if used_flags:
        raise ClientError(
            "--payload/--payload-file cannot be combined with submit flags: "
            + ", ".join(used_flags)
        )


def load_payload(args: argparse.Namespace) -> Any:
    _reject_payload_submit_flag_conflicts(args)
    if getattr(args, "payload_file", None):
        content = Path(args.payload_file).read_text(encoding="utf-8")
        return parse_json_or_text(content)
    if getattr(args, "payload", None):
        return parse_json_or_text(args.payload)
    if getattr(args, "pdf_path", None):
        payload: dict[str, Any] = {"pdf_path": args.pdf_path}
        if getattr(args, "action", None):
            payload["action"] = args.action
        else:
            payload["job_type"] = getattr(args, "job_type", None) or "structureAndActivity"
        shared_folder_id = getattr(args, "shared_folder_id", None)
        if shared_folder_id is not None and getattr(args, "folder_id", None) is not None:
            raise ClientError("--shared-folder-id cannot be used together with --folder-id.")
        if shared_folder_id is not None:
            payload["folder_id"] = shared_folder_id
        elif getattr(args, "folder_id", None) is not None:
            payload["folder_id"] = args.folder_id
        if getattr(args, "pages", None):
            payload["pages"] = args.pages
        return payload
    return {}


def build_common_client_kwargs(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "name": args.client_name,
        "workdir": getattr(args, "workdir", None),
        "account": getattr(args, "account", None),
        "token": getattr(args, "token", None),
        "folder_id": getattr(args, "folder_id", None),
        "patsight_url": getattr(args, "patsight_url", None),
        "ops_url": getattr(args, "ops_url", None),
        "base_url": getattr(args, "base_url", None),
        "ops_token_url": getattr(args, "ops_token_url", None),
        "verify_url": getattr(args, "verify_url", None),
        "password": getattr(args, "password", None),
        "api_key": getattr(args, "api_key", None),
    }


def create_client_from_args(args: argparse.Namespace) -> RemoteJobClient:
    config = load_yaml_config(getattr(args, "config", None))
    profile_data = resolve_profile(config, args.profile) if getattr(args, "profile", None) else {}

    client_type = args.client or profile_data.get("client_type")
    if not client_type:
        client_type = "patsight"

    cli_kwargs = build_common_client_kwargs(args)
    merged = merge_client_kwargs(cli_kwargs, profile_data.get("params", {}))
    merged.setdefault("job_store", JobStore())
    return RemoteJobClient.create(client_type=client_type, **merged)


def to_output_payload(obj: Any) -> dict[str, Any]:
    if isinstance(obj, dict):
        return obj
    payload: dict[str, Any] = {}
    for key in ("job_id", "status", "detail", "result", "output_path", "raw"):
        if hasattr(obj, key):
            payload[key] = getattr(obj, key)
    if not payload:
        payload = {"value": repr(obj)}
    return payload


def _print_patsight_submit_hint(submission: dict[str, Any]) -> None:
    job_id = submission.get("job_id")
    if not job_id:
        return
    file_name = submission.get("file_name") or submission.get("file_path", "")
    job_type = submission.get("job_type", "")
    status = submission.get("status", "submitted")
    site = submission.get("site_address", "")
    pdf_slice = submission.get("pdf_slice", "")
    lines = [
        "",
        "━━━ PatSight job submitted ━━━",
        f"  job_id: {job_id}",
        f"  file: {file_name or '-'}",
        f"  type: {job_type or '-'}",
        f"  status: {status}",
    ]
    if pdf_slice:
        lines.append(f"  pages: {pdf_slice}")
    if site:
        lines.append(f"  view: {site}")
    lines.append("")
    print("\n".join(lines), file=sys.stderr)


def cmd_clients(_: argparse.Namespace) -> None:
    print(json.dumps({"clients": ClientRegistry.list_clients()}, ensure_ascii=False, indent=2))


def cmd_login(args: argparse.Namespace) -> None:
    client = create_client_from_args(args)
    client.login()
    print(json.dumps({"ok": True, "client": repr(client)}, ensure_ascii=False, indent=2))


def _validate_remark(value: str | None) -> str | None:
    if value is None:
        return None
    if len(value) > 139:
        raise ClientError("--remark must be at most 139 characters.")
    return value


def _task_id_for_remark(payload: dict[str, Any]) -> int:
    raw_task_id = payload.get("job_id") or payload.get("id")
    if raw_task_id is None:
        raise ClientError("submit succeeded but response did not include a numeric task id for remark.")
    try:
        return int(raw_task_id)
    except (TypeError, ValueError) as exc:
        raise ClientError(f"submit response task id is not numeric: {raw_task_id!r}") from exc


def cmd_submit(args: argparse.Namespace) -> None:
    client = create_client_from_args(args)
    client.login()
    submission = client.submit_job(load_payload(args))
    payload = to_output_payload(submission)
    remark = _validate_remark(getattr(args, "remark", None))
    if remark is not None:
        if not isinstance(client, PatSightClient):
            raise ClientError("submit --remark currently supports PatSight client only")
        remark_task_id = _task_id_for_remark(payload)
        try:
            remark_response = client.set_patent_remark(remark_task_id, remark)
            payload["remark"] = {"ok": True, "response": remark_response}
        except Exception as exc:  # noqa: BLE001
            raise ClientError(
                f"submit succeeded but remark update failed for task_id={remark_task_id}: {exc}"
            ) from exc
    if getattr(client, "client_type", None) == "patsight":
        _print_patsight_submit_hint(payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def cmd_status(args: argparse.Namespace) -> None:
    client = create_client_from_args(args)
    client.login()
    jt = getattr(args, "job_type", None)
    jt_str = jt if isinstance(jt, str) and jt.strip() else ""
    status = client.query_status(args.job_id, job_type=jt_str)
    print(json.dumps(to_output_payload(status), ensure_ascii=False, indent=2))


def _explicit_job_type_from_args(args: argparse.Namespace) -> str | None:
    jt = getattr(args, "job_type", None)
    if isinstance(jt, str) and jt.strip():
        return jt.strip()
    return None


def _resolve_result_job_type(
    client: PatSightClient,
    args: argparse.Namespace,
    status: dict[str, Any] | None = None,
) -> str:
    from patsight_cli.clients.patsight import resolve_job_type_from_status

    payload = status
    if payload is None:
        payload = client.get_job_status_for_job_id(job_id=args.job_id, folder_id=client.folder_id)
    return resolve_job_type_from_status(payload, explicit=_explicit_job_type_from_args(args))


def cmd_result(args: argparse.Namespace) -> None:
    client = create_client_from_args(args)
    client.login()

    if isinstance(client, PatSightClient):
        result = client.fetch_result(
            args.job_id,
            job_type=_explicit_job_type_from_args(args),
            export_type=getattr(args, "export_type", None),
            file_format=getattr(args, "format", None),
        )
    else:
        result = client.fetch_result(args.job_id)

    print(json.dumps(to_output_payload(result), ensure_ascii=False, indent=2))


def cmd_export(args: argparse.Namespace) -> None:
    client = create_client_from_args(args)
    client.login()
    if not isinstance(client, PatSightClient):
        raise ClientError("export currently supports PatSight client only")

    status = client.get_job_status_for_job_id(job_id=args.job_id, folder_id=client.folder_id)
    try:
        jt = _resolve_result_job_type(client, args, status=status)
    except ExportError as exc:
        raise ExportError(
            f"{exc} Pass --job-type explicitly for export validation."
        ) from exc
    task_status = str(status.get("status") or "").strip().lower()
    if task_status not in SUCCESS_JOB_STATUS:
        raise ExportError(f"Job not finished: job_id={args.job_id}, status={status.get('status')}")

    task_info = status.get("task_info") or status
    from patsight_cli.clients.patsight import task_action_from_status, task_id_from_status

    task_id = task_id_from_status(status, args.job_id)
    output_path = client.export_task(
        task_id,
        job_type=jt,  # type: ignore[arg-type]
        export_type=getattr(args, "export_type", None),
        file_format=getattr(args, "format", None),
        file_name=task_info.get("file_name", ""),
        task_action=task_action_from_status(status),
    )
    from patsight_cli.export_options import resolve_export_options

    export_type, file_format = resolve_export_options(
        jt,
        export_type=getattr(args, "export_type", None),
        file_format=getattr(args, "format", None),
    )
    print(
        json.dumps(
            {
                "ok": True,
                "job_id": args.job_id,
                "task_id": task_id,
                "job_type": jt,
                "export_type": export_type,
                "file_format": file_format,
                "output_path": output_path,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def cmd_report(args: argparse.Namespace) -> None:
    if getattr(args, "from_json", None):
        data = json.loads(Path(args.from_json).read_text(encoding="utf-8"))
        inner = data.get("result") if isinstance(data.get("result"), dict) else data
    elif args.job_id:
        client = create_client_from_args(args)
        client.login()
        if not isinstance(client, PatSightClient):
            raise ClientError("report currently supports PatSight client only")
        jr = client.fetch_result(
            args.job_id,
            job_type=_explicit_job_type_from_args(args),
            export_type=getattr(args, "export_type", None),
            file_format=getattr(args, "format", None),
        )
        inner = jr.result if isinstance(jr.result, dict) else {}
    else:
        raise ClientError("report requires --job-id (live fetch) or --from-json")

    out = args.output or "patsight_report.html"
    path = generate_patsight_report(inner, out)
    print(json.dumps({"ok": True, "html_path": path}, ensure_ascii=False, indent=2))


def create_patsight_client_for_command(args: argparse.Namespace, command_name: str) -> PatSightClient:
    """关键参数：(args: argparse.Namespace, command_name: str)
    返回值：PatSightClient
    描述：为 PatSight 专属命令创建并登录客户端。
    """
    client = create_client_from_args(args)
    client.login()
    if not isinstance(client, PatSightClient):
        raise ClientError(f"{command_name} currently supports PatSight client only")
    return client


def _refresh_before(preview: Mapping[str, Any], read: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    latest = read()
    expected = preview["before"]
    fields = tuple(preview["changed_fields"])
    changed = {field: {"observed": latest.get(field), "expected": expected.get(field)} for field in fields if latest.get(field) != expected.get(field)}
    if changed:
        raise ClientError(f"Target changed after preview; read it again before editing: {changed}")
    return latest


def _emit_edit_result(result: Any) -> None:
    payload = {
        "ok": result.status == "written",
        "status": result.status,
        "target": result.target,
        "preview": result.preview,
        "response": result.response,
        "readback": result.readback,
    }
    if result.message:
        payload["message"] = result.message
    print(json.dumps(payload, ensure_ascii=False, indent=2), file=sys.stdout if result.status == "written" else sys.stderr)
    if result.status != "written":
        raise SystemExit(2)


def _confirm_or_emit(args: argparse.Namespace, preview: Mapping[str, Any]) -> None:
    """Stop with a structured response unless the user explicitly confirms."""
    decision = confirm_change(args, preview)
    if decision == "apply":
        return
    message = (
        "Edit cancelled; no write performed."
        if decision == "cancelled"
        else "Preview only. Re-run with --interactive to confirm on stdin, or --yes for an approved script."
    )
    _emit_edit_result(
        EditResult(decision, dict(preview["before"]), dict(preview), {}, None, message)
    )


def _edit_context(args: argparse.Namespace, *, data_type: int | None = None) -> tuple[PatSightClient, int]:
    raw_task_id = getattr(args, "task_id", None)
    if raw_task_id is None:
        raise ClientError("--task-id is required.")
    try:
        task_id = int(raw_task_id)
    except (TypeError, ValueError) as exc:
        raise ClientError("--task-id must be an integer.") from exc
    return create_patsight_client_for_command(args, getattr(args, "edit_command", "edit")), task_id


def _compound_context(
    client: PatSightClient,
    task_id: int,
    args: argparse.Namespace,
    *,
    data_type: int | None = None,
    check_assay: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Resolve a compound and molecule; data_type is 0=bio, 1=ADMET, None=any."""
    response = client.get_task_compounds(
        task_id,
        bioactivity_data_type=1 if data_type == 1 else 0,
    )
    error = _backend_error(response)
    if error:
        raise ClientError(f"read target failed: {error}")
    found = find_molecule(
        response,
        int(args.mol_id),
        property_id=getattr(args, "property_id", None),
        compound_id=getattr(args, "compound_id", None),
        compound_number=getattr(args, "compound_number", None),
        data_type=data_type if check_assay else None,
    )
    return found["compound"], found["molecule"]


def _compound_before(compound: Mapping[str, Any], molecule: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "property_id": compound.get("property_id") or compound.get("id"),
        "compound_id": compound.get("compound_id"),
        "mol_id": molecule.get("id"),
        "smiles": molecule.get("smiles"),
        "iupac_name": molecule.get("iupac_name"),
    }


def _all_task_molecules(client: PatSightClient, task_id: int) -> list[dict[str, Any]]:
    """Fetch every molecule row; IUPAC tasks can span multiple pages."""
    molecules: list[dict[str, Any]] = []
    page = 1
    while True:
        response = client.get_task_molecules(task_id, page=page, per_page=100)
        error = _backend_error(response)
        if error:
            raise ClientError(f"read target failed: {error}")
        page_rows = structure_rows_from_molecules_response(task_id, response)
        molecules.extend(page_rows)
        count = (response.get("data") or {}).get("count")
        if not page_rows or (count is not None and len(molecules) >= int(count)):
            break
        if count is None and len(page_rows) < 100:
            break
        page += 1
    return molecules


def _structure_target(client: PatSightClient, task_id: int, args: argparse.Namespace, *, iupac: bool) -> tuple[dict[str, Any], dict[str, Any]]:
    detail_response = client.get_patent_detail(task_id)
    error = _backend_error(detail_response)
    if error:
        raise ClientError(f"read task failed: {error}")
    detail = detail_response.get("data") or {}
    action_items = {part.strip() for part in str(detail.get("action") or "").split(",") if part.strip()}
    is_iupac = bool(action_items & {"2", "6", "26"})
    if is_iupac != iupac:
        raise ClientError(
            "This task is an IUPAC task; use structure edit-iupac." if is_iupac
            else "This task is not an IUPAC task; use structure edit."
        )
    if any(getattr(args, name, None) is not None for name in ("property_id", "compound_id", "compound_number")):
        raise ClientError("Compound selectors require structure edit-compound, not this command.")
    if iupac:
        rows = _all_task_molecules(client, task_id)
        matches = [row for row in rows if row.get("mol_id") == int(args.mol_id)]
        if len(matches) != 1:
            raise ClientError(f"mol_id {args.mol_id} was not found uniquely in the current structure view.")
        row = matches[0]
        if row.get("property_id") is not None:
            raise ClientError("IUPAC task record unexpectedly belongs to a compound view.")
        return {"task": task_id, "action": detail.get("action"), **molecule_identity(row)}, row
    response = client.get_task_structures(task_id)
    error = _backend_error(response)
    if error:
        raise ClientError(f"read target failed: {error}")
    rows = structure_rows_from_response({"id": task_id}, response)
    matches = [row for row in rows if row.get("mol_id") == int(args.mol_id)]
    if len(matches) != 1:
        raise ClientError(f"mol_id {args.mol_id} was not found uniquely in the current structure view.")
    row = matches[0]
    return {"task": task_id, "action": detail.get("action"), **molecule_identity({**row, "id": row.get("mol_id")}), "property_id": row.get("property_id")}, row


def _structure_readback(client: PatSightClient, task_id: int, mol_id: int, *, iupac: bool) -> dict[str, Any]:
    # The single-molecule endpoint includes iupac_name.  Its SDF can have assay
    # properties appended, so identity is matched on SMILES/name, never raw SDF.
    response = client.get_molecule(task_id, mol_id)
    error = _backend_error(response)
    if error:
        raise ClientError(error)
    return molecule_identity(response.get("data") or {})


def cmd_structure_edit(args: argparse.Namespace) -> None:
    new = structure_input_from_smiles(args.smiles)
    client, task_id = _edit_context(args)
    before, _row = _structure_target(client, task_id, args, iupac=False)
    after = {**before, "smiles": new.smiles}
    preview = preview_diff(before, after, fields=("smiles",))
    _confirm_or_emit(args, preview)
    def write():
        _refresh_before(preview, lambda: _structure_readback(client, task_id, args.mol_id, iupac=False))
        return client.update_task_structure(task_id, args.mol_id, smiles=new.smiles, sdf_str=new.sdf_str)

    result = write_and_readback(
        preview=preview,
        write=write,
        readback=lambda: _structure_readback(client, task_id, args.mol_id, iupac=False),
        fields=("smiles",),
    )
    _emit_edit_result(result)


def cmd_structure_edit_iupac(args: argparse.Namespace) -> None:
    changed_smiles = getattr(args, "smiles", None)
    new_name = getattr(args, "iupac_name", None)
    if changed_smiles is None and new_name is None:
        raise ClientError("Provide --smiles and/or --iupac-name.")
    new = structure_input_from_smiles(changed_smiles) if changed_smiles is not None else None
    client, task_id = _edit_context(args)
    before, _row = _structure_target(client, task_id, args, iupac=True)
    if new_name is not None:
        response = client.convert_iupac_to_smiles(new_name)
        error = _backend_error(response)
        if error:
            raise ClientError(f"IUPAC name conversion failed: {error}")
        parsed = structure_input_from_smiles(str((response.get("data") or {}).get("smiles") or ""))
        if new is None:
            new = parsed
        elif new.canonical_smiles != parsed.canonical_smiles:
            raise ClientError("--smiles does not match the structure resolved from --iupac-name.")
    after = dict(before)
    after["smiles"] = new.smiles
    if new_name is not None:
        after["iupac_name"] = new_name
    else:
        after["iupac_name"] = None
    # Structure-only writes let the server regenerate the name, so only SMILES is compared.
    compared_fields = ("smiles", "iupac_name") if new_name is not None else ("smiles",)
    preview = preview_diff(before, after, fields=compared_fields)
    if new_name is None:
        preview["note"] = "The server will regenerate the IUPAC name from the new structure."
    _confirm_or_emit(args, preview)

    def write():
        _refresh_before(preview, lambda: _structure_readback(client, task_id, args.mol_id, iupac=True))
        return client.update_task_iupac_structure(
            task_id, args.mol_id, smiles=new.smiles, sdf_str=new.sdf_str,
            iupac_name=new_name,
        )

    result = write_and_readback(
        preview=preview,
        write=write,
        readback=lambda: _structure_readback(client, task_id, args.mol_id, iupac=True),
        fields=compared_fields,
    )
    _emit_edit_result(result)


def cmd_compound_structure_edit(args: argparse.Namespace) -> None:
    new = structure_input_from_smiles(args.smiles)
    client, task_id = _edit_context(args)
    data_type = 1 if args.data_type == "admet" else 0
    compound, molecule = _compound_context(
        client, task_id, args, data_type=data_type, check_assay=False
    )
    before = _compound_before(compound, molecule)
    after = {**before, "smiles": new.smiles}
    preview = preview_diff(before, after, fields=("smiles",))
    preview["impact"] = {
        "property_id": before["property_id"],
        "compound_id": before["compound_id"],
        "note": "This structure is shared by the compound's bioactivity and ADMET views.",
    }
    _confirm_or_emit(args, preview)
    property_id = int(before["property_id"])
    def write():
        _refresh_before(preview, lambda: _compound_structure_readback(client, task_id, args, property_id, data_type))
        return client.update_compound_structure(
            task_id, property_id, int(args.mol_id), smiles=new.smiles, sdf_str=new.sdf_str
        )

    result = write_and_readback(
        preview=preview,
        write=write,
        readback=lambda: _compound_structure_readback(client, task_id, args, property_id, data_type),
        fields=("smiles",),
    )
    _emit_edit_result(result)


def _compound_structure_readback(client: PatSightClient, task_id: int, args: argparse.Namespace, property_id: int, data_type: int) -> dict[str, Any]:
    response = client.get_task_compounds(task_id, bioactivity_data_type=data_type)
    error = _backend_error(response)
    if error:
        raise ClientError(error)
    found = find_molecule(
        response, int(args.mol_id), property_id=property_id,
        compound_id=getattr(args, "compound_id", None),
        compound_number=getattr(args, "compound_number", None),
    )
    molecule = found["molecule"]
    return {"smiles": molecule.get("smiles"), "iupac_name": molecule.get("iupac_name")}


def _assay_change(before: Mapping[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    after = dict(before)
    for field, flag in (("bioassay_model", "model"), ("measurement_parameter", "parameter"),
                        ("unit", "unit"), ("qualitative_value", "value")):
        value = getattr(args, flag, None)
        if value is not None:
            after[field] = value
    for field in ("bioassay_model", "measurement_parameter", "unit", "qualitative_value"):
        after[field] = str(after.get(field) or "").strip()
    limits = {
        "bioassay_model": 1000,
        "measurement_parameter": 100,
        "unit": 50,
        "qualitative_value": 100,
    }
    for field, limit in limits.items():
        if len(after[field]) > limit:
            raise ClientError(f"{field} is longer than {limit} characters.")
    if not any(after[field] for field in limits):
        raise ClientError("bioassay_model, measurement_parameter, unit, and qualitative_value cannot all be empty.")
    return after


def cmd_activity_edit(args: argparse.Namespace) -> None:
    client, task_id = _edit_context(args)
    data_type = 1 if args.data_type == "admet" else 0
    compound, molecule = _compound_context(client, task_id, args, data_type=data_type)
    property_id = int(compound.get("property_id") or compound.get("id"))
    before = find_assay(compound, task_id, property_id, int(args.assay_id), data_type)
    after = _assay_change(before, args)
    preview = preview_diff(before, after, fields=("bioassay_model", "measurement_parameter", "unit", "qualitative_value"))
    _confirm_or_emit(args, preview)
    writable = {
        "id": int(args.assay_id),
        **{field: after.get(field) for field in ("bioassay_model", "measurement_parameter", "unit", "qualitative_value")},
    }
    def write():
        _refresh_before(preview, lambda: _assay_readback(client, task_id, args, property_id, data_type))
        return client.update_compound_assay(task_id, property_id, [writable])

    result = write_and_readback(
        preview=preview,
        write=write,
        readback=lambda: _assay_readback(client, task_id, args, property_id, data_type),
        fields=("bioassay_model", "measurement_parameter", "unit", "qualitative_value"),
    )
    _emit_edit_result(result)


def _assay_readback(client: PatSightClient, task_id: int, args: argparse.Namespace, property_id: int, data_type: int) -> dict[str, Any]:
    response = client.get_task_compounds(task_id, bioactivity_data_type=data_type)
    error = _backend_error(response)
    if error:
        raise ClientError(error)
    found = find_molecule(
        response, int(args.mol_id), property_id=property_id,
        compound_id=getattr(args, "compound_id", None),
        compound_number=getattr(args, "compound_number", None),
    )
    return find_assay(found["compound"], task_id, property_id, int(args.assay_id), data_type)


def cmd_shared_folder_list(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：列出当前用户可访问的共享文件夹树并输出 JSON。
    """
    client = create_patsight_client_for_command(args, "shared-folder")
    response = client.list_shared_folders(view=args.view)
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def cmd_shared_folder_create(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：创建共享文件夹或其子文件夹并输出后端响应。
    """
    client = create_patsight_client_for_command(args, "shared-folder")
    response = client.create_shared_folder(args.name, parent_id=args.parent_id, view=args.view)
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def cmd_shared_folder_rename(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：重命名共享文件夹并输出后端响应。
    """
    client = create_patsight_client_for_command(args, "shared-folder")
    response = client.rename_shared_folder(args.folder_id, args.name)
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def cmd_shared_folder_delete(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：删除共享文件夹并输出后端响应。
    """
    client = create_patsight_client_for_command(args, "shared-folder")
    response = client.delete_shared_folder(args.folder_id)
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def cmd_shared_folder_members_list(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：列出一级共享文件夹成员并输出后端响应。
    """
    client = create_patsight_client_for_command(args, "shared-folder members")
    response = client.list_shared_folder_members(args.folder_id)
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def cmd_shared_folder_members_add(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：向一级共享文件夹添加成员并输出后端响应。
    """
    client = create_patsight_client_for_command(args, "shared-folder members")
    response = client.add_shared_folder_member(args.folder_id, args.email, role=args.role)
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def cmd_shared_folder_members_remove(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：删除一级共享文件夹中的指定邮箱成员并输出后端响应。
    """
    client = create_patsight_client_for_command(args, "shared-folder members")
    response = client.remove_shared_folder_member(args.folder_id, args.email)
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def cmd_shared_folder_members_role(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：修改一级共享文件夹成员角色并输出后端响应。
    """
    client = create_patsight_client_for_command(args, "shared-folder members")
    response = client.update_shared_folder_member_role(args.folder_id, args.email, args.role)
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def cmd_shared_folder_patents_list(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：列出共享文件夹内专利并输出后端响应。
    """
    client = create_patsight_client_for_command(args, "shared-folder patents")
    response = client.list_shared_folder_patents(args.folder_id)
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def cmd_shared_folder_patents_add(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：将专利加入共享文件夹并输出后端响应。
    """
    client = create_patsight_client_for_command(args, "shared-folder patents")
    response = client.add_shared_folder_patents(args.folder_id, args.task_id)
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def cmd_shared_folder_patents_remove(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：将专利从共享文件夹移出并输出后端响应。
    """
    client = create_patsight_client_for_command(args, "shared-folder patents")
    response = client.remove_shared_folder_patents(args.folder_id, args.task_id)
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def cmd_patent_list(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：分页查询当前用户可访问的专利并输出 JSON。
    """
    _require_fetch_all_for_client_filters(args, "patent list")
    validate_last_operation_date_filters(
        last_operated_after=args.last_operated_after,
        last_operated_before=args.last_operated_before,
    )
    client = create_patsight_client_for_command(args, "patent")
    response = _list_patents_for_args(client, args)
    if has_client_filters(
        remark=args.remark,
        creator_email=args.creator_email,
        unfiled=args.unfiled,
        multi_folder=args.multi_folder,
    ):
        response = apply_patent_filters(
            response,
            folder_id=args.folder_id,
            remark=args.remark,
            creator_email=args.creator_email,
            unfiled=args.unfiled,
            multi_folder=args.multi_folder,
        )
    if has_last_operation_filters(
        last_operator=args.last_operator,
        last_operated_after=args.last_operated_after,
        last_operated_before=args.last_operated_before,
    ):
        response = apply_last_operation_filters(client, response, args)
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def row_task_id(row: dict[str, Any]) -> int | None:
    """关键参数：(row: dict[str, Any])
    返回值：int | None
    描述：读取专利列表行中的数字 task id。
    """
    raw_id = row.get("id") or row.get("task_id")
    if raw_id is None:
        return None
    try:
        return int(raw_id)
    except (TypeError, ValueError):
        return None


def apply_last_operation_filters(
    client: PatSightClient, response: dict[str, Any], args: argparse.Namespace
) -> dict[str, Any]:
    """关键参数：(client: PatSightClient, response: dict[str, Any], args: argparse.Namespace)
    返回值：dict[str, Any]
    描述：调用 editors 接口按最后操作人和最后操作时间过滤专利列表。
    """
    filtered_rows: list[dict[str, Any]] = []
    for row in patent_rows_from_response(response):
        task_id = row_task_id(row)
        if task_id is None:
            continue
        editors_payload = client.list_patent_editors(task_id)
        if task_matches_last_operation_filters(
            editors_payload,
            last_operator=args.last_operator,
            last_operated_after=args.last_operated_after,
            last_operated_before=args.last_operated_before,
        ):
            filtered_rows.append(row)
    return with_patent_rows(response, filtered_rows)


def _require_fetch_all_for_client_filters(args: argparse.Namespace, command_name: str) -> None:
    """关键参数：(args: argparse.Namespace, command_name: str)
    返回值：None
    描述：要求客户端筛选在完整分页数据上执行，避免单页误报。
    """
    if getattr(args, "fetch_all", False):
        return
    if has_client_filters(
        remark=getattr(args, "remark", None),
        creator_email=getattr(args, "creator_email", None),
        unfiled=getattr(args, "unfiled", False),
        multi_folder=getattr(args, "multi_folder", False),
    ) or has_last_operation_filters(
        last_operator=getattr(args, "last_operator", None),
        last_operated_after=getattr(args, "last_operated_after", None),
        last_operated_before=getattr(args, "last_operated_before", None),
    ):
        raise ClientError(f"{command_name} client-side filters require --fetch-all.")


def _patent_list_kwargs(args: argparse.Namespace, *, page: int | None = None) -> dict[str, Any]:
    return {
        "page": page if page is not None else args.page,
        "per_page": args.per_page,
        "sort_by": args.sort_by,
        "sort_dir": args.sort_dir,
        "status": args.status,
        "is_collection": args.is_collection,
        "folder_id": args.folder_id,
        "name": args.name,
        "name_field": args.name_field,
        "searched_smiles": args.searched_smiles,
        "view": args.view,
        "exclude_action": args.exclude_action,
        "last_operator": args.last_operator,
        "last_operated_after": args.last_operated_after,
        "last_operated_before": args.last_operated_before,
    }


def _list_patents_for_args(client: PatSightClient, args: argparse.Namespace) -> dict[str, Any]:
    if not args.fetch_all:
        return client.list_accessible_patents(**_patent_list_kwargs(args))

    per_page = args.per_page or 100
    start_page = args.page or 1
    max_pages = getattr(getattr(client, "config", None), "list_tasks_max_pages", 500)
    merged: dict[str, Any] | None = None
    rows: list[dict[str, Any]] = []
    total_count: int | None = None

    for index in range(max_pages):
        page = start_page + index
        kwargs = _patent_list_kwargs(args, page=page)
        kwargs["per_page"] = per_page
        response = client.list_accessible_patents(**kwargs)
        if merged is None:
            merged = response
        data = response.get("data") if isinstance(response, dict) else None
        if isinstance(data, dict) and isinstance(data.get("count"), int):
            total_count = data["count"]
        page_rows = patent_rows_from_response(response)
        rows.extend(page_rows)
        if not page_rows:
            break
        if total_count is not None and len(rows) >= total_count:
            break

    if merged is None:
        merged = {"code": 1, "data": {"count": 0, "task_info": []}, "error": "", "message": ""}
    data = merged.setdefault("data", {})
    if isinstance(data, dict):
        data["task_info"] = rows
        data["count"] = len(rows)
        data["fetched_all"] = True
    return merged


def cmd_patent_detail(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：查询单篇专利详情并输出 JSON。
    """
    client = create_patsight_client_for_command(args, "patent")
    response = client.get_patent_detail(args.task_id)
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def cmd_patent_editors(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：查询专利最后编辑用户和时间并输出 JSON。
    """
    client = create_patsight_client_for_command(args, "patent")
    response = client.list_patent_editors(args.task_id)
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def cmd_patent_remark_set(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：设置或清除指定专利的用户备注。
    """
    client = create_patsight_client_for_command(args, "patent remark")
    response = client.set_patent_remark(args.task_id, _validate_remark(args.remark))
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def cmd_patent_export_zip(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：按专利列表筛选结果本地打包导出 zip。
    """
    if not args.zip:
        raise ClientError("patent export currently requires --zip.")
    _require_fetch_all_for_client_filters(args, "patent export --zip")
    validate_last_operation_date_filters(
        last_operated_after=args.last_operated_after,
        last_operated_before=args.last_operated_before,
    )
    client = create_patsight_client_for_command(args, "patent export")
    result = export_patents_to_zip(
        client,
        output_path=args.output,
        export_type=args.export_type,
        file_format=args.format,
        fetch_all=args.fetch_all,
        include_editors=not args.no_editors,
        list_kwargs=_patent_list_kwargs(args),
        filter_kwargs={
            "remark": args.remark,
            "creator_email": args.creator_email,
            "unfiled": args.unfiled,
            "multi_folder": args.multi_folder,
        },
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _backend_error(response: Any) -> str | None:
    """关键参数：(response: Any)
    返回值：str | None
    描述：把后端 HTTP 200 里的业务失败信封转成可读错误。
    """
    if not isinstance(response, dict):
        return None
    code = response.get("code")
    if code is None or str(code) in {"1", "200"}:
        return None
    message = response.get("message") or response.get("error") or f"backend returned code {code}"
    return str(message)


def cmd_image_extract(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：同步上传化学结构图并输出识别结构。
    """
    client = create_patsight_client_for_command(args, "image extract")
    response = client.extract_molecules_from_image(
        args.image_path,
        label=getattr(args, "label", "molvision") or "molvision",
    )
    error = _backend_error(response)
    if error:
        raise ClientError(f"image extract failed: {error}")
    print(json.dumps(to_output_payload(response), ensure_ascii=False, indent=2))


def _collect_tasks_for_structure_search(
    client: PatSightClient,
    *,
    smiles: str,
    folder_id: int | None,
    view: int | None,
) -> list[dict[str, Any]]:
    """按子结构查询任务列表，并拉完所有分页。"""
    max_pages = getattr(getattr(client, "config", None), "list_tasks_max_pages", 500)
    rows: list[dict[str, Any]] = []
    for page in range(1, max_pages + 1):
        response = client.list_accessible_patents(
            page=page,
            per_page=100,
            searched_smiles=smiles,
            folder_id=folder_id,
            view=view,
        )
        error = _backend_error(response)
        if error:
            raise ClientError(f"structure search task listing failed: {error}")
        page_rows = patent_rows_from_response(response)
        rows.extend(page_rows)
        data = response.get("data") if isinstance(response, dict) else None
        total = data.get("count") if isinstance(data, dict) else None
        if not page_rows:
            break
        if isinstance(total, int) and len(rows) >= total:
            break
    return rows


def cmd_structure_list(args: argparse.Namespace) -> None:
    """List task molecules so an edit can select a stable mol_id/property_id."""
    client = create_patsight_client_for_command(args, "structure list")
    task_id = int(args.task_id)
    molecules = _all_task_molecules(client, task_id)
    if getattr(args, "mol_id", None) is not None:
        molecules = [row for row in molecules if row.get("mol_id") == args.mol_id]
    if getattr(args, "property_id", None) is not None:
        molecules = [row for row in molecules if row.get("property_id") == args.property_id]
    output_path = None
    if getattr(args, "output", None):
        output_path = write_structure_rows_csv(args.output, molecules)
    payload = {"ok": True, "task_id": str(task_id), "count": len(molecules), "rows": molecules}
    if output_path:
        payload["output_path"] = output_path
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def cmd_structure_search(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：用子结构查任务并取每个任务的匹配结构，导出带来源位置的 CSV。
    """
    smiles = str(getattr(args, "smiles", "") or "").strip()
    if not smiles:
        raise ClientError("structure search requires --smiles.")
    client = create_patsight_client_for_command(args, "structure search")
    task_rows = _collect_tasks_for_structure_search(
        client,
        smiles=smiles,
        folder_id=getattr(args, "folder_id", None),
        view=getattr(args, "view", None),
    )

    matches: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for task_row in task_rows:
        task_id = row_task_id(task_row)
        if task_id is None:
            errors.append({"task_id": "", "error": "patent row has no numeric task id"})
            continue
        try:
            response = client.get_task_structures(task_id, sub_structure=smiles)
        except PatSightAuthError:
            raise
        except PatSightError as exc:
            errors.append({"task_id": str(task_id), "error": str(exc)})
            continue
        error = _backend_error(response)
        if error:
            errors.append({"task_id": str(task_id), "error": error})
            continue
        matches.extend(structure_rows_from_response(task_row, response))

    output_path = getattr(args, "output", None) or str(
        Path(client.workdir) / f"patsight_structure_search_{time.strftime('%Y%m%d-%H%M%S')}.csv"
    )
    written_path = write_structure_rows_csv(output_path, matches)
    payload = {
        "ok": True,
        "smiles": smiles,
        "task_count": len(task_rows),
        "match_count": len(matches),
        "output_path": written_path,
        "errors": errors,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def cmd_activity_list(args: argparse.Namespace) -> None:
    """关键参数：(args: argparse.Namespace)
    返回值：None
    描述：拉取任务的全部活性记录并在本地按实验条件筛选。
    """
    try:
        validate_activity_value_filter(args.value, args.value_op)
    except ValueError as exc:
        raise ClientError(str(exc)) from exc

    client = create_patsight_client_for_command(args, "activity list")
    bioactivity_data_type = 0 if args.data_type == "bio" else 1
    compounds_response = client.get_task_compounds(
        args.task_id,
        bioactivity_data_type=bioactivity_data_type,
    )
    error = _backend_error(compounds_response)
    if error:
        raise ClientError(f"activity list failed: {error}")

    task_detail: dict[str, Any] | None = None
    source_error: str | None = None
    try:
        detail_response = client.get_patent_detail(args.task_id)
        detail_error = _backend_error(detail_response)
        if detail_error:
            source_error = detail_error
        else:
            task_detail = detail_response
    except PatSightAuthError:
        raise
    except PatSightError as exc:
        source_error = str(exc)

    rows = activity_rows_from_response(
        args.task_id,
        compounds_response,
        task_detail=task_detail,
    )
    try:
        rows = filter_activity_rows(
            rows,
            model=args.model,
            parameter=args.parameter,
            unit=args.unit,
            value=args.value,
            value_op=args.value_op,
        )
    except ValueError as exc:
        raise ClientError(str(exc)) from exc

    payload: dict[str, Any] = {
        "ok": True,
        "task_id": str(args.task_id),
        "data_type": args.data_type,
        "count": len(rows),
        "rows": rows,
    }
    if source_error:
        payload["source_error"] = source_error
    if args.output:
        payload["output_path"] = write_activity_rows_csv(args.output, rows)
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _add_export_flags(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--export-type",
        default=None,
        help=(
            "Export data category. structureAndActivity: bioactivity (default), admet, namedStructures; "
            "reaction: reactions (default); iupac: structures (default). "
            "Mismatched job_type/export_type combinations raise an error."
        ),
    )
    p.add_argument(
        "--format",
        default=None,
        dest="format",
        help=(
            "Export file format. Defaults: csv for structure/activity and iupac, xlsx for reaction. "
            "Allowed formats depend on export-type and job-type."
        ),
    )



def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="patsight-cli",
        description="patsight-cli: unified CLI for registered remote-job clients (built-in: patsight — PatSight patent extraction).",
    )
    parser.add_argument("--config", help="YAML config with profiles (optional)")
    parser.add_argument("--profile", help="Profile name inside config")
    parser.add_argument("--verbose", action="store_true", help="debug logging")
    # 冻结成单个可执行文件后没有解释器可问版本（preflight.sh 靠这条判断版本），
    # 所以版本号必须能从 CLI 自己拿到。
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"patsight-cli {__version__}",
        help="print the version and exit",
    )

    sub = parser.add_subparsers(dest="command_name", required=True)

    def add_client_flags(
        p: argparse.ArgumentParser,
        *,
        folder_id_required: bool = False,
        folder_id_help: str = "PatSight folder id",
        client_name_flag: str = "--name",
    ) -> None:
        p.add_argument(
            "--client",
            default="patsight",
            help="Registered client type (default: patsight). Register more via ClientRegistry.",
        )
        p.add_argument(
            client_name_flag,
            dest="client_name",
            default="default",
            help="Client instance name (token key suffix)",
        )
        p.add_argument("--workdir", help="Output directory for downloads (default: env or platform state dir)")
        p.add_argument("--account", help="OPS / PatSight account")
        p.add_argument("--password", help="OPS / PatSight password")
        p.add_argument("--token", help="Existing OPS token")
        p.add_argument(
            "--api-key",
            help=(
                "PatSight API key (env: PATSIGHT_API_KEY). "
                "Replaces account/password: no OPS login, no token refresh"
            ),
        )
        p.add_argument("--folder-id", type=int, required=folder_id_required, help=folder_id_help)
        p.add_argument(
            "--patsight-url",
            help="PatSight site origin; patent API is {origin}/patent/api (env: PATSIGHT_URL)",
        )
        p.add_argument(
            "--ops-url",
            help="OPS origin; token/verify paths are derived under /api/... (env: OPS_URL)",
        )
        p.add_argument(
            "--base-url",
            help="Override patent API base (default: PATSIGHT_URL + /patent/api)",
        )
        p.add_argument("--ops-token-url", help="Override OPS token URL (default: OPS_URL + /api/v2/public/token)")
        p.add_argument(
            "--verify-url",
            help="Override OPS verify URL (default: OPS_URL + /api/public/token/verify)",
        )

    p_c = sub.add_parser("clients", help="List registered client types")
    p_c.set_defaults(func=cmd_clients)

    p_login = sub.add_parser("login", help="Verify credentials and cache token")
    add_client_flags(p_login)
    p_login.set_defaults(func=cmd_login)

    p_sub = sub.add_parser("submit", help="Submit extraction job (PatSight: PDF path + --job-type)")
    add_client_flags(p_sub)
    p_sub.add_argument("--payload", help="JSON payload string")
    p_sub.add_argument("--payload-file", help="JSON payload file")
    p_sub.add_argument("--pdf-path", help="Path to patent PDF")
    p_sub.add_argument(
        "--job-type",
        default=None,
        choices=list(CLI_JOB_TYPE_CHOICES),
        help="Task kind (mapped to PatSight API action codes)",
    )
    p_sub.add_argument(
        "--action",
        default=None,
        help="Deprecated: raw API action string; when set, overrides --job-type",
    )
    p_sub.add_argument(
        "--pages",
        default=None,
        metavar="RANGE",
        help=(
            "Optional page ranges for extraction (maps to API pdf_slice). "
            "Single-action jobs: comma-separated ranges like '1-5,7,9-12'. "
            "Composite jobs (e.g. structureAndActivityReaction): semicolon-separated "
            "parts like '1-5,7;9-12,15'. Omit to process all pages."
        ),
    )
    p_sub.add_argument(
        "--shared-folder-id",
        type=int,
        help="Top-level shared folder id for submitting directly into a shared folder",
    )
    p_sub.add_argument(
        "--remark",
        default=None,
        help="Optional user remark saved to the created patent task (max 139 characters)",
    )
    p_sub.set_defaults(func=cmd_submit)

    p_st = sub.add_parser("status", help="Query job status")
    add_client_flags(p_st)
    p_st.add_argument("--job-id", required=True)
    p_st.add_argument(
        "--job-type",
        default=None,
        choices=list(CLI_JOB_TYPE_CHOICES),
        help="Optional: pin list view (default: try view=0 then view=1)",
    )
    p_st.set_defaults(func=cmd_status)

    p_res = sub.add_parser("result", help="Fetch finished job result and export file under workdir")
    add_client_flags(p_res)
    p_res.add_argument("--job-id", required=True)
    p_res.add_argument(
        "--job-type",
        default=None,
        choices=list(CLI_JOB_TYPE_CHOICES),
        help="Optional: pin list view; also used for export validation when set",
    )
    _add_export_flags(p_res)
    p_res.set_defaults(func=cmd_result)

    p_exp = sub.add_parser("export", help="Export finished job result file only (no statistics/report)")
    add_client_flags(p_exp)
    p_exp.add_argument("--job-id", required=True)
    p_exp.add_argument(
        "--job-type",
        default=None,
        choices=list(CLI_JOB_TYPE_CHOICES),
        help="Required when job_type cannot be inferred from task list",
    )
    _add_export_flags(p_exp)
    p_exp.set_defaults(func=cmd_export)

    p_rep = sub.add_parser("report", help="Generate HTML summary (from API or JSON)")
    add_client_flags(p_rep)
    p_rep.add_argument("--job-id", help="PatSight job id (with live fetch)")
    p_rep.add_argument(
        "--job-type",
        default=None,
        choices=list(CLI_JOB_TYPE_CHOICES),
        help="Optional: same as result",
    )
    _add_export_flags(p_rep)
    p_rep.add_argument(
        "--from-json",
        metavar="PATH",
        help="Build report from saved `result` JSON (object or full CLI output)",
    )
    p_rep.add_argument("-o", "--output", help="Output HTML path (default: patsight_report.html)")
    p_rep.set_defaults(func=cmd_report)

    p_image = sub.add_parser("image", help="Recognize chemical structure images with MolVision")
    image_sub = p_image.add_subparsers(dest="image_command", required=True)

    p_image_extract = image_sub.add_parser("extract", help="Upload one image and return recognized structures")
    add_client_flags(p_image_extract, client_name_flag="--client-name")
    p_image_extract.add_argument("--image-path", required=True, help="Path to the chemical structure image")
    p_image_extract.add_argument(
        "--label",
        default="molvision",
        choices=["molvision", "patsight", "iupac"],
        help="Existing backend attribution label (default: molvision)",
    )
    p_image_extract.set_defaults(func=cmd_image_extract)

    def _add_edit_flags(
        parser: argparse.ArgumentParser,
        *,
        smiles_required: bool = True,
        include_smiles: bool = True,
        include_compound_selectors: bool = True,
    ) -> None:
        add_client_flags(parser, client_name_flag="--client-name")
        parser.add_argument("--task-id", type=int, required=True, help="Patent task id")
        parser.add_argument("--mol-id", type=int, required=True, help="Molecule id")
        if include_compound_selectors:
            parser.add_argument("--property-id", type=int, help="Compound property id; required to disambiguate ADMET rows")
            parser.add_argument("--compound-id", help="Compound id fallback selector")
            parser.add_argument("--compound-number", help="Compound number fallback selector")
        if include_smiles:
            parser.add_argument("--smiles", required=smiles_required, help="New structure SMILES")
        confirmation = parser.add_mutually_exclusive_group()
        confirmation.add_argument("--yes", action="store_true", help="Script-only: skip confirmation after reading the preview")
        confirmation.add_argument("--interactive", action="store_true", help="Ask for confirmation on stdin before writing")



    p_structure = sub.add_parser("structure", help="Search structures in accessible patents")
    structure_sub = p_structure.add_subparsers(dest="structure_command", required=True)

    p_structure_search = structure_sub.add_parser(
        "search",
        help="Find substructure matches and export them to CSV",
    )
    add_client_flags(p_structure_search, client_name_flag="--client-name")
    p_structure_search.add_argument("--smiles", required=True, help="Substructure SMILES")
    p_structure_search.add_argument(
        "--view",
        type=int,
        default=None,
        help="Optional environment view: 0=main, 1=IUPAC",
    )
    p_structure_search.add_argument(
        "-o",
        "--output",
        help="CSV output path (default: <workdir>/patsight_structure_search_<timestamp>.csv)",
    )
    p_structure_search.set_defaults(func=cmd_structure_search)

    p_structure_list = structure_sub.add_parser(
        "list",
        help="List molecules and their stable IDs for editing",
    )
    add_client_flags(p_structure_list, client_name_flag="--client-name")
    p_structure_list.add_argument("--task-id", type=int, required=True, help="Patent task id")
    p_structure_list.add_argument("--mol-id", type=int, help="Filter one page molecule id")
    p_structure_list.add_argument("--property-id", type=int, help="Filter compound property id")
    p_structure_list.add_argument("-o", "--output", help="Optional CSV output path")
    p_structure_list.set_defaults(func=cmd_structure_list)

    p_structure_search = structure_sub.add_parser(
        "edit",
        help="Preview and update one structure from SMILES",
    )
    _add_edit_flags(p_structure_search, include_compound_selectors=False)
    p_structure_search.set_defaults(func=cmd_structure_edit, edit_command="structure edit")

    p_structure_edit_compound = structure_sub.add_parser(
        "edit-compound",
        help="Preview and update a structure linked to a compound",
    )
    _add_edit_flags(p_structure_edit_compound)
    p_structure_edit_compound.add_argument(
        "--data-type", choices=["bio", "admet"], default="bio",
        help="Compound view to select the shared structure (default: bio)",
    )
    p_structure_edit_compound.set_defaults(func=cmd_compound_structure_edit, edit_command="structure edit-compound")

    p_structure_iupac = structure_sub.add_parser(
        "edit-iupac",
        help="Preview and update one IUPAC task structure/name record (actions 2/6/26, owner-only)",
    )
    _add_edit_flags(p_structure_iupac, smiles_required=False, include_compound_selectors=False)
    p_structure_iupac.add_argument(
        "--iupac-name",
        help="New IUPAC name; when only changing --smiles, omit to let the server regenerate it",
    )
    p_structure_iupac.set_defaults(func=cmd_structure_edit_iupac, edit_command="structure edit-iupac")

    p_activity = sub.add_parser("activity", help="Inspect and filter assay records")
    activity_sub = p_activity.add_subparsers(dest="activity_command", required=True)

    p_activity_edit = activity_sub.add_parser(
        "edit",
        help="Preview and update one existing bio/ADMET assay record",
    )
    _add_edit_flags(p_activity_edit, include_smiles=False)
    p_activity_edit.add_argument("--assay-id", type=int, required=True, help="Existing assay id")
    p_activity_edit.add_argument("--data-type", choices=["bio", "admet"], default="bio")
    p_activity_edit.add_argument("--model", dest="model", help="New bioassay model")
    p_activity_edit.add_argument("--parameter", dest="parameter", help="New measurement parameter")
    p_activity_edit.add_argument("--unit", dest="unit", help="New unit")
    p_activity_edit.add_argument("--value", dest="value", help="New value or grade")
    p_activity_edit.set_defaults(func=cmd_activity_edit, edit_command="activity edit")

    p_activity_list = activity_sub.add_parser(
        "list",
        help="Fetch all activities and filter them locally",
    )
    add_client_flags(p_activity_list, client_name_flag="--client-name")
    p_activity_list.add_argument("--task-id", type=int, required=True, help="Patent task id")
    p_activity_list.add_argument(
        "--data-type",
        choices=["bio", "admet"],
        default="bio",
        help="Activity data set: bio (default) or admet",
    )
    p_activity_list.add_argument("--model", default=None, help="Bioassay model substring filter")
    p_activity_list.add_argument("--parameter", default=None, help="Measurement parameter substring filter")
    p_activity_list.add_argument("--unit", default=None, help="Unit substring filter")
    p_activity_list.add_argument(
        "--value-op",
        choices=["contains", "eq", "ne", "lt", "le", "gt", "ge"],
        default="contains",
        help="Comparison for --value (numeric for lt/le/gt/ge)",
    )
    p_activity_list.add_argument("--value", default=None, help="Activity value filter")
    p_activity_list.add_argument("-o", "--output", help="Optional CSV output path")
    p_activity_list.set_defaults(func=cmd_activity_list)

    p_shared = sub.add_parser("shared-folder", help="Manage PatSight shared folders")
    shared_sub = p_shared.add_subparsers(dest="shared_folder_command", required=True)

    p_shared_list = shared_sub.add_parser("list", help="List accessible shared folders")
    add_client_flags(p_shared_list, client_name_flag="--client-name")
    p_shared_list.add_argument("--view", type=int, default=None, help="Optional environment view: 0=main, 1=IUPAC")
    p_shared_list.set_defaults(func=cmd_shared_folder_list)

    p_shared_create = shared_sub.add_parser("create", help="Create a shared folder or sub-folder")
    add_client_flags(p_shared_create, client_name_flag="--client-name")
    p_shared_create.add_argument("--name", required=True, help="Shared folder name")
    p_shared_create.add_argument("--parent-id", type=int, default=None, help="Optional parent folder id")
    p_shared_create.add_argument("--view", type=int, default=0, help="Environment view: 0=main, 1=IUPAC")
    p_shared_create.set_defaults(func=cmd_shared_folder_create)

    p_shared_rename = shared_sub.add_parser("rename", help="Rename a shared folder")
    add_client_flags(
        p_shared_rename,
        folder_id_required=True,
        folder_id_help="Shared folder id",
        client_name_flag="--client-name",
    )
    p_shared_rename.add_argument("--name", required=True, help="New shared folder name")
    p_shared_rename.set_defaults(func=cmd_shared_folder_rename)

    p_shared_delete = shared_sub.add_parser("delete", help="Delete a shared folder")
    add_client_flags(
        p_shared_delete,
        folder_id_required=True,
        folder_id_help="Shared folder id",
        client_name_flag="--client-name",
    )
    p_shared_delete.set_defaults(func=cmd_shared_folder_delete)

    p_members = shared_sub.add_parser("members", help="Manage top-level shared folder members")
    members_sub = p_members.add_subparsers(dest="shared_folder_members_command", required=True)

    p_members_list = members_sub.add_parser("list", help="List shared folder members")
    add_client_flags(
        p_members_list,
        folder_id_required=True,
        folder_id_help="Top-level shared folder id",
        client_name_flag="--client-name",
    )
    p_members_list.set_defaults(func=cmd_shared_folder_members_list)

    p_members_add = members_sub.add_parser("add", help="Add a member to a shared folder")
    add_client_flags(
        p_members_add,
        folder_id_required=True,
        folder_id_help="Top-level shared folder id",
        client_name_flag="--client-name",
    )
    p_members_add.add_argument("--email", required=True, help="Member email to add")
    p_members_add.add_argument(
        "--role",
        default="member",
        choices=["admin", "member", "0", "1"],
        help="Member role: admin/0 or member/1",
    )
    p_members_add.set_defaults(func=cmd_shared_folder_members_add)

    p_members_remove = members_sub.add_parser("remove", help="Remove a member from a shared folder")
    add_client_flags(
        p_members_remove,
        folder_id_required=True,
        folder_id_help="Top-level shared folder id",
        client_name_flag="--client-name",
    )
    p_members_remove.add_argument("--email", required=True, help="Member email to remove")
    p_members_remove.set_defaults(func=cmd_shared_folder_members_remove)

    p_members_role = members_sub.add_parser("role", help="Update a shared folder member role")
    add_client_flags(
        p_members_role,
        folder_id_required=True,
        folder_id_help="Top-level shared folder id",
        client_name_flag="--client-name",
    )
    p_members_role.add_argument("--email", required=True, help="Member email to update")
    p_members_role.add_argument(
        "--role",
        required=True,
        choices=["admin", "member", "0", "1"],
        help="New member role: admin/0 or member/1",
    )
    p_members_role.set_defaults(func=cmd_shared_folder_members_role)

    p_patents = shared_sub.add_parser("patents", help="Manage patents in a shared folder")
    patents_sub = p_patents.add_subparsers(dest="shared_folder_patents_command", required=True)

    p_patents_list = patents_sub.add_parser("list", help="List patents in a shared folder")
    add_client_flags(
        p_patents_list,
        folder_id_required=True,
        folder_id_help="Shared folder id",
        client_name_flag="--client-name",
    )
    p_patents_list.set_defaults(func=cmd_shared_folder_patents_list)

    p_patents_add = patents_sub.add_parser("add", help="Add patents to a shared folder")
    add_client_flags(
        p_patents_add,
        folder_id_required=True,
        folder_id_help="Shared folder id",
        client_name_flag="--client-name",
    )
    p_patents_add.add_argument("--task-id", type=int, nargs="+", required=True, help="Patent task id(s) to add")
    p_patents_add.set_defaults(func=cmd_shared_folder_patents_add)

    p_patents_remove = patents_sub.add_parser("remove", help="Remove patents from a shared folder")
    add_client_flags(
        p_patents_remove,
        folder_id_required=True,
        folder_id_help="Shared folder id",
        client_name_flag="--client-name",
    )
    p_patents_remove.add_argument("--task-id", type=int, nargs="+", required=True, help="Patent task id(s) to remove")
    p_patents_remove.set_defaults(func=cmd_shared_folder_patents_remove)

    p_patent = sub.add_parser("patent", help="Query accessible patents")
    patent_sub = p_patent.add_subparsers(dest="patent_command", required=True)

    p_patent_list = patent_sub.add_parser("list", help="List accessible patents")
    add_client_flags(p_patent_list, client_name_flag="--client-name")
    p_patent_list.add_argument("--page", type=int, default=None, help="Page number")
    p_patent_list.add_argument("--per-page", type=int, default=None, help="Items per page")
    p_patent_list.add_argument("--sort-by", default=None, help="Sort field")
    p_patent_list.add_argument("--sort-dir", default=None, choices=["asc", "desc"], help="Sort direction")
    p_patent_list.add_argument("--status", default=None, help="Patent task status")
    p_patent_list.add_argument("--is-collection", action="store_true", default=None, help="Filter collected patents")
    p_patent_list.add_argument("--name", default=None, help="Keyword filter")
    p_patent_list.add_argument("--name-field", default=None, help="Keyword field supported by backend")
    p_patent_list.add_argument("--searched-smiles", default=None, help="SMILES search filter")
    p_patent_list.add_argument("--view", type=int, default=None, help="Optional environment view")
    p_patent_list.add_argument("--exclude-action", default=None, help="Backend exclude_action filter")
    p_patent_list.add_argument(
        "--remark",
        default=None,
        help="Client-side filter: remark text must exactly match (case-insensitive, trimmed)",
    )
    p_patent_list.add_argument(
        "--creator-email",
        default=None,
        help="Client-side filter: patent owner email",
    )
    p_patent_list.add_argument(
        "--unfiled",
        action="store_true",
        help="Client-side filter: patents with no visible folders",
    )
    p_patent_list.add_argument(
        "--multi-folder",
        action="store_true",
        help="Client-side filter: patents visible in more than one folder",
    )
    p_patent_list.add_argument(
        "--last-operated-after",
        default=None,
        help="Client-side filter: last operation date is on or after YYYY-MM-DD",
    )
    p_patent_list.add_argument(
        "--last-operated-before",
        default=None,
        help="Client-side filter: last operation date is on or before YYYY-MM-DD",
    )
    p_patent_list.add_argument(
        "--last-operator",
        default=None,
        help="Client-side filter: last operator email",
    )
    p_patent_list.add_argument(
        "--fetch-all",
        action="store_true",
        help="Fetch all pages before applying client-side filters",
    )
    p_patent_list.set_defaults(func=cmd_patent_list)

    p_patent_detail = patent_sub.add_parser("detail", help="Get patent detail")
    add_client_flags(p_patent_detail, client_name_flag="--client-name")
    p_patent_detail.add_argument("--task-id", type=int, required=True, help="Patent task id")
    p_patent_detail.set_defaults(func=cmd_patent_detail)

    p_patent_editors = patent_sub.add_parser("editors", help="List patent editors and last operation time")
    add_client_flags(p_patent_editors, client_name_flag="--client-name")
    p_patent_editors.add_argument("--task-id", type=int, required=True, help="Patent task id")
    p_patent_editors.set_defaults(func=cmd_patent_editors)

    p_patent_export = patent_sub.add_parser("export", help="Export filtered patents as a local zip")
    add_client_flags(p_patent_export, client_name_flag="--client-name")
    p_patent_export.add_argument("--zip", action="store_true", help="Create a local zip archive")
    p_patent_export.add_argument("-o", "--output", default=None, help="Output zip path")
    p_patent_export.add_argument("--page", type=int, default=None, help="Page number")
    p_patent_export.add_argument("--per-page", type=int, default=None, help="Items per page")
    p_patent_export.add_argument("--sort-by", default=None, help="Sort field")
    p_patent_export.add_argument("--sort-dir", default=None, choices=["asc", "desc"], help="Sort direction")
    p_patent_export.add_argument("--status", default=None, help="Patent task status")
    p_patent_export.add_argument("--is-collection", action="store_true", default=None, help="Filter collected patents")
    p_patent_export.add_argument("--name", default=None, help="Keyword filter")
    p_patent_export.add_argument("--name-field", default=None, help="Keyword field supported by backend")
    p_patent_export.add_argument("--searched-smiles", default=None, help="SMILES search filter")
    p_patent_export.add_argument("--view", type=int, default=None, help="Optional environment view")
    p_patent_export.add_argument("--exclude-action", default=None, help="Backend exclude_action filter")
    p_patent_export.add_argument(
        "--remark",
        default=None,
        help="Client-side filter: remark text must exactly match (case-insensitive, trimmed)",
    )
    p_patent_export.add_argument("--creator-email", default=None, help="Client-side filter: patent owner email")
    p_patent_export.add_argument("--unfiled", action="store_true", help="Client-side filter: no folders")
    p_patent_export.add_argument("--multi-folder", action="store_true", help="Client-side filter: more than one folder")
    p_patent_export.add_argument(
        "--last-operated-after",
        default=None,
        help="Client-side filter: last operation date is on or after YYYY-MM-DD",
    )
    p_patent_export.add_argument(
        "--last-operated-before",
        default=None,
        help="Client-side filter: last operation date is on or before YYYY-MM-DD",
    )
    p_patent_export.add_argument("--last-operator", default=None, help="Client-side filter: last operator email")
    p_patent_export.add_argument("--fetch-all", action="store_true", help="Fetch all pages before export")
    p_patent_export.add_argument(
        "--no-editors",
        action="store_true",
        help="Do not call editors API when building zip metadata",
    )
    _add_export_flags(p_patent_export)
    p_patent_export.set_defaults(func=cmd_patent_export_zip)

    p_patent_remark = patent_sub.add_parser("remark", help="Set or clear patent remark")
    remark_sub = p_patent_remark.add_subparsers(dest="patent_remark_command", required=True)

    p_patent_remark_set = remark_sub.add_parser("set", help="Set or clear a patent remark")
    add_client_flags(p_patent_remark_set, client_name_flag="--client-name")
    p_patent_remark_set.add_argument("--task-id", type=int, required=True, help="Patent task id")
    p_patent_remark_set.add_argument(
        "--remark",
        default="",
        help="Remark text to save; empty or omitted clears the existing remark",
    )
    p_patent_remark_set.set_defaults(func=cmd_patent_remark_set)


    return parser


def main() -> None:
    configure_stdout_utf8()
    parser = build_parser()
    args = parser.parse_args()
    setup_logging(args.verbose)
    try:
        args.func(args)
    except PatSightAuthError as e:
        # PatSightAuthError 继承自 clients.patsight.PatSightError(RuntimeError)，不是
        # ClientError/ExportError 的子类，前面不会先接住它。放在最前面是为了让这一点
        # 显而易见。认证被拒是预期内的失败，不是"unexpected error"；没有这一条时，
        # 同一个 401 从 _request 直接抛出的走 exit 3，被 submit_job 等包过的走 exit 2
        # ——同一件事两种退出码，按退出码判断的脚本会分叉。SKILL.md 让 agent 匹配消息里的
        # "HTTP 401"，那条路径在包装后仍然保留，所以只统一退出码。
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        sys.exit(2)
    except ClientError as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        sys.exit(2)
    except ExportError as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        sys.exit(2)
    except PatSightError as e:
        # 同一种远端失败从客户端直接抛出（例如图片路径检查、结构检索分页、活性拉取）
        # 和经 submit_job 包装后抛出的 ClientError 必须保持同一个退出码；否则脚本
        # 只能靠消息文本区分，命令之间的契约会分叉。
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        sys.exit(2)
    except Exception as e:
        print(
            json.dumps({"ok": False, "error": f"unexpected error: {e}"}, ensure_ascii=False, indent=2),
            file=sys.stderr,
        )
        sys.exit(3)


if __name__ == "__main__":
    main()
