"""Public API of the TheGreyCow core.

Everything a client of the core may use is re-exported here: the CLI, the
desktop interface, the data periphery (YAML files, SQLite, BIP-329, BDK) and
future adapters. Anything else in the package is internal and may change
without notice. When a client needs something that is missing, add it here
instead of importing the internal module (tests/unit/test_boundary.py
enforces it).

The core is pure Python: it reads and writes no files, talks to no network
and imports only the standard library. It still carries the assumptions about
Bitcoin and Wasabi.
"""

from __future__ import annotations

from thegreycow.core.cuts.cutplan import (
    CutLeg,
    CutPlan,
    Family,
    families,
    max_with_cut,
    max_without_cut,
    offered_max,
    payment_fee,
    plan_cut,
    plan_cuts,
)
from thegreycow.core.cuts.cuts import (
    CUT_ID,
    DEFAULT_AMOUNT_TOLERANCE,
    DEFAULT_FEES,
    DEFAULT_MIN_AMOUNT,
    DEFAULT_MIN_WAIT_BLOCKS,
    CutQuality,
    CutState,
    CutStatus,
    Outgoing,
    Returning,
    WeakReason,
    offers_cut,
)
from thegreycow.core.cuts.cuts import fee_of as cut_fee_of
from thegreycow.core.cuts.cuts import find as find_cut
from thegreycow.core.cuts.cuts import min_amount as cut_min_amount
from thegreycow.core.cuts.cuts import min_wait as cut_min_wait
from thegreycow.core.cuts.cuts import offer as cut_offer
from thegreycow.core.cuts.cuts import problems as cut_problems
from thegreycow.core.cuts.cuts import returned_from as cut_returned_from
from thegreycow.core.cuts.cuts import sent_in as cut_sent_in
from thegreycow.core.cuts.cuts import service_fee as cut_service_fee
from thegreycow.core.cuts.cuts import status as cut_status
from thegreycow.core.cuts.cuts import statuses as cut_statuses
from thegreycow.core.cuts.cuts import tolerance as cut_tolerance
from thegreycow.core.model.consistency import WalletError, check_wallet
from thegreycow.core.model.detect import (
    ChainInput,
    ChainOutput,
    ChainTx,
    Converted,
    SyncWarning,
    SyncWarningKind,
    coin_id,
    convert,
    founders_of,
    pending_ancestry,
    sync_warning_text,
)
from thegreycow.core.model.domain import (
    ORIGIN_CLASSES,
    REVELATION_NAME,
    Cut,
    CutFee,
    CutKind,
    CutOffer,
    Founder,
    FounderClass,
    Group,
    Incoming,
    Output,
    RoundInfo,
    Settings,
    Tx,
    TxType,
    Wallet,
    is_payee_founder,
    is_revelation_founder,
    payee_founder,
    payjoin_root,
    payjoin_txid,
    revelation_founder,
)
from thegreycow.core.model.edit import (
    Edit,
    EditError,
    add_consolidation,
    add_deposit,
    add_payment,
    add_round,
)
from thegreycow.core.model.genome import Genome, genome, payjoin_merge
from thegreycow.core.model.graph import AncestryGraph, EdgeKind
from thegreycow.core.model.lineage import (
    LineageTree,
    NodeKind,
    TreeEdge,
    TreeNode,
    TreeTx,
    drawing_graph,
    lineage_tree,
    tx_key,
)
from thegreycow.core.presentation.cuttext import (
    family_lines,
    needed_line,
    not_needed_line,
    plan_lines,
    quality_text,
    settings_lines,
    status_lines,
)
from thegreycow.core.presentation.explain import (
    CANDIDATE_STATUS,
    DEFAULT_LANG,
    GROUP_NAMES,
    LANGS,
    VERDICT_NAMES,
    fmt_anonset,
    fmt_number,
    founder_name,
    message,
    rounds_text,
)
from thegreycow.core.presentation.layout import Dummy, Layout, Point, layered
from thegreycow.core.presentation.text import (
    apart_line,
    coin_label,
    eval_waiting_line,
    exclusion_lines,
    genome_lines,
    left_out_line,
    max_lines,
    pocket_detail,
    pocket_lines,
    profile_lines,
    profile_name,
    proposal_lines,
    report_lines,
    suggestion_lines,
    verdict_name,
    waiting_lines,
)
from thegreycow.core.privacy.anonset import OBSERVERS, AnonsetEngine, Observer
from thegreycow.core.privacy.cost import PrivacyCost
from thegreycow.core.privacy.evaluate import (
    Report,
    evaluate_coinjoin,
    evaluate_cut,
    evaluate_spend,
)
from thegreycow.core.privacy.exclusions import (
    WAIT,
    Exclusion,
    ExclusionAdvice,
    exclusions,
    outpoint,
)
from thegreycow.core.privacy.params import (
    BUILTIN_PROFILES,
    CUSTOM_RANGES,
    DEFAULT_GROUPS,
    DEFAULT_PROFILE,
    LINK_BITS,
    MAX_PENALTY_LEVELS,
    MIX_FIELDS,
    PAIR_CROSS_GROUP,
    PAIR_KYC_ID,
    PAIR_SAME_GROUP,
    PAIR_SAME_PROVIDER,
    PAIR_UNK_OR_SAME_CLASS,
    PREFERENCES,
    SENSITIVITY,
    CooldownSeverity,
    MixTreatment,
    Profile,
    SisterTreatment,
    adjust,
    custom_profile,
    matching_builtin,
    mix_field,
    mix_treatment,
    opens_cross_group,
    profile_changes,
    reset,
    sisters_block,
)
from thegreycow.core.privacy.pockets import Apart, Pocket, Pockets, partition, pockets
from thegreycow.core.privacy.suggest import PROVIDERS, Suggestion, providers_in, suggest
from thegreycow.core.privacy.verdict import Verdict
from thegreycow.core.rules import Finding, FindingData, RuleId
from thegreycow.core.select import (
    Proposal,
    Selection,
    SelectionError,
    SpendRequest,
    select_coins,
)
from thegreycow.core.select.fees import (
    DEFAULT_LONG_TERM_FEERATE,
    FeePlan,
    ScriptType,
    descriptor_type,
    fee_for,
    script_type,
    tx_weight,
)
from thegreycow.core.select.maxspend import MaxResult, MaxSpend, max_spend

# Grouped by topic to read as an index of the API, not sorted.
__all__ = [  # noqa: RUF022
    # Domain
    "WalletError",
    "check_wallet",
    "Founder",
    "FounderClass",
    "ORIGIN_CLASSES",
    "REVELATION_NAME",
    "Group",
    "Incoming",
    "Output",
    "RoundInfo",
    "Settings",
    "Tx",
    "TxType",
    "Wallet",
    "payjoin_merge",
    "is_payee_founder",
    "is_revelation_founder",
    "payee_founder",
    "payjoin_root",
    "payjoin_txid",
    "revelation_founder",
    # Assumptions for the simulator (new transactions on a wallet)
    "Edit",
    "EditError",
    "add_consolidation",
    "add_deposit",
    "add_payment",
    "add_round",
    # Profiles
    "BUILTIN_PROFILES",
    "CUSTOM_RANGES",
    "DEFAULT_GROUPS",
    "LINK_BITS",
    "MAX_PENALTY_LEVELS",
    "MIX_FIELDS",
    "PAIR_CROSS_GROUP",
    "PAIR_KYC_ID",
    "PAIR_SAME_GROUP",
    "PAIR_SAME_PROVIDER",
    "PAIR_UNK_OR_SAME_CLASS",
    "SENSITIVITY",
    "CooldownSeverity",
    "MixTreatment",
    "SisterTreatment",
    "DEFAULT_PROFILE",
    "PREFERENCES",
    "Profile",
    "adjust",
    "custom_profile",
    "mix_field",
    "mix_treatment",
    "opens_cross_group",
    "sisters_block",
    "matching_builtin",
    "profile_changes",
    "reset",
    # Lineage and anonymity sets
    "OBSERVERS",
    "AncestryGraph",
    "AnonsetEngine",
    "Observer",
    # Ancestry tree and its drawing (generic layered layout)
    "EdgeKind",
    "LineageTree",
    "NodeKind",
    "TreeEdge",
    "TreeNode",
    "TreeTx",
    "drawing_graph",
    "lineage_tree",
    "tx_key",
    "Dummy",
    "Layout",
    "Point",
    "layered",
    # Evaluation
    "Finding",
    "FindingData",
    "RuleId",
    "PrivacyCost",
    "Report",
    "Verdict",
    "evaluate_coinjoin",
    "evaluate_spend",
    "evaluate_cut",
    # Genome
    "Genome",
    "genome",
    # Coin selection and fees
    "DEFAULT_LONG_TERM_FEERATE",
    "FeePlan",
    "Proposal",
    "ScriptType",
    "Selection",
    "SelectionError",
    "SpendRequest",
    "descriptor_type",
    "select_coins",
    "fee_for",
    "script_type",
    "tx_weight",
    # Most that can be sent in one transaction
    "MaxResult",
    "MaxSpend",
    "max_spend",
    # Exclusions: what not to register in the next coinjoin round
    "Exclusion",
    "ExclusionAdvice",
    "WAIT",
    "exclusions",
    "outpoint",
    # Pockets: which coins can be spent together
    "Apart",
    "Pocket",
    "Pockets",
    "pockets",
    "partition",
    # Roundtrips: the model, their state against the chain and the settings
    "CUT_ID",
    "DEFAULT_AMOUNT_TOLERANCE",
    "DEFAULT_FEES",
    "DEFAULT_MIN_AMOUNT",
    "DEFAULT_MIN_WAIT_BLOCKS",
    "Cut",
    "CutFee",
    "CutKind",
    "CutOffer",
    "cut_offer",
    "offers_cut",
    "CutQuality",
    "CutState",
    "CutStatus",
    "Outgoing",
    "Returning",
    "WeakReason",
    "cut_returned_from",
    "cut_sent_in",
    "cut_problems",
    "cut_status",
    "cut_statuses",
    "cut_fee_of",
    "find_cut",
    "cut_min_amount",
    "cut_min_wait",
    "cut_service_fee",
    "cut_tolerance",
    # Roundtrips: which coins to send to pay without merging groups
    "CutLeg",
    "CutPlan",
    "Family",
    "families",
    "max_with_cut",
    "max_without_cut",
    "offered_max",
    "payment_fee",
    "plan_cut",
    "plan_cuts",
    # Class suggestions for unlabelled deposits (never applied alone)
    "PROVIDERS",
    "Suggestion",
    "providers_in",
    "suggest",
    # Chain conversion and coinjoin detection (pure, fed by the chain reader)
    "ChainInput",
    "ChainOutput",
    "ChainTx",
    "Converted",
    "SyncWarning",
    "SyncWarningKind",
    "sync_warning_text",
    "coin_id",
    "convert",
    "founders_of",
    "pending_ancestry",
    # Explanations and formatting
    "CANDIDATE_STATUS",
    "DEFAULT_LANG",
    "GROUP_NAMES",
    "LANGS",
    "VERDICT_NAMES",
    "fmt_anonset",
    "fmt_number",
    "founder_name",
    "message",
    "rounds_text",
    # Text shared by the clients (thegreycow.core.presentation.text)
    "genome_lines",
    "eval_waiting_line",
    "left_out_line",
    "waiting_lines",
    "max_lines",
    "pocket_lines",
    "profile_lines",
    "profile_name",
    "exclusion_lines",
    "coin_label",
    "pocket_detail",
    "apart_line",
    "proposal_lines",
    "suggestion_lines",
    "report_lines",
    "verdict_name",
    "family_lines",
    "needed_line",
    "not_needed_line",
    "plan_lines",
    "quality_text",
    "settings_lines",
    "status_lines",
]
