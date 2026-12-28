"""Turn a user-supplied SMILES into the paired SMILES/SDF representation existing APIs require.

PatSight's structure write endpoints accept SMILES and an SDF string together.  The CLI
only asks for SMILES, so the SDF is generated locally and never round-tripped through a
network conversion service.
"""

from __future__ import annotations

from dataclasses import dataclass

from rdkit import Chem, rdBase
from rdkit.Chem import rdDepictor

from patsight_cli.exceptions import ClientError


@dataclass(frozen=True)
class StructureInput:
    smiles: str
    sdf_str: str
    canonical_smiles: str


def structure_input_from_smiles(smiles: str) -> StructureInput:
    """Validate one SMILES and create a 2D SDF that encodes the same molecule.

    The SDF is for display and storage, not for 3D modelling.  Embedding a 3D
    conformer would assign arbitrary configurations to unspecified stereo
    centres, turning a valid input such as ``CC(F)Cl`` into a different
    stereoisomer.  A 2D depiction cannot introduce tetrahedral stereo, but
    V2000 parsers may infer a double bond's configuration from coordinates
    unless unspecified bonds are explicitly marked as either.
    """
    source = (smiles or "").strip()
    if not source:
        raise ClientError("SMILES cannot be empty.")
    # RDKit reports parse/depiction problems on stderr; the CLI already turns
    # failures into its structured error output, so keep normal and error
    # output clean.
    with rdBase.BlockLogs():
        molecule = Chem.MolFromSmiles(source)
        if molecule is None:
            raise ClientError("Invalid SMILES.")
        try:
            Chem.SanitizeMol(molecule)
            canonical = Chem.MolToSmiles(molecule, canonical=True)
            rdDepictor.Compute2DCoords(molecule)
            for stereo in Chem.FindPotentialStereo(molecule):
                if (stereo.type == Chem.StereoType.Bond_Double
                        and stereo.specified == Chem.StereoSpecified.Unspecified):
                    bond = molecule.GetBondWithIdx(stereo.centeredOn)
                    bond.SetStereo(Chem.BondStereo.STEREOANY)
                    bond.SetBondDir(Chem.BondDir.EITHERDOUBLE)
            sdf = Chem.MolToMolBlock(molecule)
        except Exception as exc:
            raise ClientError(f"Unable to convert SMILES to a structure: {exc}") from exc

        generated = Chem.MolFromMolBlock(sdf, sanitize=True, removeHs=True)
        if generated is None or Chem.MolToSmiles(generated, canonical=True) != canonical:
            raise ClientError("Generated SDF does not match the supplied SMILES.")
    return StructureInput(smiles=source, sdf_str=sdf, canonical_smiles=canonical)
