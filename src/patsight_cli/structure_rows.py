"""把子结构检索返回的嵌套结构转换成结构匹配清单和 CSV。

后端返回的是“结构记录 -> 多个分子 -> 多个原文位置”的嵌套结果；当前契约按分子
成行，``pos_infos`` 保留该分子的全部原文位置（JSON 单元格），不再要求调用方
自己拆整个响应。
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

STRUCTURE_MATCH_FIELDS: tuple[str, ...] = (
    "match_type",
    "smiles",
    "sdf_str",
    "inchi",
    "task_id",
    "file_name",
    "title",
    "task_status",
    "structure_record_id",
    "mol_id",
    "iupac_name",
    "property_id",
    "structure_key",
    "compound_number",
    "page_idx",
    "mol_idx",
    "relative_rect",
    "pos_infos",
    "quality",
    "duplicate_number",
    "duplicate_count",
)


def _task_id(row: Mapping[str, Any]) -> str | None:
    raw = row.get("task_id") or row.get("id")
    return None if raw is None else str(raw)


def _json_cell(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return value


def _pos_infos(mol: Mapping[str, Any], page_idx: Any, mol_idx: Any, relative_rect: Any) -> Any:
    """Keep the server positions; fall back to the molecule's own location when absent."""
    pos_infos = mol.get("pos_infos")
    if pos_infos is not None:
        return pos_infos
    return [
        {
            "page_idx": page_idx,
            "page_sort_index": mol_idx,
            "relative_rect": relative_rect,
        }
    ]


def structure_rows_from_response(
    task_row: Mapping[str, Any],
    response: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """把一个任务的 ``/structures`` 响应展开为逐分子匹配行，``pos_infos`` 保留全部位置。"""
    data = response.get("data") if isinstance(response, Mapping) else None
    structures = data.get("structures") if isinstance(data, Mapping) else None
    if not isinstance(structures, list):
        return []

    rows: list[dict[str, Any]] = []
    for structure in structures:
        if not isinstance(structure, Mapping):
            continue
        mol_infos = structure.get("mol_infos")
        if not isinstance(mol_infos, list) or not mol_infos:
            mol_infos = [{}]
        for mol in mol_infos:
            if not isinstance(mol, Mapping):
                mol = {}
            page_idx = mol.get("page_idx")
            if page_idx is None:
                page_idx = structure.get("page_idx")
            mol_idx = mol.get("mol_idx")
            if mol_idx is None:
                mol_idx = structure.get("mol_idx")
            relative_rect = mol.get("relative_rect")
            if relative_rect is None:
                relative_rect = structure.get("relative_rect")
            rows.append(
                {
                    "match_type": "substructure",
                    "smiles": mol.get("smiles"),
                    "sdf_str": mol.get("sdf_str"),
                    "inchi": mol.get("inchi"),
                    "task_id": _task_id(task_row),
                    "file_name": task_row.get("file_name"),
                    "title": task_row.get("title"),
                    "task_status": task_row.get("status"),
                    "structure_record_id": structure.get("id"),
                    "mol_id": mol.get("id"),
                    "iupac_name": mol.get("iupac_name"),
                    "property_id": structure.get("property_id"),
                    "structure_key": structure.get("structure_key"),
                    "compound_number": structure.get("compound_number"),
                    "page_idx": page_idx,
                    "mol_idx": mol_idx,
                    "relative_rect": relative_rect,
                    "pos_infos": _pos_infos(mol, page_idx, mol_idx, relative_rect),
                    "quality": structure.get("quality"),
                    "duplicate_number": structure.get("duplicate_number"),
                    "duplicate_count": structure.get("duplicate_count"),
                }
            )
    return rows


def write_structure_rows_csv(path: str | Path, rows: Iterable[Mapping[str, Any]]) -> str:
    """把匹配行写入 UTF-8 CSV，返回实际写入的路径。"""
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=STRUCTURE_MATCH_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: _json_cell(row.get(key)) for key in STRUCTURE_MATCH_FIELDS})
    return str(output_path)


def structure_rows_from_molecules_response(
    task_id: int, response: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """展开任务分子列表响应，供编辑前按 mol_id / property_id 选择目标。"""
    data = response.get("data") if isinstance(response, Mapping) else None
    molecules = data.get("molecules") if isinstance(data, Mapping) else None
    if not isinstance(molecules, list):
        return []
    rows = []
    for mol in molecules:
        if not isinstance(mol, Mapping):
            continue
        rows.append(
            {
                "match_type": "structure",
                "smiles": mol.get("smiles"),
                "sdf_str": mol.get("sdf_str"),
                "inchi": mol.get("inchi"),
                "task_id": str(task_id),
                "file_name": None,
                "title": None,
                "task_status": None,
                "structure_record_id": mol.get("structure_id"),
                "mol_id": mol.get("id"),
                "iupac_name": mol.get("iupac_name"),
                "property_id": mol.get("property_id"),
                "structure_key": mol.get("structure_key"),
                "compound_number": mol.get("compound_number"),
                "page_idx": mol.get("page_idx"),
                "mol_idx": mol.get("mol_idx"),
                "relative_rect": mol.get("relative_rect"),
                "pos_infos": _pos_infos(
                    mol,
                    mol.get("page_idx"),
                    mol.get("mol_idx"),
                    mol.get("relative_rect"),
                ),
                "quality": mol.get("quality"),
                "duplicate_number": mol.get("duplicate_number"),
                "duplicate_count": mol.get("duplicate_count"),
            }
        )
    return rows
