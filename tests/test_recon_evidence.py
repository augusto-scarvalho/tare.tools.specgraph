"""Tests for read-only RCN-03 projection of OS investigative closure reports into SpecGraph observations."""
from __future__ import annotations

import hashlib
import json

import pytest

import specgraph
from specgraph.recon_evidence import project_recon_observation


def _canonical(value: dict) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _sealed_report(**overrides) -> dict:
    orig_sha = "a" * 64
    q_sha = "b" * 64
    base = {
        "schema": "tare.tools/investigative-closure/1",
        "closed_at": "2026-12-05T00:00:00+00:00",
        "profile": "offline-binary-recon-structural-v1",
        "objective": "Inspect release executable headers",
        "status": "COMPLETE",
        "authority_granted": False,
        "effects_authorized": False,
        "landing_performed": False,
        "model_self_attestation_forbidden": True,
        "originals_verified_unchanged": True,
        "originals": [
            {
                "artifact_id": "orig-01",
                "name": "app.exe",
                "path": "/tmp/in/app.exe",
                "sha256": orig_sha,
                "size_bytes": 4096,
                "immutable_original": True,
            },
        ],
        "observations": [
            {
                "kind": "inventory",
                "artifact_id": "orig-01",
                "sha256": orig_sha,
                "observed_bytes_only": True,
                "tool_name": "tare.offline_recon",
                "tool_version": "1.0",
                "summary": "PE32+ x86_64 (sections=3, imports=1)",
                "evidence_ref": {"file_offset": 128, "byte_len": 64},
            },
            {
                "kind": "sections",
                "artifact_id": "orig-01",
                "sha256": orig_sha,
                "observed_bytes_only": True,
                "tool_name": "tare.offline_recon",
                "tool_version": "1.0",
                "summary": "3 sections: .text, .rdata, .idata",
                "evidence_ref": {"query_artifact": "queries/sections.json", "section_count": 3},
            },
        ],
        "hypotheses": [],
        "unknowns": [],
        "limitations": ["Structural offline container inspection only."],
        "next_actions": ["Review dossier.md."],
        "unsupported_reason": None,
        "timeout": False,
        "transitive_effects": [],
        "artifact_refs": [
            {
                "id": "query-sections",
                "kind": "typed_query_result",
                "path": "/tmp/custody/queries/sections.json",
                "sha256": q_sha,
            },
        ],
        "hard_vetoes": [],
    }
    base.update(overrides)
    if "closure_sha256" not in overrides:
        base["closure_sha256"] = hashlib.sha256(_canonical(base)).hexdigest()
    return base


def test_project_valid_recon_closure_preserves_advisory_invariants_and_bounds():
    """@verifies SPEC-SPECGRAPH-C5:AC-03
    @verifies SPEC-SPECGRAPH-C5:AC-04
    @verifies SPEC-SPECGRAPH-C5:AC-05
    """
    report = _sealed_report(
        hypotheses=[
            {
                "claim": "Likely built with MSVC",
                "basis": "VCRUNTIME140.dll import",
                "epistemic_status": "HYPOTHESIS",
                "verified": False,
            },
        ],
    )
    projected = specgraph.project_recon_observation(report, expected_closure_sha256=report["closure_sha256"])
    assert projected["schema"] == "tare.tools/recon-observation/1"
    assert projected["status"] == "PROJECTED"
    assert projected["closure_status"] == "COMPLETE"
    assert projected["authority"] == "NONE"
    assert projected["relation"] == "RECON_ARTIFACT_REF"
    assert projected["supports_success"] is False
    assert projected["evidence_grade"] is None
    assert projected["coverage"] == {"status": "NOT_OBSERVED"}
    assert projected["hypotheses_promoted_to_fact"] is False
    assert projected["originals_verified_unchanged"] is True
    assert len(projected["observations"]) == 2
    # Derived query_artifact observation carries explicit artifact_ref_id + artifact_sha256 join.
    sec_ref = projected["observations"][1]["evidence_ref"]
    assert sec_ref["artifact_ref_id"] == "query-sections"
    assert sec_ref["artifact_sha256"] == "b" * 64
    assert len(projected["hypotheses"]) == 1
    assert projected["hypotheses"][0]["epistemic_status"] == "HYPOTHESIS"
    assert projected["hypotheses"][0]["verified"] is False
    assert "HYPOTHESES_ISOLATED_UNVERIFIED" in projected["reason_codes"]

    # JSON bytes ingestion produces identical projection.
    from_bytes = project_recon_observation(json.dumps(report).encode("utf-8"))
    assert from_bytes == projected

    # Strict byte budget enforcement preserves all recon safety invariants on BUDGET_EXCEEDED.
    tight = project_recon_observation(report, max_bytes=1024)
    assert tight["status"] == "BUDGET_EXCEEDED"
    assert tight["authority"] == "NONE"
    assert tight["relation"] == "RECON_ARTIFACT_REF"
    assert tight["supports_success"] is False
    assert tight["coverage"] == {"status": "NOT_OBSERVED"}
    assert tight["hypotheses_promoted_to_fact"] is False
    assert tight["closure_sha256"] == report["closure_sha256"]
    encoded = (json.dumps(tight, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    assert len(encoded) <= 1024


def test_project_partial_and_unsupported_closures_preserve_honest_status():
    partial = _sealed_report(status="PARTIAL", unknowns=["Binary is stripped; symbols empty."])
    proj_p = project_recon_observation(partial)
    assert proj_p["status"] == "PROJECTED"
    assert proj_p["closure_status"] == "PARTIAL"
    assert "RECON_PARTIAL_UNKNOWNS_PRESENT" in proj_p["reason_codes"]

    unsup = _sealed_report(
        status="UNSUPPORTED",
        observations=[],
        unsupported_reason="Unsupported container format (Mach-O).",
        unknowns=["Unsupported container format (Mach-O)."],
    )
    proj_u = project_recon_observation(unsup)
    assert proj_u["status"] == "UNSUPPORTED"
    assert proj_u["supports_success"] is False
    assert "RECON_TARGET_UNSUPPORTED" in proj_u["reason_codes"]


@pytest.mark.parametrize(
    "overrides,expected_code",
    [
        ({"authority_granted": True}, "RECON_INVARIANT_VIOLATION"),
        ({"landing_performed": True}, "RECON_INVARIANT_VIOLATION"),
        ({"timeout": True}, "HARD_VETO_UNSUPPORTED_AS_COMPLETE"),
        ({"unsupported_reason": "Mach-O"}, "HARD_VETO_UNSUPPORTED_AS_COMPLETE"),
        ({"unknowns": ["Stripped symbols"]}, "HARD_VETO_UNKNOWNS_WITH_COMPLETE"),
        ({"originals_verified_unchanged": False}, "ORIGIN_MUTATED"),
        (
            {
                "hypotheses": [
                    {"claim": "UPX", "epistemic_status": "EXECUTED_COVERAGE", "verified": True},
                ],
            },
            "HARD_VETO_HYPOTHESIS_AS_FACT",
        ),
        (
            {
                "observations": [
                    {
                        "kind": "inventory",
                        "artifact_id": "orig-01",
                        "sha256": "a" * 64,
                        "observed_bytes_only": True,
                        "tool_name": "tare.offline_recon",
                        "summary": "Out of bounds",
                        "evidence_ref": {"file_offset": 4090, "byte_len": 32},
                    },
                ],
            },
            "HARD_VETO_UNKNOWN_BYTES_AS_OBSERVED",
        ),
        (
            {
                "observations": [
                    {
                        "kind": "sections",
                        "artifact_id": "orig-01",
                        "sha256": "a" * 64,
                        "observed_bytes_only": True,
                        "tool_name": "tare.offline_recon",
                        "summary": "Missing derived artifact",
                        "evidence_ref": {"query_artifact": "queries/does_not_exist.json"},
                    },
                ],
            },
            "HARD_VETO_UNGROUNDED_OBSERVATION",
        ),
    ],
)
def test_project_recon_rejects_hard_veto_violations(overrides, expected_code):
    bad = _sealed_report(**overrides)
    proj = project_recon_observation(bad)
    assert proj["status"] == "INVALID"
    assert proj["supports_success"] is False
    assert proj["reason_codes"] == [expected_code]


def test_project_recon_rejects_missing_or_tampered_closure_sha256_and_traversal():
    rep = _sealed_report()
    rep["objective"] = "Tampered objective after sealing"
    proj = project_recon_observation(rep)
    assert proj["status"] == "INVALID"
    assert proj["reason_codes"] == ["CLOSURE_HASH_MISMATCH"]

    # Stripping closure_sha256 must fail closed rather than skipping tamper verification.
    stripped = _sealed_report()
    stripped.pop("closure_sha256")
    proj_missing = project_recon_observation(stripped)
    assert proj_missing["status"] == "INVALID"
    assert proj_missing["reason_codes"] == ["CLOSURE_HASH_MISSING_OR_INVALID"]

    # Path traversal in query_artifact must be rejected fail-closed.
    trav = _sealed_report(
        observations=[
            {
                "kind": "sections",
                "artifact_id": "orig-01",
                "sha256": "a" * 64,
                "observed_bytes_only": True,
                "tool_name": "tare.offline_recon",
                "summary": "Traversal attempt",
                "evidence_ref": {"query_artifact": "../sections.json"},
            },
        ],
    )
    proj_trav = project_recon_observation(trav)
    assert proj_trav["status"] == "INVALID"
    assert proj_trav["reason_codes"] == ["HARD_VETO_UNGROUNDED_OBSERVATION"]
