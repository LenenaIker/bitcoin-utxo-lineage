"""The localized errors of the periphery share one base and keep what
``str()`` gave before."""

from __future__ import annotations

from thegreycow.cbf import ChainError
from thegreycow.datadir import DataDirError
from thegreycow.errors import LocalizedError
from thegreycow.sync import DescriptorError


def test_each_error_keeps_its_str_and_base() -> None:
    chain = ChainError("cbf_sync_error", detail="x")
    desc = DescriptorError("desc_none")
    data = DataDirError("cli_cut_unknown", id="c1")
    assert all(isinstance(e, LocalizedError) for e in (chain, desc, data))
    assert isinstance(chain, RuntimeError) and isinstance(desc, ValueError)
    assert str(chain) == chain.text("en") != chain.text("es")
    assert str(desc) == desc.text("en")
    assert str(data) == "cli_cut_unknown"
    assert data.text("es") == "No hay ningún roundtrip c1."
