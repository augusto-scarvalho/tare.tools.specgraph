"""Residual governance audit over exact targets (SPEC-SPECGRAPH-GOVERNANCE-001).

Verifies zero orphan code symbols and zero orphan schemas in the governed `src/` scope
while preserving `specgraph.yaml` scope/exclusions verbatim and keeping non-code/evaluation
specs explicitly recorded as residual orphan specs (no artificial bindings).
"""
import hashlib
import json
from pathlib import Path

from specgraph.graph import CausalTraceabilityMatrix
from specgraph.hook_context import _assess_context

REPO_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_SPECGRAPH_YAML_LF_SHA256 = "d113615236634b5560aca54415b9c4479db2d5a237add825d6d9084767c5a073"
EXPECTED_RESIDUAL_ORPHAN_SPECS = {
    "SPEC-SPECGRAPH-C8",
    "SPEC-SPECGRAPH-GRAPHIFY-COMPARISON",
    "SPEC-SPECGRAPH-NATIVE-EDIT",
    "SPEC-SPECGRAPH-RESPONSE-CONTRACT",
}


def test_governed_code_and_schemas_have_zero_orphans_while_preserving_scope_and_spec_debt():
    """@verifies SPEC-SPECGRAPH-GOVERNANCE-001 [AC-07]"""
    yaml_bytes = (REPO_ROOT / "specgraph.yaml").read_bytes().replace(b"\r\n", b"\n")
    yaml_sha = hashlib.sha256(yaml_bytes).hexdigest()
    assert yaml_sha == EXPECTED_SPECGRAPH_YAML_LF_SHA256

    matrix = CausalTraceabilityMatrix.build(REPO_ROOT, auto_cache=False)
    report = matrix.drift_check()
    assert report["parse_errors"] == []
    assert report["dangling_references"] == []
    assert report["invalid_criteria"] == []
    assert report["orphan_code"] == []
    assert report["orphan_schemas"] == []
    assert report["stats"]["unverified_specs_count"] == 0
    assert report["stats"]["governed_code_coverage_pct"] == 100.0
    assert {spec["id"] for spec in report["orphan_specs"]} == EXPECTED_RESIDUAL_ORPHAN_SPECS


def test_traceability_mappings_rows_reference_current_source_hashes_and_existing_tests():
    """@verifies SPEC-SPECGRAPH-GOVERNANCE-001 [AC-07]"""
    payload = json.loads((REPO_ROOT / "planning" / "traceability-mappings.json").read_text(encoding="utf-8"))
    assert payload["schema"] == "tare.tools/traceability-mappings/1"
    assert payload["authority"] == "NONE"
    seen = set()
    hash_cache: dict[str, str] = {}
    for row in payload["mappings"]:
        key = (row["target_kind"], row["target_id"], row["source_ref"])
        assert key not in seen, f"duplicate mapping for {key}"
        seen.add(key)
        owner, _, rel_source = row["source_ref"].partition(":")
        assert owner == "tare.tools.specgraph" and rel_source
        if rel_source not in hash_cache:
            hash_cache[rel_source] = hashlib.sha256((REPO_ROOT / rel_source).read_bytes()).hexdigest()
        assert row["source_sha256"] == hash_cache[rel_source], f"stale hash on {key}"
        assert row["test_refs"], f"missing test_refs on {key}"
        for ref in row["test_refs"]:
            assert (REPO_ROOT / ref).is_file(), f"missing test_ref {ref} on {key}"


def test_assess_context_reports_clean_delivery_and_explicit_recovery_reasons():
    """@verifies SPEC-SPECGRAPH-C7 [AC-01, AC-03]"""
    clean_report = {
        "symbols": [
            {
                "id": "src/a.py:fn",
                "references_omitted": 0,
                "references": [{"status": "resolved", "target": "src/b.py:helper"}],
            }
        ],
        "coverage": {"status": "COMPLETE_WITHIN_SCOPE", "current_worktree": "CLEAN"},
    }
    clean = _assess_context(clean_report, [{"symbol_id": "src/a.py:fn"}])
    assert clean["status"] == "STATIC_REFERENCES_DELIVERED"
    assert clean["execution_complete"] is False
    assert clean["reasons"] == []

    degraded_report = {
        "symbols": [
            {
                "id": "src/a.py:fn",
                "references_omitted": 2,
                "references": [{"status": "unresolved", "target": None, "reason": "dynamic"}],
            }
        ],
        "selection_truncated": True,
        "coverage": {"status": "PARTIAL", "current_worktree": "DIRTY_OBSERVED"},
    }
    degraded = _assess_context(
        degraded_report,
        [{"symbol_id": "src/a.py:fn"}, {"symbol_id": "src/a.py:missing"}],
    )
    assert degraded["status"] == "RECOVERY_REQUIRED"
    codes = {row["code"] for row in degraded["reasons"]}
    assert {
        "REFERENCES_NOT_DELIVERED",
        "UNRESOLVED_REFERENCE",
        "SYMBOL_NOT_DELIVERED",
        "CONTEXT_OMITTED",
        "SNAPSHOT_COVERAGE_PARTIAL",
        "DIRTY_OBSERVED",
    } <= codes
