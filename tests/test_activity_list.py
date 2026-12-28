"""多活性整理：一个实验一行，筛选在本机完成并保留原值限定符。"""

from __future__ import annotations

import csv
import importlib
import json

import pytest

from patsight_cli.activity_rows import (
    ACTIVITY_ROW_FIELDS,
    activity_rows_from_response,
    filter_activity_rows,
    write_activity_rows_csv,
)
from patsight_cli.exceptions import ClientError

cli_main = importlib.import_module("patsight_cli.cli.main")


def sample_compounds_response() -> dict:
    return {
        "code": 1,
        "data": {
            "compounds": [
                {
                    "compound_number": "12",
                    "compound_id": "c-12",
                    "mol_infos": [{"smiles": "CCO"}],
                    "assay_infos": [
                        {
                            "id": 1,
                            "bioassay_location": 3,
                            "bioassay_model": "EGFR",
                            "measurement_parameter": "IC50",
                            "unit": "nM",
                            "qualitative_value": "50",
                            "qualitative_value_signal": "=",
                            "data_type": 0,
                        },
                        {
                            "id": 2,
                            "bioassay_location": 3,
                            "bioassay_model": "EGFR",
                            "measurement_parameter": "IC50",
                            "unit": "nM",
                            "qualitative_value": "200",
                            "qualitative_value_signal": ">",
                            "data_type": 0,
                        },
                        {
                            "id": 3,
                            "bioassay_location": 4,
                            "bioassay_model": "HER2",
                            "measurement_parameter": "IC50",
                            "unit": "uM",
                            "qualitative_value": "1.2",
                            "qualitative_value_signal": "=",
                            "data_type": 0,
                        },
                    ],
                }
            ]
        },
    }


def test_activity_rows_expand_each_assay_and_keep_source() -> None:
    rows = activity_rows_from_response(
        "101",
        sample_compounds_response(),
        task_detail={"data": {"file_name": "US1.pdf", "title": "Test"}},
    )

    assert len(rows) == 3
    assert rows[0]["task_id"] == "101"
    assert rows[0]["file_name"] == "US1.pdf"
    assert rows[0]["compound_number"] == "12"
    assert rows[0]["smiles"] == "CCO"
    assert rows[0]["assay_id"] == 1
    assert rows[0]["bioassay_model"] == "EGFR"
    assert rows[0]["qualitative_value"] == "50"
    assert rows[0]["qualitative_value_signal"] == "="
    assert rows[2]["unit"] == "uM"


def test_activity_filter_combines_model_parameter_unit_and_numeric_value() -> None:
    rows = activity_rows_from_response("101", sample_compounds_response())

    selected = filter_activity_rows(
        rows,
        model="egfr",
        parameter="IC50",
        unit="nM",
        value="100",
        value_op="lt",
    )

    assert [row["assay_id"] for row in selected] == [1]
    # 不把 "=" 或 ">" 当成比较符，原值和限定符原样保留。
    assert selected[0]["qualitative_value"] == "50"
    assert selected[0]["qualitative_value_signal"] == "="

    eq = filter_activity_rows(rows, value="50", value_op="eq")
    assert [row["assay_id"] for row in eq] == [1]

    unit_selected = filter_activity_rows(rows, unit="uM")
    assert [row["assay_id"] for row in unit_selected] == [3]

    numeric_selected = filter_activity_rows(rows, value="100", value_op="gt")
    assert [row["assay_id"] for row in numeric_selected] == [2]


def test_activity_eq_and_ne_compare_zero_and_equivalent_numbers() -> None:
    rows = [
        {"assay_id": 1, "qualitative_value": 0},
        {"assay_id": 2, "qualitative_value": 0.0},
        {"assay_id": 3, "qualitative_value": 10.0},
        {"assay_id": 4, "qualitative_value": False},
        {"assay_id": 5, "qualitative_value": "0"},
    ]

    assert [
        row["assay_id"] for row in filter_activity_rows(rows, value="0", value_op="eq")
    ] == [1, 2, 5]
    assert [
        row["assay_id"] for row in filter_activity_rows(rows, value="0", value_op="ne")
    ] == [3, 4]
    assert [
        row["assay_id"] for row in filter_activity_rows(rows, value="10", value_op="eq")
    ] == [3]


def test_bioactivity_data_type_null_is_bio_and_accepts_string_values() -> None:
    from patsight_cli.edit_ops import _effective_assay_type

    assert _effective_assay_type(None) == 0
    assert _effective_assay_type("0") == 0
    assert _effective_assay_type("1") == 1
    assert _effective_assay_type("not-a-type") is None


def test_infinite_activity_values_are_not_numeric() -> None:
    rows = [{"assay_id": 1, "qualitative_value": "inf"}]
    assert filter_activity_rows(rows, value="inf", value_op="eq") == [
        {"assay_id": 1, "qualitative_value": "inf"}
    ]
    assert filter_activity_rows(rows, value="1", value_op="gt") == []


def test_activity_csv_header_is_stable_without_rows(tmp_path) -> None:
    path = write_activity_rows_csv(tmp_path / "activities.csv", [])
    with open(path, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert tuple(reader.fieldnames) == ACTIVITY_ROW_FIELDS
        assert list(reader) == []


def test_invalid_value_operator_is_rejected_even_without_rows() -> None:
    with pytest.raises(ValueError, match="Unsupported value operator"):
        filter_activity_rows([], value_op="unknown")


class FakeActivityClient:
    def __init__(self, *, compounds=None, detail=None, detail_error=None) -> None:
        self.compounds = compounds or sample_compounds_response()
        self.detail = detail or {"code": 1, "data": {"file_name": "US1.pdf", "title": "Test"}}
        self.detail_error = detail_error
        self.compound_calls: list[tuple[int, int]] = []
        self.detail_calls: list[int] = []

    def get_task_compounds(self, task_id, *, bioactivity_data_type=0, mode=None):
        self.compound_calls.append((task_id, bioactivity_data_type))
        return self.compounds

    def get_patent_detail(self, task_id):
        self.detail_calls.append(task_id)
        if self.detail_error:
            raise self.detail_error
        return self.detail


def test_activity_list_filters_locally_and_writes_csv(monkeypatch, tmp_path, capsys) -> None:
    client = FakeActivityClient()
    monkeypatch.setattr(
        cli_main,
        "create_patsight_client_for_command",
        lambda args, command_name: client,
    )
    output = tmp_path / "activities.csv"
    args = cli_main.build_parser().parse_args(
        [
            "activity",
            "list",
            "--task-id",
            "101",
            "--data-type",
            "bio",
            "--model",
            "EGFR",
            "--parameter",
            "IC50",
            "--unit",
            "nM",
            "--value-op",
            "lt",
            "--value",
            "100",
            "-o",
            str(output),
        ]
    )
    cli_main.cmd_activity_list(args)

    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["task_id"] == "101"
    assert payload["data_type"] == "bio"
    assert payload["count"] == 1
    assert payload["rows"][0]["assay_id"] == 1
    assert payload["output_path"] == str(output)
    assert client.compound_calls == [(101, 0)]
    assert client.detail_calls == [101]

    with output.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["file_name"] == "US1.pdf"
    assert rows[0]["qualitative_value"] == "50"
    assert rows[0]["qualitative_value_signal"] == "="


def test_activity_list_uses_admet_dataset_flag(monkeypatch, capsys) -> None:
    client = FakeActivityClient()
    monkeypatch.setattr(
        cli_main,
        "create_patsight_client_for_command",
        lambda args, command_name: client,
    )
    args = cli_main.build_parser().parse_args(
        ["activity", "list", "--task-id", "101", "--data-type", "admet"]
    )
    cli_main.cmd_activity_list(args)

    payload = json.loads(capsys.readouterr().out)
    assert payload["data_type"] == "admet"
    assert client.compound_calls == [(101, 1)]


def test_activity_list_reports_missing_source_without_dropping_rows(monkeypatch, capsys) -> None:
    from patsight_cli.clients.patsight import PatSightError

    client = FakeActivityClient(detail_error=PatSightError("detail unavailable"))
    monkeypatch.setattr(
        cli_main,
        "create_patsight_client_for_command",
        lambda args, command_name: client,
    )
    args = cli_main.build_parser().parse_args(["activity", "list", "--task-id", "101"])
    cli_main.cmd_activity_list(args)

    payload = json.loads(capsys.readouterr().out)
    assert payload["count"] == 3
    assert payload["source_error"] == "detail unavailable"
    assert payload["rows"][0]["file_name"] is None


def test_activity_list_rejects_numeric_filter_without_value() -> None:
    args = cli_main.build_parser().parse_args(
        ["activity", "list", "--task-id", "101", "--value-op", "lt"]
    )

    with pytest.raises(ClientError, match="--value is required"):
        cli_main.cmd_activity_list(args)


def test_activity_list_rejects_value_operator_without_value() -> None:
    args = cli_main.build_parser().parse_args(
        ["activity", "list", "--task-id", "101", "--value-op", "eq"]
    )

    with pytest.raises(ClientError, match="--value is required"):
        cli_main.cmd_activity_list(args)


def test_activity_list_rejects_nan_for_numeric_filter_before_network(monkeypatch) -> None:
    args = cli_main.build_parser().parse_args(
        ["activity", "list", "--task-id", "101", "--value-op", "lt", "--value", "nan"]
    )

    def unexpected_client(*_args, **_kwargs):
        raise AssertionError("validation must run before creating a network client")

    monkeypatch.setattr(cli_main, "create_patsight_client_for_command", unexpected_client)
    with pytest.raises(ClientError, match="must be numeric"):
        cli_main.cmd_activity_list(args)


def test_activity_list_rejects_non_numeric_value_for_numeric_filter() -> None:
    args = cli_main.build_parser().parse_args(
        ["activity", "list", "--task-id", "101", "--value-op", "lt", "--value", "abc"]
    )

    with pytest.raises(ClientError, match="must be numeric"):
        cli_main.cmd_activity_list(args)
