"""Integration tests on the regtest stack. Every test here is marked regtest."""

from __future__ import annotations

import pytest
from chains import Chain
from harness import BitcoinCore, stack_is_up


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "tests/integration" in str(item.path):
            item.add_marker(pytest.mark.regtest)


@pytest.fixture(params=["electrum", "cbf"])
def chain(request: pytest.FixtureRequest) -> Chain:
    return Chain(str(request.param))


@pytest.fixture(scope="session")
def core() -> BitcoinCore:
    if not stack_is_up():
        pytest.skip("regtest stack is not running (make regtest-up)")
    node = BitcoinCore()
    node.fund_miner()
    return node
