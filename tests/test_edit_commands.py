"""编辑命令：写前确认、写后读回，以及写失败不重试。"""

from __future__ import annotations

import importlib
import json
from types import SimpleNamespace

import pytest

from patsight_cli.clients.patsight import (
    PatSightWriteError,
    PatSightWriteOutcomeUnknown,
)
from patsight_cli.exceptions import ClientError

cli_main = importlib.import_module("patsight_cli.cli.main")


def run_command(monkeypatch, client, argv):
    monkeypatch.setattr(
        cli_main, "create_patsight_client_for_command", lambda args, command_name: client
    )
    args = cli_main.build_parser().parse_args(argv)
    return args.func(args)


@pytest.fixture(autouse=True)
def noninteractive_stdin(monkeypatch):
    monkeypatch.setattr(
        "patsight_cli.edit_ops.sys.stdin", SimpleNamespace(isatty=lambda: False)
    )


class StructureClient:
    def __init__(self, *, action="0"):
        self.action = action
        self.writes = []
        self.conversions = []
        self.write_error = None
        self.readback_error = None
        self.ignore_write = False
        self.mol = {
            "id": 9,
            "smiles": "CC",
            "iupac_name": "ethane",
            "structure_id": "S-9",
            "sdf_str": "current sdf",
        }
        self.molecules = [dict(self.mol)]
        self.list_mol_smiles = None
        self.get_molecule_calls = 0

    def get_patent_detail(self, task_id):
        return {"code": 1, "data": {"id": task_id, "action": self.action}}

    def get_task_structures(self, task_id):
        return {
            "code": 1,
            "data": {
                "structures": [
                    {
                        "id": 5,
                        "property_id": 5,
                        "structure_key": "S-9",
                        "compound_number": "1",
                        "quality": "high",
                        "duplicate_number": 1,
                        "duplicate_count": 1,
                        "mol_infos": [
                            {
                                "id": 9,
                                "smiles": self.list_mol_smiles or "CC",
                                "sdf_str": "page sdf",
                                "inchi": "InChI=1S/C2H6",
                                "iupac_name": "ethane",
                                "page_idx": 1,
                                "mol_idx": 1,
                                "relative_rect": [0.1, 0.2, 0.3, 0.4],
                                "pos_infos": [{"page_idx": 1, "relative_rect": [0.1, 0.2, 0.3, 0.4]}],
                            }
                        ],
                    }
                ]
            },
        }

    def get_task_molecules(self, task_id, *, page=1, per_page=100, pdf_page=None):
        return {
            "code": 1,
            "data": {
                "count": len(self.molecules),
                "molecules": [
                    {
                        "id": row["id"],
                        "property_id": None if self.action in {"2", "6", "26"} else 5,
                        "structure_id": row["structure_id"],
                        "smiles": self.list_mol_smiles or row["smiles"],
                        "iupac_name": row["iupac_name"],
                        "page_idx": 1,
                        "mol_idx": 1,
                        "pos_infos": [{"page_idx": 1, "relative_rect": [0, 0, 1, 1]}],
                    }
                    for row in self.molecules
                ],
            },
        }

    def get_molecule(self, task_id, mol_id):
        self.get_molecule_calls += 1
        if self.readback_error is not None and self.get_molecule_calls > 1:
            raise self.readback_error
        return {"code": 1, "data": dict(self.mol)}

    def convert_iupac_to_smiles(self, iupac_name):
        self.conversions.append(iupac_name)
        return {"code": 1, "data": {"smiles": "CCC"}}

    def update_task_structure(self, task_id, mol_id, *, smiles, sdf_str):
        self.writes.append(("structure", task_id, mol_id, smiles, sdf_str))
        if self.write_error:
            raise self.write_error
        if not self.ignore_write:
            self.mol["smiles"] = smiles
        return {"code": 1, "data": {}}

    def update_task_iupac_structure(self, task_id, mol_id, *, smiles, sdf_str, iupac_name=None):
        self.writes.append(("iupac", task_id, mol_id, smiles, sdf_str, iupac_name))
        if self.write_error:
            raise self.write_error
        if not self.ignore_write:
            self.mol["smiles"] = smiles
            self.mol["iupac_name"] = iupac_name or "generated name"
        return {"code": 1, "data": {}}


class CompoundClient:
    def __init__(self):
        self.authored = {
            "compounds": [
                {
                    "property_id": 5,
                    "compound_id": "C-5",
                    "compound_number": "5",
                    "mol_infos": [{"id": 9, "smiles": "CC", "iupac_name": "ethane"}],
                    "assay_infos": [
                        {
                            "id": 7,
                            "data_type": 1,
                            "bioassay_model": "model 7",
                            "measurement_parameter": "param 7",
                            "unit": "nM",
                            "qualitative_value": "1",
                        },
                        {
                            "id": 8,
                            "data_type": 1,
                            "bioassay_model": "model 8",
                            "measurement_parameter": "param 8",
                            "unit": "nM",
                            "qualitative_value": "2",
                        },
                    ],
                },
                {
                    "property_id": 6,
                    "compound_id": "C-6",
                    "compound_number": "6",
                    "mol_infos": [{"id": 10, "smiles": "CCC", "iupac_name": "propane"}],
                    "assay_infos": [
                        {
                            "id": 11,
                            "data_type": 1,
                            "bioassay_model": "model 11",
                            "measurement_parameter": "param 11",
                            "unit": "nM",
                            "qualitative_value": "3",
                        }
                    ],
                },
            ]
        }
        self.writes = []
        self.readback_error = None

    def get_patent_detail(self, task_id):
        return {"code": 1, "data": {"id": task_id, "action": "0"}}

    def get_task_molecules(self, task_id, *, page=1, per_page=100, pdf_page=None):
        raise AssertionError("compound target must use the compounds view")

    def get_task_compounds(self, task_id, *, bioactivity_data_type=0):
        if self.readback_error is not None and self.writes:
            raise self.readback_error
        return {"code": 1, "data": self.authored}

    def update_compound_structure(self, task_id, property_id, mol_id, *, smiles, sdf_str):
        self.writes.append(("compound-structure", task_id, property_id, mol_id, smiles, sdf_str))
        for compound in self.authored["compounds"]:
            if compound["property_id"] == property_id:
                for mol in compound["mol_infos"]:
                    if mol["id"] == mol_id:
                        mol["smiles"] = smiles
        return {"code": 1, "data": {}}

    def update_compound_assay(self, task_id, property_id, assay_infos):
        self.writes.append(("assay", task_id, property_id, assay_infos))
        for compound in self.authored["compounds"]:
            if compound["property_id"] == property_id:
                for assay in compound["assay_infos"]:
                    for update in assay_infos:
                        if assay["id"] == update["id"]:
                            assay.update(update)
        return {"code": 1, "data": {}}


def capture_json(capsys):
    out, err = capsys.readouterr()
    text = out or err
    return json.loads(text)


def test_structure_preview_requires_confirmation(monkeypatch, capsys):
    client = StructureClient()
    with pytest.raises(SystemExit):
        run_command(
            monkeypatch, client,
            ["structure", "edit", "--task-id", "1", "--mol-id", "9", "--smiles", "CCO"],
        )

    payload = capture_json(capsys)
    assert payload["status"] == "confirm_required"
    assert payload["preview"]["changed_fields"]["smiles"] == {"before": "CC", "after": "CCO"}
    assert client.writes == []


def test_structure_edit_writes_smiles_and_generated_sdf(monkeypatch, capsys):
    client = StructureClient()
    run_command(
        monkeypatch, client,
        ["structure", "edit", "--task-id", "1", "--mol-id", "9", "--smiles", "CCO", "--yes"],
    )
    payload = json.loads(capsys.readouterr().out)

    assert payload["status"] == "written"
    assert payload["target"]["mol_id"] == 9
    assert len(client.writes) == 1
    _, task_id, mol_id, smiles, sdf_str = client.writes[0]
    assert (task_id, mol_id, smiles) == (1, 9, "CCO")
    assert sdf_str and "V2000" in sdf_str


def test_structure_noop_is_rejected_even_with_yes(monkeypatch):
    client = StructureClient()
    with pytest.raises(ClientError, match="No fields would change"):
        run_command(
            monkeypatch, client,
            ["structure", "edit", "--task-id", "1", "--mol-id", "9", "--smiles", "CC", "--yes"],
        )
    assert client.writes == []


def test_pure_structure_task_uses_iupac_edit(monkeypatch, capsys):
    client = StructureClient(action="2")
    run_command(
        monkeypatch, client,
        ["structure", "edit-iupac", "--task-id", "1", "--mol-id", "9", "--smiles", "CCO", "--yes"],
    )
    payload = json.loads(capsys.readouterr().out)

    assert payload["status"] == "written"
    assert client.writes[0][0] == "iupac"


@pytest.mark.parametrize("action", ["2", "6", "26"])
def test_iupac_task_cannot_bypass_the_iupac_route(monkeypatch, action):
    client = StructureClient(action=action)
    with pytest.raises(ClientError, match="use structure edit-iupac"):
        run_command(
            monkeypatch, client,
            ["structure", "edit", "--task-id", "1", "--mol-id", "9", "--smiles", "CCO", "--yes"],
        )
    assert client.writes == []


def test_iupac_name_only_uses_the_existing_conversion_service(monkeypatch, capsys):
    client = StructureClient(action="6")
    client.molecules = [dict(client.mol)]
    run_command(
        monkeypatch, client,
        ["structure", "edit-iupac", "--task-id", "1", "--mol-id", "9",
         "--iupac-name", "propane", "--yes"],
    )
    payload = json.loads(capsys.readouterr().out)

    assert payload["status"] == "written"
    assert client.conversions == ["propane"]
    _, _task, _mol, smiles, sdf_str, name = client.writes[0]
    assert (smiles, name) == ("CCC", "propane")
    assert "V2000" in sdf_str


def test_iupac_structure_only_lets_the_server_regenerate_the_name(monkeypatch, capsys):
    client = StructureClient(action="6")
    run_command(
        monkeypatch, client,
        ["structure", "edit-iupac", "--task-id", "1", "--mol-id", "9",
         "--smiles", "CCN", "--yes"],
    )
    payload = json.loads(capsys.readouterr().out)

    assert payload["status"] == "written"
    assert client.conversions == []
    assert client.writes[0][-1] is None
    # The old name is not shown as the final value: the server regenerates it.
    assert payload["preview"]["after"]["iupac_name"] is None
    assert "regenerate" in payload["preview"]["note"]
    assert payload["readback"]["iupac_name"] == "generated name"


def test_iupac_smiles_and_name_must_agree(monkeypatch):
    client = StructureClient(action="6")
    with pytest.raises(ClientError, match="does not match"):
        run_command(
            monkeypatch, client,
            ["structure", "edit-iupac", "--task-id", "1", "--mol-id", "9",
             "--smiles", "CCO", "--iupac-name", "propane", "--yes"],
        )
    assert client.writes == []


@pytest.mark.parametrize(
    "error,status",
    [
        (PatSightWriteOutcomeUnknown("timeout"), "result_unknown"),
        (PatSightWriteError("HTTP 400"), "write_failed"),
    ],
)
def test_write_errors_are_reported_without_retrying(monkeypatch, capsys, error, status):
    client = StructureClient()
    client.write_error = error
    with pytest.raises(SystemExit):
        run_command(
            monkeypatch, client,
            ["structure", "edit", "--task-id", "1", "--mol-id", "9", "--smiles", "CCO", "--yes"],
        )
    payload = capture_json(capsys)
    assert payload["status"] == status
    assert len(client.writes) == 1


def test_write_response_without_result_code_is_not_assumed_to_have_succeeded(monkeypatch, capsys):
    client = StructureClient()
    client.ignore_write = True
    original_update = client.update_task_structure

    def update_without_code(task_id, mol_id, *, smiles, sdf_str):
        original_update(task_id=task_id, mol_id=mol_id, smiles=smiles, sdf_str=sdf_str)
        return {}

    client.update_task_structure = update_without_code
    with pytest.raises(SystemExit):
        run_command(
            monkeypatch, client,
            ["structure", "edit", "--task-id", "1", "--mol-id", "9", "--smiles", "CCO", "--yes"],
        )

    payload = capture_json(capsys)
    assert payload["status"] == "result_unknown"
    assert len(client.writes) == 1


def test_readback_mismatch_is_not_success(monkeypatch, capsys):
    client = StructureClient()
    client.ignore_write = True
    with pytest.raises(SystemExit):
        run_command(
            monkeypatch, client,
            ["structure", "edit", "--task-id", "1", "--mol-id", "9", "--smiles", "CCO", "--yes"],
        )
    payload = capture_json(capsys)
    assert payload["status"] == "readback_mismatch"


def test_readback_failure_is_separate_from_write_failure(monkeypatch, capsys):
    client = StructureClient()
    client.readback_error = RuntimeError("network down")
    with pytest.raises(SystemExit):
        run_command(
            monkeypatch, client,
            ["structure", "edit", "--task-id", "1", "--mol-id", "9", "--smiles", "CCO", "--yes"],
        )
    payload = capture_json(capsys)
    assert payload["status"] == "readback_failed"


def test_target_changed_after_preview_blocks_the_write(monkeypatch):
    client = StructureClient()
    client.mol["smiles"] = "CCN"
    with pytest.raises(ClientError, match="Target changed after preview"):
        run_command(
            monkeypatch, client,
            ["structure", "edit", "--task-id", "1", "--mol-id", "9", "--smiles", "CCO", "--yes"],
        )
    assert client.writes == []


def test_activity_edit_submits_all_four_fields_for_one_assay(monkeypatch, capsys):
    client = CompoundClient()
    run_command(
        monkeypatch, client,
        ["activity", "edit", "--task-id", "1", "--mol-id", "9", "--property-id", "5",
         "--assay-id", "7", "--data-type", "admet", "--value", "9", "--yes"],
    )
    payload = json.loads(capsys.readouterr().out)

    assert payload["status"] == "written"
    write = client.writes[0]
    assert write[0] == "assay"
    assay_infos = write[3]
    assert len(assay_infos) == 1
    assert assay_infos[0] == {
        "id": 7,
        "bioassay_model": "model 7",
        "measurement_parameter": "param 7",
        "unit": "nM",
        "qualitative_value": "9",
    }
    assert "data_type" not in assay_infos[0]
    # Another assay on the same compound is untouched.
    assert client.authored["compounds"][1]["assay_infos"][0]["qualitative_value"] == "3"
    assert client.authored["compounds"][0]["assay_infos"][1]["qualitative_value"] == "2"


def test_activity_preview_does_not_write_without_confirmation(monkeypatch, capsys):
    client = CompoundClient()
    with pytest.raises(SystemExit):
        run_command(
            monkeypatch, client,
            ["activity", "edit", "--task-id", "1", "--mol-id", "9", "--property-id", "5",
             "--assay-id", "7", "--data-type", "admet", "--value", "9"],
        )
    payload = capture_json(capsys)
    assert payload["status"] == "confirm_required"
    assert client.writes == []


def test_activity_edit_rejects_wrong_data_type(monkeypatch):
    client = CompoundClient()
    with pytest.raises(ClientError, match="No bioactivity records"):
        run_command(
            monkeypatch, client,
            ["activity", "edit", "--task-id", "1", "--mol-id", "9", "--property-id", "5",
             "--assay-id", "7", "--data-type", "bio", "--value", "9", "--yes"],
        )
    assert client.writes == []


def test_activity_edit_rejects_overlong_qualitative_value(monkeypatch):
    client = CompoundClient()
    with pytest.raises(ClientError, match="qualitative_value is longer than 100 characters"):
        run_command(
            monkeypatch, client,
            ["activity", "edit", "--task-id", "1", "--mol-id", "9", "--property-id", "5",
             "--assay-id", "7", "--data-type", "admet", "--value", "v" * 101, "--yes"],
        )
    assert client.writes == []


def test_compound_structure_preview_warns_about_shared_views(monkeypatch, capsys):
    client = CompoundClient()
    with pytest.raises(SystemExit):
        run_command(
            monkeypatch, client,
            ["structure", "edit-compound", "--task-id", "1", "--mol-id", "9",
             "--property-id", "5", "--smiles", "CCO"],
        )
    payload = capture_json(capsys)
    assert payload["preview"]["impact"]["property_id"] == 5
    assert "bioactivity and ADMET" in payload["preview"]["impact"]["note"]
    assert client.writes == []


def test_compound_structure_edit_updates_only_the_selected_record(monkeypatch, capsys):
    client = CompoundClient()
    run_command(
        monkeypatch, client,
        ["structure", "edit-compound", "--task-id", "1", "--mol-id", "9",
         "--property-id", "5", "--smiles", "CCO", "--yes"],
    )
    payload = json.loads(capsys.readouterr().out)

    assert payload["status"] == "written"
    assert client.writes[0][:4] == ("compound-structure", 1, 5, 9)
    assert client.authored["compounds"][0]["mol_infos"][0]["smiles"] == "CCO"
    assert client.authored["compounds"][1]["mol_infos"][0]["smiles"] == "CCC"


def test_edit_target_ids_match_when_the_server_returns_strings():
    from patsight_cli.edit_ops import find_assay, find_molecule

    response = {
        "data": {
            "compounds": [
                {
                    "property_id": "5",
                    "compound_id": "C-5",
                    "compound_number": "5",
                    "mol_infos": [{"id": "9", "smiles": "CC"}],
                    "assay_infos": [
                        {"id": "7", "data_type": 1, "qualitative_value": "1"}
                    ],
                }
            ]
        }
    }

    found = find_molecule(response, 9, property_id=5, data_type=1)
    assert found["compound"]["compound_id"] == "C-5"
    assay = find_assay(found["compound"], task_id=1, property_id=5, assay_id=7, data_type=1)
    assert assay["assay_id"] == "7"


def test_molecule_lookup_uses_data_type_to_disambiguate_rows() -> None:
    from patsight_cli.edit_ops import find_molecule

    response = {
        "data": {
            "compounds": [
                {"property_id": 5, "assay_infos": [{"id": 1, "data_type": 0}],
                 "mol_infos": [{"id": 9, "smiles": "CC"}]},
                {"property_id": 6, "assay_infos": [{"id": 2, "data_type": 1}],
                 "mol_infos": [{"id": 9, "smiles": "CC"}]},
            ]
        }
    }

    found = find_molecule(response, 9, data_type=1)

    assert found["compound"]["property_id"] == 6


def test_structure_list_exposes_edit_target_ids(monkeypatch, capsys):
    client = StructureClient()
    run_command(monkeypatch, client, ["structure", "list", "--task-id", "1"])

    payload = json.loads(capsys.readouterr().out)
    assert payload["task_id"] == "1"
    assert payload["count"] == 1
    row = payload["rows"][0]
    assert (row["task_id"], row["mol_id"], row["property_id"]) == ("1", 9, 5)
    assert row["iupac_name"] == "ethane"
