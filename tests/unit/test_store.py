"""SQLite store: lossless round trip of wallets, labels, profiles and caches."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from hypothesis import HealthCheck, given, settings
from properties.strategies import wallets
from scenario_loader import load_all

from thegreycow.bip329 import parse_jsonl
from thegreycow.core.model.domain import FounderClass, Group, Settings, Wallet
from thegreycow.core.privacy.params import STANDARD, STRICT
from thegreycow.store import SCHEMA_VERSION, CoinjoinStatus, Store, StoreError
from thegreycow.wallet_file import WalletFile, load, parse

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

FIXTURES = Path(__file__).parent.parent / "fixtures"
SCENARIOS = load_all()


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store.open_dir(tmp_path / "data")


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.id)
def test_scenario_wallets_round_trip(scenario: object, tmp_path: Path) -> None:
    wf: WalletFile = scenario.wallet_file  # type: ignore[attr-defined]
    with Store.open_dir(tmp_path) as store:
        store.save_wallet(wf.wallet)
    with Store.open_dir(tmp_path) as store:
        assert store.load_wallet() == wf.wallet


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(wf=wallets())
def test_random_wallets_round_trip(wf: WalletFile) -> None:
    with Store(":memory:") as store:
        store.save_wallet(wf.wallet)
        assert store.load_wallet() == wf.wallet


def test_settings_vout_and_tip_round_trip(store: Store) -> None:
    wf = load(FIXTURES / "labelled-wallet.yaml")
    wallet = Wallet(
        founders=wf.wallet.founders,
        transactions=wf.wallet.transactions,
        settings=Settings(
            group_overrides={FounderClass.P2P_TRACE: Group.IDENTIFIED},
            remix_fee_per_round=300,
            long_term_feerate=12.5,
        ),
        tip_height=812,
    )
    store.save_wallet(wallet)
    assert store.load_wallet() == wallet


def test_load_applies_labels_like_a_wallet_file(store: Store) -> None:
    path = FIXTURES / "labelled-wallet.yaml"
    from_yaml = load(path)
    text = path.read_text("utf-8").replace("labels: sparrow-labels.jsonl\n", "")
    plain = parse(yaml.safe_load(text))
    assert plain.labels is None
    store.save_wallet(plain.wallet)
    store.set_labels(from_yaml.labels)
    loaded = store.load()
    assert loaded.wallet == from_yaml.wallet
    assert loaded.labels == from_yaml.labels
    assert loaded.label_warnings == from_yaml.label_warnings


def test_labels_keep_unknown_records_and_upsert(store: Store) -> None:
    labels = parse_jsonl((FIXTURES / "sparrow-labels.jsonl").read_text("utf-8"))
    store.set_labels(labels)
    stored = store.labels()
    assert stored is not None
    assert stored.records == labels.records
    store.upsert_label({"type": "output", "ref": "d3:0", "label": "tgc:MIN"})
    store.upsert_label({"type": "tx", "ref": "new", "label": "x"})
    stored = store.labels()
    assert stored is not None
    assert stored.find("output", "d3:0") == {
        "type": "output",
        "ref": "d3:0",
        "label": "tgc:MIN",
    }
    assert len(stored.records) == len(labels.records) + 1


def test_no_labels_is_none(store: Store) -> None:
    assert store.labels() is None
    assert store.load().labels is None


def test_profiles(store: Store) -> None:
    store.save_profile("mine", {"base": "strict", "a_min": 80})
    profiles = store.profiles()
    assert profiles["mine"].a_min == 80
    assert profiles["mine"].max_inputs == STRICT.max_inputs
    with pytest.raises(Exception, match="a_min"):
        store.save_profile("bad", {"a_min": 10_000})


def test_coinjoin_candidates(store: Store) -> None:
    assert store.add_candidates(["a", "b"]) == ["a", "b"]
    assert store.add_candidates(["b", "c"]) == ["c"]
    store.set_candidate("a", CoinjoinStatus.CONFIRMED, "kruw")
    cands = store.candidates()
    assert cands["a"].status is CoinjoinStatus.CONFIRMED
    assert cands["a"].coordinator == "kruw"
    assert cands["b"].status is CoinjoinStatus.PENDING
    with pytest.raises(StoreError):
        store.set_candidate("zz", CoinjoinStatus.REJECTED)


def test_caches_go_stale_when_the_graph_changes(store: Store) -> None:
    wf = SCENARIOS[2].wallet_file
    store.save_wallet(wf.wallet)
    assert store.cached_anonsets(STANDARD) is None
    store.refresh_caches(wf.wallet, STANDARD)
    cached = store.cached_anonsets(STANDARD)
    assert cached is not None
    assert set(cached) == {
        o.id for t in wf.wallet.transactions for o in t.outputs if o.own
    }
    store.upsert_label({"type": "tx", "ref": "x", "label": "y"})
    assert store.cached_anonsets(STANDARD) is None


def test_warnings_are_recorded(store: Store) -> None:
    store.record_warning("m1,m2", "R4", "strong_warning", "hermanas", True)
    assert store.warnings() == [("m1,m2", "R4", "strong_warning", "hermanas", True)]


def test_invalid_wallet_is_refused(store: Store) -> None:
    wf = SCENARIOS[0].wallet_file
    tx = wf.wallet.transactions[0]
    broken = Wallet(founders={}, transactions=(tx, tx))
    with pytest.raises(StoreError, match="invalid"):
        store.save_wallet(broken)


@pytest.mark.parametrize(
    ("schema", "later"),
    [(1, ("payjoin", "bdk_changeset")), (2, ("bdk_changeset",))],
)
def test_every_older_schema_opens_and_migrates(
    tmp_path: Path, schema: int, later: tuple[str, ...]
) -> None:
    # A data directory made by any earlier version must open: rebuild one of
    # that schema by dropping the tables added after it.
    wallet = load(EXAMPLES / "cartera-variada.yaml").wallet
    with Store.open_dir(tmp_path) as store:
        store.save_wallet(wallet)
    with Store.open_dir(tmp_path) as store, store._db as db:
        for table in later:
            db.execute(f"DROP TABLE {table}")
        db.execute("UPDATE version SET schema = ?", (schema,))
    with Store.open_dir(tmp_path) as store:
        assert store.load_wallet() == wallet
        assert store._db.execute("SELECT schema FROM version").fetchone() == (
            SCHEMA_VERSION,
        )
        tables = {
            row[0]
            for row in store._db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert set(later) <= tables


def test_newer_schema_is_refused(tmp_path: Path) -> None:
    with Store.open_dir(tmp_path) as store, store._db as db:
        db.execute("UPDATE version SET schema = 99")
    with pytest.raises(StoreError, match="newer"):
        Store.open_dir(tmp_path)
