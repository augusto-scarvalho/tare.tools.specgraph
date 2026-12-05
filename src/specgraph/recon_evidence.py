"""Read-only projection of OS investigative closure reports (`RCN-03`), without universal RE state.

Projects a verified `tare.tools/investigative-closure/1` report (such as an offline structural
binary recon dossier) into a bounded, provenance-preserving SpecGraph observation and context
pack (`tare.tools/recon-observation/1`).

Invariants enforced fail-closed:
- `authority = "NONE"`, `supports_success = False`, `evidence_grade = None`.
- `coverage = {"status": "NOT_OBSERVED"}`, `relation = "RECON_ARTIFACT_REF"` (never
  `EXECUTED_COVERAGE`).
- Hypotheses are never promoted to `OBSERVED_FACT` or `EXECUTED_COVERAGE`; any report claiming
  `verified=True` or `epistemic_status != "HYPOTHESIS"` on a hypothesis is rejected as `INVALID`.
- `UNSUPPORTED`, `TIMEOUT`, or open `unknowns` paired with `COMPLETE`, or any ungrounded /
  out-of-bounds observation, is rejected as `INVALID`.
- When `closure_sha256` is present, its digest is recomputed against the canonical payload
  (excluding `closure_sha256` and `report_path`) and any tamper is rejected as `INVALID`.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from .federation import _fit

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_VALID_STATUSES = {"COMPLETE", "PARTIAL", "UNSUPPORTED", "FAILED", "INCONCLUSIVE"}
MAX_RECON_REPORT_BYTES = 262_144  # 256 KiB bound for offline report ingestion


def project_recon_observation(
    report: dict[str, Any] | bytes | str,
    *,
    max_bytes: int = 8192,
    expected_closure_sha256: str | None = None,
) -> dict[str, Any]:
    """Validate and project a `tare.tools/investigative-closure/1` report as a bounded read-only observation.

    @spec SPEC-SPECGRAPH-C5
    """
    result: dict[str, Any] = {
        "schema": "tare.tools/recon-observation/1",
        "authority": "NONE",
        "relation": "RECON_ARTIFACT_REF",
        "status": "INVALID",
        "supports_success": False,
        "evidence_grade": None,
        "coverage": {"status": "NOT_OBSERVED"},
        "hypotheses_promoted_to_fact": False,
        "reason_codes": [],
    }
    try:
        reject_non_finite = lambda _tok: (_ for _ in ()).throw(ValueError("NON_FINITE_NUMBER"))

        if isinstance(report, (bytes, bytearray)):
            if not report or len(report) > MAX_RECON_REPORT_BYTES:
                raise ValueError("RECON_REPORT_UNAVAILABLE_OR_TOO_LARGE")
            payload = json.loads(report.decode("utf-8"), parse_constant=reject_non_finite)
        elif isinstance(report, str):
            raw = report.encode("utf-8")
            if not raw or len(raw) > MAX_RECON_REPORT_BYTES:
                raise ValueError("RECON_REPORT_UNAVAILABLE_OR_TOO_LARGE")
            payload = json.loads(report, parse_constant=reject_non_finite)
        elif isinstance(report, dict):
            raw = json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
            if len(raw) > MAX_RECON_REPORT_BYTES:
                raise ValueError("RECON_REPORT_UNAVAILABLE_OR_TOO_LARGE")
            payload = report
        else:
            raise ValueError("RECON_REPORT_TYPE_INVALID")

        if not isinstance(payload, dict) or payload.get("schema") != "tare.tools/investigative-closure/1":
            raise ValueError("RECON_CLOSURE_SCHEMA_INVALID")

        for flag, expected in (
            ("authority_granted", False),
            ("effects_authorized", False),
            ("landing_performed", False),
            ("model_self_attestation_forbidden", True),
        ):
            if payload.get(flag) is not expected:
                raise ValueError("RECON_INVARIANT_VIOLATION")

        closure_status = payload.get("status")
        if closure_status not in _VALID_STATUSES:
            raise ValueError("RECON_STATUS_INVALID")

        # Require and verify closure_sha256 unconditionally so stripped hashes cannot bypass tamper checks.
        declared_sha = payload.get("closure_sha256")
        if not isinstance(declared_sha, str) or not _SHA256_RE.fullmatch(declared_sha):
            raise ValueError("CLOSURE_HASH_MISSING_OR_INVALID")
        if expected_closure_sha256 is not None:
            if not isinstance(expected_closure_sha256, str) or not _SHA256_RE.fullmatch(expected_closure_sha256):
                raise ValueError("EXPECTED_CLOSURE_HASH_INVALID")
            if declared_sha != expected_closure_sha256:
                raise ValueError("CLOSURE_HASH_MISMATCH")
        canonical_claim = {k: v for k, v in payload.items() if k not in ("closure_sha256", "report_path")}
        canonical_bytes = json.dumps(
            canonical_claim, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
        computed_sha = hashlib.sha256(canonical_bytes).hexdigest()
        if computed_sha != declared_sha:
            raise ValueError("CLOSURE_HASH_MISMATCH")

        unknowns = payload.get("unknowns")
        if unknowns is None:
            unknowns = []
        if not isinstance(unknowns, list) or any(not isinstance(u, str) for u in unknowns):
            raise ValueError("RECON_UNKNOWNS_INVALID")

        if closure_status == "COMPLETE" and (payload.get("timeout") is True or payload.get("unsupported_reason")):
            raise ValueError("HARD_VETO_UNSUPPORTED_AS_COMPLETE")
        if closure_status == "COMPLETE" and len(unknowns) > 0:
            raise ValueError("HARD_VETO_UNKNOWNS_WITH_COMPLETE")

        originals = payload.get("originals")
        if not isinstance(originals, list) or not originals or len(originals) > 64:
            raise ValueError("RECON_ORIGINALS_INVALID")
        orig_by_id: dict[str, dict[str, Any]] = {}
        projected_originals: list[dict[str, Any]] = []
        for orig in originals:
            if not isinstance(orig, dict):
                raise ValueError("RECON_ORIGINAL_RECORD_INVALID")
            aid = orig.get("artifact_id")
            name = orig.get("name")
            sha = orig.get("sha256")
            size_b = orig.get("size_bytes")
            if not isinstance(sha, str) or not _SHA256_RE.fullmatch(sha):
                raise ValueError("RECON_ORIGINAL_HASH_INVALID")
            if not isinstance(aid, str) or not aid or len(aid) > 64 or aid in orig_by_id:
                raise ValueError("RECON_ORIGINAL_ID_INVALID")
            if not isinstance(name, str) or not name or len(name) > 256:
                raise ValueError("RECON_ORIGINAL_NAME_INVALID")
            if type(size_b) is not int or size_b < 0:
                raise ValueError("RECON_ORIGINAL_SIZE_INVALID")
            orig_by_id[aid] = {"artifact_id": aid, "name": name, "sha256": sha, "size_bytes": size_b}
            projected_originals.append(orig_by_id[aid])

        unchanged = payload.get("originals_verified_unchanged")
        if unchanged is not True and closure_status != "FAILED":
            raise ValueError("ORIGIN_MUTATED")

        raw_refs = payload.get("artifact_refs") or []
        if not isinstance(raw_refs, list) or len(raw_refs) > 64:
            raise ValueError("RECON_ARTIFACT_REFS_INVALID")
        projected_refs: list[dict[str, str]] = []
        registered_refs_by_path: list[tuple[str, str, str]] = []
        for aref in raw_refs:
            if not isinstance(aref, dict):
                raise ValueError("ARTIFACT_REF_INVALID")
            rid, rkind, rpath, rsha = aref.get("id"), aref.get("kind"), aref.get("path"), aref.get("sha256")
            if not isinstance(rsha, str) or not _SHA256_RE.fullmatch(rsha):
                raise ValueError("ARTIFACT_REF_HASH_INVALID")
            if not isinstance(rid, str) or not rid or len(rid) > 128:
                raise ValueError("ARTIFACT_REF_ID_INVALID")
            if not isinstance(rkind, str) or not rkind or len(rkind) > 128:
                raise ValueError("ARTIFACT_REF_KIND_INVALID")
            if not isinstance(rpath, str) or not rpath or len(rpath) > 1024:
                raise ValueError("ARTIFACT_REF_PATH_INVALID")
            norm_path = rpath.replace("\\", "/")
            registered_refs_by_path.append((norm_path, rid, rsha))
            projected_refs.append({"id": rid, "kind": rkind, "sha256": rsha})

        # Validate observations strictly against registered originals and derived artifacts.
        raw_obs = payload.get("observations") or []
        if not isinstance(raw_obs, list) or len(raw_obs) > 128:
            raise ValueError("RECON_OBSERVATIONS_INVALID")
        projected_obs: list[dict[str, Any]] = []
        for obs in raw_obs:
            if not isinstance(obs, dict):
                raise ValueError("HARD_VETO_UNGROUNDED_OBSERVATION")
            aid = obs.get("artifact_id")
            orig = orig_by_id.get(str(aid or ""))
            if orig is None or obs.get("sha256") != orig["sha256"] or obs.get("observed_bytes_only") is not True:
                raise ValueError("HARD_VETO_UNGROUNDED_OBSERVATION")
            tool_name = obs.get("tool_name")
            ref = obs.get("evidence_ref")
            if not isinstance(tool_name, str) or not tool_name or not isinstance(ref, dict) or not ref or len(ref) > 16:
                raise ValueError("HARD_VETO_UNGROUNDED_OBSERVATION")
            has_span = "file_offset" in ref or "byte_len" in ref
            has_query = "query_artifact" in ref
            if not has_span and not has_query:
                raise ValueError("HARD_VETO_UNGROUNDED_OBSERVATION")
            if has_span:
                if "file_offset" not in ref or "byte_len" not in ref:
                    raise ValueError("HARD_VETO_UNKNOWN_BYTES_AS_OBSERVED")
                off, blen = ref["file_offset"], ref["byte_len"]
                if type(off) is not int or type(blen) is not int or off < 0 or blen < 0 or off + blen > orig["size_bytes"]:
                    raise ValueError("HARD_VETO_UNKNOWN_BYTES_AS_OBSERVED")
            matched_artifact: tuple[str, str] | None = None
            if has_query:
                qa = ref.get("query_artifact")
                if not isinstance(qa, str) or not qa or "\\" in qa or qa.startswith("/"):
                    raise ValueError("HARD_VETO_UNGROUNDED_OBSERVATION")
                qa_parts = [part for part in qa.split("/") if part]
                if not qa_parts or any(part in (".", "..") for part in qa_parts):
                    raise ValueError("HARD_VETO_UNGROUNDED_OBSERVATION")
                qa_norm = "/".join(qa_parts)
                for ap, rid, rsha in registered_refs_by_path:
                    if ap == qa_norm or ap.endswith("/" + qa_norm):
                        matched_artifact = (rid, rsha)
                        break
                if matched_artifact is None:
                    raise ValueError("HARD_VETO_UNGROUNDED_OBSERVATION")
            bounded_ref: dict[str, Any] = {}
            for rk, rv in ref.items():
                if isinstance(rk, str) and len(rk) <= 64 and (rv is None or isinstance(rv, (bool, int, float, str))):
                    bounded_ref[rk] = rv[:256] if isinstance(rv, str) else rv
            if matched_artifact is not None:
                bounded_ref["artifact_ref_id"] = matched_artifact[0]
                bounded_ref["artifact_sha256"] = matched_artifact[1]
            kind_txt = " ".join(str(obs.get("kind") or "observation").split())[:64]
            sum_raw = " ".join(str(obs.get("summary") or "").split())
            sum_txt = sum_raw[:180] + ("..." if len(sum_raw) > 180 else "")
            projected_obs.append({
                "kind": kind_txt,
                "artifact_id": orig["artifact_id"],
                "sha256": orig["sha256"],
                "tool_name": " ".join(tool_name.split())[:64],
                "summary": sum_txt,
                "evidence_ref": bounded_ref,
            })

        # Hypotheses: strictly separated, never verified, never promoted.
        raw_hyps = payload.get("hypotheses") or []
        if not isinstance(raw_hyps, list) or len(raw_hyps) > 64:
            raise ValueError("RECON_HYPOTHESES_INVALID")
        projected_hyps: list[dict[str, Any]] = []
        for hyp in raw_hyps:
            if not isinstance(hyp, dict):
                raise ValueError("HARD_VETO_HYPOTHESIS_AS_FACT")
            if hyp.get("epistemic_status") != "HYPOTHESIS" or hyp.get("verified") is not False:
                raise ValueError("HARD_VETO_HYPOTHESIS_AS_FACT")
            claim_raw = " ".join(str(hyp.get("claim") or "").split())
            basis_raw = " ".join(str(hyp.get("basis") or "").split())
            projected_hyps.append({
                "epistemic_status": "HYPOTHESIS",
                "verified": False,
                "claim": claim_raw[:180] + ("..." if len(claim_raw) > 180 else ""),
                "basis": basis_raw[:120] + ("..." if len(basis_raw) > 120 else ""),
            })

        limitations = payload.get("limitations") or []
        if not isinstance(limitations, list) or any(not isinstance(x, str) for x in limitations):
            raise ValueError("RECON_LIMITATIONS_INVALID")

        profile = " ".join(str(payload.get("profile") or "offline-recon").split())[:128]
        reason_codes = ["RECON_ARTIFACT_PROJECTION_ADVISORY_ONLY"]
        if closure_status == "PARTIAL":
            reason_codes.append("RECON_PARTIAL_UNKNOWNS_PRESENT")
        elif closure_status == "UNSUPPORTED":
            reason_codes.append("RECON_TARGET_UNSUPPORTED")
        elif closure_status == "FAILED":
            reason_codes.append("RECON_CLOSURE_FAILED")
        elif closure_status == "INCONCLUSIVE":
            reason_codes.append("RECON_CLOSURE_INCONCLUSIVE")
        if projected_hyps:
            reason_codes.append("HYPOTHESES_ISOLATED_UNVERIFIED")

        result.update(
            status="PROJECTED" if closure_status in ("COMPLETE", "PARTIAL") else closure_status,
            closure_status=closure_status,
            profile=profile,
            closure_sha256=computed_sha,
            originals_verified_unchanged=bool(unchanged),
            originals=projected_originals,
            artifact_refs=projected_refs,
            observations=projected_obs,
            hypotheses=projected_hyps,
            unknowns=[(" ".join(u.split()))[:180] for u in unknowns[:16]],
            limitations=[(" ".join(x.split()))[:180] for x in limitations[:8]],
            reason_codes=reason_codes,
        )
    except (ValueError, TypeError, KeyError, UnicodeError, json.JSONDecodeError) as exc:
        result["reason_codes"] = [str(exc) if isinstance(exc, ValueError) and len(str(exc)) < 80 else "RECON_REPORT_INVALID"]
    fitted = _fit(result, max_bytes)
    if fitted.get("status") == "BUDGET_EXCEEDED":
        return {
            "schema": "tare.tools/recon-observation/1",
            "authority": "NONE",
            "relation": "RECON_ARTIFACT_REF",
            "status": "BUDGET_EXCEEDED",
            "supports_success": False,
            "evidence_grade": None,
            "coverage": {"status": "NOT_OBSERVED"},
            "hypotheses_promoted_to_fact": False,
            "closure_sha256": result.get("closure_sha256"),
            "truncated": True,
            "reason_codes": ["RECON_PROJECTION_BUDGET_EXCEEDED"],
        }
    return fitted
