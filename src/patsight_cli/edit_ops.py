"""Read/verify/diff/confirm/write/readback helpers for PatSight edits.

The backend's single-record endpoints are the only writes used here.  Each command
must show a preview first, never retry an ambiguous request, and report a readback
mismatch separately from a write failure.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from patsight_cli.clients.patsight import PatSightAuthError, PatSightWriteError, PatSightWriteOutcomeUnknown
from patsight_cli.exceptions import ClientError


class WriteOutcomeError(ClientError):
    """A write response was empty, non-object, or had no result code; success is unproven."""


@dataclass
class EditResult:
    status: str
    target: dict[str, Any]
    preview: dict[str, Any]
    response: dict[str, Any]
    readback: dict[str, Any] | None
    message: str | None = None


def backend_error(response: Any) -> str | None:
    """Convert an HTTP-200 business failure envelope to a readable message."""
    if not isinstance(response, Mapping):
        return "Response is not a JSON object."
    code = response.get("code")
    if code is None or str(code) in {"1", "200"}:
        return None
    message = response.get("message") or response.get("error") or f"backend returned code {code}"
    return str(message)


def _id_matches(actual: Any, expected: Any) -> bool:
    return actual is not None and expected is not None and str(actual) == str(expected)


def _effective_assay_type(value: Any) -> int | None:
    """后端把 NULL 的 data_type 当作活性(0)，列表里的整数字段也可能被序列化成字符串。"""
    if value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _compound_matches(compound: Mapping[str, Any], *, property_id: int | None,
                       compound_id: str | None, compound_number: str | None) -> bool:
    actual_property_id = compound.get("property_id")
    if actual_property_id is None:
        actual_property_id = compound.get("id")
    if property_id is not None and not _id_matches(actual_property_id, property_id):
        return False
    if compound_id is not None and not _id_matches(compound.get("compound_id"), compound_id):
        return False
    if compound_number is not None and not _id_matches(
        compound.get("compound_number"), compound_number
    ):
        return False
    return True


def find_molecule(compounds_response: Mapping[str, Any], mol_id: int, *,
                  property_id: int | None = None, compound_id: str | None = None,
                  compound_number: str | None = None, data_type: int | None = None) -> dict[str, Any]:
    """Find one molecule and its compound in the existing compounds response.

    For ADMET the same compound can appear once per structure; matching property_id
    and compound_id together is what prevents editing the wrong row.
    """
    data = compounds_response.get("data")
    compounds = data.get("compounds") if isinstance(data, Mapping) else None
    matches: list[tuple[Mapping[str, Any], Mapping[str, Any]]] = []
    if isinstance(compounds, list):
        for compound in compounds:
            if not isinstance(compound, Mapping) or not _compound_matches(
                compound, property_id=property_id, compound_id=compound_id,
                compound_number=compound_number,
            ):
                continue
            for molecule in compound.get("mol_infos") or []:
                if isinstance(molecule, Mapping) and _id_matches(molecule.get("id"), mol_id):
                    matches.append((compound, molecule))
    assay_type = data_type if data_type in (0, 1) else None
    if assay_type is not None:
        matches = [
            (compound, molecule)
            for compound, molecule in matches
            if any(
                isinstance(a, Mapping) and _effective_assay_type(a.get("data_type")) == assay_type
                for a in (compound.get("assay_infos") or [])
            )
        ]
    if not matches:
        if assay_type is not None:
            raise ClientError(f"No {'ADMET' if assay_type else 'bioactivity'} records were found for mol_id {mol_id}.")
        raise ClientError(f"mol_id {mol_id} was not found in the current compound view.")
    if len(matches) > 1:
        raise ClientError(
            f"mol_id {mol_id} matched more than one compound row; specify --property-id, "
            "--compound-id, --compound-number, and --data-type."
        )
    compound, molecule = matches[0]
    return {"compound": dict(compound), "molecule": dict(molecule)}


def molecule_identity(molecule: Mapping[str, Any]) -> dict[str, Any]:
    """Return only identity/name fields; raw SDF is intentionally excluded."""
    return {
        "mol_id": molecule.get("id"),
        "smiles": molecule.get("smiles"),
        "iupac_name": molecule.get("iupac_name"),
        "structure_id": molecule.get("structure_id"),
    }


def find_assay(compound: Mapping[str, Any], task_id: int, property_id: int,
               assay_id: int, data_type: int) -> dict[str, Any]:
    """Read the complete four-field assay record from the compound response."""
    for assay in compound.get("assay_infos") or []:
        if isinstance(assay, Mapping) and _id_matches(assay.get("id"), assay_id):
            if _effective_assay_type(assay.get("data_type")) != data_type:
                raise ClientError("The selected data type does not match this assay record.")
            return {
                "task_id": task_id,
                "property_id": property_id,
                "compound_id": compound.get("compound_id"),
                "assay_id": assay.get("id"),
                "bioassay_model": assay.get("bioassay_model"),
                "measurement_parameter": assay.get("measurement_parameter"),
                "unit": assay.get("unit"),
                "qualitative_value": assay.get("qualitative_value"),
                "data_type": data_type,
            }
    raise ClientError(f"assay_id {assay_id} was not found in the selected compound.")


def preview_diff(before: Mapping[str, Any], after: Mapping[str, Any],
                 *, fields: tuple[str, ...]) -> dict[str, Any]:
    changes = {
        field: {"before": before.get(field), "after": after.get(field)}
        for field in fields if before.get(field) != after.get(field)
    }
    return {"before": dict(before), "after": dict(after), "changed_fields": changes}


def confirm_change(args: Any, preview: Mapping[str, Any]) -> str:
    """Return apply/cancelled/confirm_required; never write by default.

    A TTY asks interactively.  --yes is only for scripts whose user has already
    approved the action, while --interactive allows an explicit stdin answer.
    """
    if not preview.get("changed_fields"):
        raise ClientError("No fields would change; nothing to write.")
    if getattr(args, "yes", False):
        return "apply"
    if getattr(args, "interactive", False) or sys.stdin.isatty():
        try:
            print("Apply this change? [y/N] ", end="", file=sys.stderr, flush=True)
            answer = sys.stdin.readline().strip().lower()
        except (EOFError, KeyboardInterrupt):
            return "cancelled"
        return "apply" if answer in {"y", "yes"} else "cancelled"
    return "confirm_required"


def write_and_readback(*, preview: Mapping[str, Any], write: Callable[[], Mapping[str, Any]],
                       readback: Callable[[], Mapping[str, Any]],
                       fields: tuple[str, ...]) -> EditResult:
    """Run one write and report readback failures without retrying the write."""
    try:
        response = write()
        if not isinstance(response, Mapping):
            raise WriteOutcomeError("Write returned no JSON object; result unknown.")
        if response.get("code") is None:
            raise WriteOutcomeError("Write response did not report a result code; outcome unknown.")
    except (PatSightWriteOutcomeUnknown, WriteOutcomeError) as exc:
        return EditResult("result_unknown", dict(preview["before"]), dict(preview), {}, None,
                          f"{exc} Read the target before retrying.")
    except (PatSightWriteError, PatSightAuthError) as exc:
        return EditResult("write_failed", dict(preview["before"]), dict(preview), {}, None, str(exc))
    error = backend_error(response)
    if error:
        return EditResult("write_failed", dict(preview["before"]), dict(preview), dict(response), None, error)
    try:
        after = readback()
    except Exception as exc:
        return EditResult(
            "readback_failed", dict(preview["before"]), dict(preview), dict(response), None,
            f"Write response was successful, but readback failed: {exc}",
        )
    mismatches = {
        field: {"expected": preview["after"].get(field), "actual": after.get(field)}
        for field in fields
        if preview["after"].get(field) != after.get(field)
    }
    if mismatches:
        return EditResult(
            "readback_mismatch", dict(preview["before"]), dict(preview), dict(response), dict(after),
            f"Readback does not match the requested value: {mismatches}",
        )
    return EditResult("written", dict(preview["before"]), dict(preview), dict(response), dict(after))
