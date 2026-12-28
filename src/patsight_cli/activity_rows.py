"""多活性记录的本地展开与筛选。

这里只处理已经由 ``/task/<id>/compounds`` 拉回来的 ``assay_infos``，不发请求。
一个实验独立成行，保留原值、限定符、单位、条件、来源和结构。
"""

from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Any, Iterable, Mapping

ACTIVITY_ROW_FIELDS: tuple[str, ...] = (
    "task_id",
    "file_name",
    "title",
    "compound_number",
    "compound_id",
    "property_id",
    "smiles",
    "assay_id",
    "bioassay_location",
    "bioassay_model",
    "measurement_parameter",
    "unit",
    "qualitative_value",
    "qualitative_value_signal",
    "data_type",
)
NUMERIC_COMPARISONS = {"lt", "le", "gt", "ge"}
VALUE_OPERATORS = NUMERIC_COMPARISONS | {"contains", "eq", "ne"}


def _first_smiles(compound: Mapping[str, Any]) -> str | None:
    mol_infos = compound.get("mol_infos")
    if not isinstance(mol_infos, list):
        return None
    for mol in mol_infos:
        if isinstance(mol, Mapping) and mol.get("smiles"):
            return str(mol["smiles"])
    return None


def activity_rows_from_response(
    task_id: str | int,
    response: Mapping[str, Any],
    *,
    task_detail: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """把化合物响应展开为一行一个实验的活性记录。"""
    detail = task_detail.get("data") if isinstance(task_detail, Mapping) else None
    if not isinstance(detail, Mapping):
        detail = {}

    data = response.get("data") if isinstance(response, Mapping) else None
    compounds = data.get("compounds") if isinstance(data, Mapping) else None
    if not isinstance(compounds, list):
        return []

    rows: list[dict[str, Any]] = []
    for compound in compounds:
        if not isinstance(compound, Mapping):
            continue
        assays = compound.get("assay_infos")
        if not isinstance(assays, list):
            continue
        for assay in assays:
            if not isinstance(assay, Mapping):
                continue
            rows.append(
                {
                    "task_id": str(task_id),
                    "file_name": detail.get("file_name"),
                    "title": detail.get("title"),
                    "compound_number": compound.get("compound_number"),
                    "compound_id": compound.get("compound_id"),
                    "property_id": compound.get("property_id") or compound.get("id"),
                    "smiles": _first_smiles(compound),
                    "assay_id": assay.get("id"),
                    "bioassay_location": assay.get("bioassay_location"),
                    "bioassay_model": assay.get("bioassay_model"),
                    "measurement_parameter": assay.get("measurement_parameter"),
                    "unit": assay.get("unit"),
                    "qualitative_value": assay.get("qualitative_value"),
                    "qualitative_value_signal": assay.get("qualitative_value_signal"),
                    "data_type": assay.get("data_type"),
                }
            )
    return rows


def _text_contains(actual: Any, expected: str) -> bool:
    return expected.casefold() in ("" if actual is None else str(actual)).casefold()


def _number(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _value_matches(actual: Any, expected: str, operator: str) -> bool:
    if operator == "contains":
        return _text_contains(actual, expected)
    if operator in {"eq", "ne"}:
        actual_number = _number(actual)
        expected_number = _number(expected)
        if actual_number is not None and expected_number is not None:
            equal = actual_number == expected_number
        else:
            actual_text = "" if actual is None else str(actual)
            equal = actual_text.casefold() == expected.casefold()
        return equal if operator == "eq" else not equal

    actual_number = _number(actual)
    expected_number = _number(expected)
    if actual_number is None or expected_number is None:
        return False
    if operator == "lt":
        return actual_number < expected_number
    if operator == "le":
        return actual_number <= expected_number
    if operator == "gt":
        return actual_number > expected_number
    if operator == "ge":
        return actual_number >= expected_number
    raise ValueError(f"Unsupported value operator: {operator}")


def validate_activity_value_filter(value: str | None, value_op: str) -> None:
    """校验 ``--value`` / ``--value-op``；CLI 在发请求前用它，过滤函数也复用同一规则。"""
    if value_op not in VALUE_OPERATORS:
        raise ValueError(f"Unsupported value operator: {value_op}")
    if value is None:
        if value_op != "contains":
            raise ValueError("--value is required with --value-op.")
        return
    if value_op in NUMERIC_COMPARISONS and _number(value) is None:
        raise ValueError("--value must be numeric for numeric comparisons.")


def filter_activity_rows(
    rows: Iterable[Mapping[str, Any]],
    *,
    model: str | None = None,
    parameter: str | None = None,
    unit: str | None = None,
    value: str | None = None,
    value_op: str = "contains",
) -> list[dict[str, Any]]:
    """按实验条件筛选行；文本字段为不区分大小写的包含匹配。

    ``value_op`` 为 ``lt/le/gt/ge`` 时按数值比较，非数值行不会命中。限定符和原值
    不会被改写，仍完整保留在输出中。
    """
    validate_activity_value_filter(value, value_op)

    filters = {
        "bioassay_model": model,
        "measurement_parameter": parameter,
        "unit": unit,
    }
    selected: list[dict[str, Any]] = []
    for row in rows:
        if any(
            expected is not None and not _text_contains(row.get(field), expected)
            for field, expected in filters.items()
        ):
            continue
        if value is not None and not _value_matches(row.get("qualitative_value"), value, value_op):
            continue
        selected.append(dict(row))
    return selected


def write_activity_rows_csv(path: str | Path, rows: Iterable[Mapping[str, Any]]) -> str:
    """把活性行写入 UTF-8 CSV，返回实际写入的路径。"""
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ACTIVITY_ROW_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in ACTIVITY_ROW_FIELDS})
    return str(output_path)
