"""子结构检索：复用任务/结构接口，按分子成行并保留全部位置来源。"""

from __future__ import annotations

import csv
import importlib
import json
from types import SimpleNamespace

import pytest

from patsight_cli.exceptions import ClientError
from patsight_cli.structure_rows import STRUCTURE_MATCH_FIELDS, structure_rows_from_response, write_structure_rows_csv

cli_main = importlib.import_module("patsight_cli.cli.main")


def sample_structure_response() -> dict:
    return {
        "code": 1,
        "data": {
            "structures": [
                {
                    "id": 55,
                    "property_id": 9,
                    "structure_key": "key-55",
                    "compound_number": "12",
                    "quality": "high",
                    "duplicate_number": 1,
                    "duplicate_count": 3,
                    "mol_infos": [
                        {
                            "smiles": "CCO",
                            "sdf_str": "fake sdf",
                            "inchi": "InChI=1S/C2H6O",
                            "page_idx": 2,
                            "mol_idx": 1,
                            "relative_rect": [0.1, 0.2, 0.3, 0.4],
                            "pos_infos": [
                                {
                                    "page_idx": 2,
                                    "page_sort_index": 1,
                                    "relative_rect": [0.1, 0.2, 0.3, 0.4],
                                },
                                {
                                    "page_idx": 4,
                                    "page_sort_index": 0,
                                    "relative_rect": [0.5, 0.6, 0.7, 0.8],
                                },
                            ],
                        }
                    ],
                }
            ]
        },
    }


def test_structure_rows_keep_every_position_and_source() -> None:
    """当前契约按分子成行，分子内的全部原文位置保存在 pos_infos。"""
    task = {"id": "101", "file_name": "US123.pdf", "title": "Test patent", "status": "done"}
    rows = structure_rows_from_response(task, sample_structure_response())

    assert len(rows) == 1
    row = rows[0]
    assert row["match_type"] == "substructure"
    assert row["smiles"] == "CCO"
    assert row["sdf_str"] == "fake sdf"
    assert row["task_id"] == "101"
    assert row["file_name"] == "US123.pdf"
    assert row["structure_record_id"] == 55
    assert row["compound_number"] == "12"
    assert row["page_idx"] == 2
    assert row["mol_idx"] == 1
    assert row["pos_infos"][0]["page_idx"] == 2
    assert row["pos_infos"][1]["page_sort_index"] == 0
    assert row["quality"] == "high"


def test_structure_list_rows_keep_metadata_columns_and_positions() -> None:
    from patsight_cli.structure_rows import structure_rows_from_molecules_response

    response = {
        "code": 1,
        "data": {
            "molecules": [
                {
                    "id": 9,
                    "property_id": 5,
                    "smiles": "CC",
                    "page_idx": 2,
                    "mol_idx": 1,
                    "relative_rect": [0, 0, 1, 1],
                    "pos_infos": None,
                }
            ]
        },
    }

    row = structure_rows_from_molecules_response(7, response)[0]

    assert row["task_id"] == "7"
    assert row["file_name"] is None
    assert row["title"] is None
    assert row["task_status"] is None
    assert row["pos_infos"] == [
        {"page_idx": 2, "page_sort_index": 1, "relative_rect": [0, 0, 1, 1]}
    ]


def test_structure_rows_expand_multiple_matching_molecules() -> None:
    response = sample_structure_response()
    response["data"]["structures"][0]["mol_infos"].append(
        {"smiles": "CCN", "page_idx": 7, "mol_idx": 0}
    )
    task = {"id": "101", "file_name": "US123.pdf"}

    rows = structure_rows_from_response(task, response)

    assert [row["smiles"] for row in rows] == ["CCO", "CCN"]
    assert rows[1]["page_idx"] == 7
    assert rows[1]["relative_rect"] is None
    assert rows[1]["pos_infos"][0]["page_idx"] == 7


def test_missing_molecule_coordinates_fall_back_to_the_structure_value() -> None:
    """分子里的 relative_rect 显式为空时，仍应使用结构记录上的同一组坐标。"""
    response = sample_structure_response()
    structure = response["data"]["structures"][0]
    structure["relative_rect"] = [0.9, 0.9, 0.9, 0.9]
    structure["mol_infos"][0]["relative_rect"] = None

    rows = structure_rows_from_response({"id": "101"}, response)

    assert rows[0]["relative_rect"] == [0.9, 0.9, 0.9, 0.9]


def test_structure_csv_has_stable_header_even_without_matches(tmp_path) -> None:
    path = write_structure_rows_csv(tmp_path / "nested" / "hits.csv", [])
    with open(path, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert tuple(reader.fieldnames) == STRUCTURE_MATCH_FIELDS
        assert list(reader) == []


class FakeSearchClient:
    """按页返回任务，并按任务返回结构；记录调用参数。"""

    def __init__(self, *, workdir: str) -> None:
        self.workdir = workdir
        self.config = SimpleNamespace(list_tasks_max_pages=5)
        self.list_calls: list[dict] = []
        self.structure_calls: list[tuple[int, str]] = []

    def list_accessible_patents(self, **kwargs):
        self.list_calls.append(kwargs)
        if kwargs["page"] == 1:
            return {
                "code": 1,
                "data": {
                    "count": 2,
                    "task_info": [
                        {"id": 101, "file_name": "A.pdf", "status": "done"},
                        {"id": 102, "file_name": "B.pdf", "status": "done"},
                    ],
                },
            }
        return {"code": 1, "data": {"count": 2, "task_info": []}}

    def get_task_structures(self, task_id, *, sub_structure=None):
        self.structure_calls.append((task_id, sub_structure or ""))
        if task_id == 101:
            return sample_structure_response()
        return {
            "code": 1,
            "data": {
                "structures": [
                    {
                        "id": 77,
                        "mol_infos": [
                            {
                                "smiles": "CCN",
                                "page_idx": 3,
                                "mol_idx": 2,
                                "relative_rect": [0, 0, 1, 1],
                            }
                        ],
                    }
                ]
            },
        }


def test_structure_search_fetches_every_match_and_writes_csv(monkeypatch, tmp_path, capsys) -> None:
    client = FakeSearchClient(workdir=str(tmp_path))

    monkeypatch.setattr(
        cli_main,
        "create_patsight_client_for_command",
        lambda args, command_name: client,
    )
    output = tmp_path / "hits.csv"
    args = cli_main.build_parser().parse_args(
        [
            "structure",
            "search",
            "--smiles",
            "CCO",
            "--folder-id",
            "7",
            "--view",
            "0",
            "-o",
            str(output),
        ]
    )
    cli_main.cmd_structure_search(args)

    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["task_count"] == 2
    assert payload["match_count"] == 2
    assert payload["output_path"] == str(output)
    assert payload["errors"] == []
    assert client.list_calls[0] == {
        "page": 1,
        "per_page": 100,
        "searched_smiles": "CCO",
        "folder_id": 7,
        "view": 0,
    }
    assert client.structure_calls == [(101, "CCO"), (102, "CCO")]

    with output.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2
    assert rows[0]["task_id"] == "101"
    assert rows[0]["smiles"] == "CCO"
    assert rows[0]["page_idx"] == "2"
    assert rows[0]["pos_infos"].startswith("[")
    assert rows[1]["task_id"] == "102"
    assert rows[1]["smiles"] == "CCN"


def test_structure_search_rejects_backend_task_listing_error(monkeypatch, tmp_path) -> None:
    class ErrorClient(FakeSearchClient):
        def list_accessible_patents(self, **kwargs):
            return {"code": 0, "data": {}, "message": "Invalid SMILES"}

    monkeypatch.setattr(
        cli_main,
        "create_patsight_client_for_command",
        lambda args, command_name: ErrorClient(workdir=str(tmp_path)),
    )
    args = cli_main.build_parser().parse_args(
        ["structure", "search", "--smiles", "not-a-smiles", "-o", str(tmp_path / "hits.csv")]
    )

    with pytest.raises(ClientError, match="Invalid SMILES"):
        cli_main.cmd_structure_search(args)


def test_structure_search_continues_after_single_task_error(monkeypatch, tmp_path, capsys) -> None:
    class PartialFailureClient(FakeSearchClient):
        def get_task_structures(self, task_id, *, sub_structure=None):
            if task_id == 101:
                return {"code": 0, "message": "one task failed"}
            return super().get_task_structures(task_id, sub_structure=sub_structure)

    client = PartialFailureClient(workdir=str(tmp_path))
    monkeypatch.setattr(
        cli_main,
        "create_patsight_client_for_command",
        lambda args, command_name: client,
    )
    output = tmp_path / "hits.csv"
    args = cli_main.build_parser().parse_args(
        ["structure", "search", "--smiles", "CCO", "-o", str(output)]
    )
    cli_main.cmd_structure_search(args)

    payload = json.loads(capsys.readouterr().out)
    assert payload["match_count"] == 1
    assert payload["errors"] == [{"task_id": "101", "error": "one task failed"}]
