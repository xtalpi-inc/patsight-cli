"""本地 SMILES 转换：保留输入文本，且生成的 SDF 必须表示同一结构。"""

from __future__ import annotations

import pytest
from rdkit import Chem

from patsight_cli.exceptions import ClientError
from patsight_cli.structure_convert import structure_input_from_smiles


def test_smiles_round_trip_is_consistent() -> None:
    converted = structure_input_from_smiles("  CCO  ")

    assert converted.smiles == "CCO"
    assert converted.sdf_str
    molecule = Chem.MolFromMolBlock(converted.sdf_str, sanitize=True, removeHs=True)
    assert molecule is not None
    assert Chem.MolToSmiles(molecule, canonical=True) == converted.canonical_smiles


def test_unspecified_stereo_is_not_invented() -> None:
    converted = structure_input_from_smiles("CC(F)Cl")

    molecule = Chem.MolFromMolBlock(converted.sdf_str, sanitize=True, removeHs=True)
    assert molecule is not None
    assert Chem.MolToSmiles(molecule, canonical=True) == "CC(F)Cl"


def test_unspecified_double_bond_is_marked_as_either() -> None:
    converted = structure_input_from_smiles("CC=CC")

    molecule = Chem.MolFromMolBlock(converted.sdf_str, sanitize=True, removeHs=True)
    assert molecule is not None
    assert Chem.MolToSmiles(molecule, canonical=True) == "CC=CC"
    assert any(
        bond.GetStereo() == Chem.BondStereo.STEREOANY for bond in molecule.GetBonds()
    )


@pytest.mark.parametrize("smiles", ["", "   ", "C1C", "not-a-smiles"])
def test_invalid_smiles_fails_before_any_write(smiles: str) -> None:
    with pytest.raises(ClientError):
        structure_input_from_smiles(smiles)
