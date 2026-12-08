# Changelog

Notable changes to `tare.tools.specgraph` are recorded here, newest first.

## Unreleased

- Accept and verify Kernel's end-of-file `final_newline` read-envelope boolean in `tests/test_x2_native_context.py` when present (preserving compatibility with both older pinned Kernel revisions and newer `MediatedTools.read` envelopes).
- Add minimal read-only `RCN-03` projection `project_recon_observation()` (`src/specgraph/recon_evidence.py`, exported lazily from `src/specgraph/__init__.py`, tested in `tests/test_recon_evidence.py`): validate `tare.tools/investigative-closure/1` reports (including `closure_sha256`, original immutability, bounded grounded `evidence_ref` spans/artifacts, and fail-closed `UNSUPPORTED`/`TIMEOUT`/unknowns vetoes) and project them into bounded `tare.tools/recon-observation/1` context packs (`authority="NONE"`, `relation="RECON_ARTIFACT_REF"`, `coverage={"status":"NOT_OBSERVED"}`, `supports_success=False`) while strictly isolating hypotheses (`verified=False`, never promoted to fact or `EXECUTED_COVERAGE`).
- Normalize `specgraph.yaml` line endings to LF before hashing in `tests/test_governance_residual_audit.py` so the scope-immutability check matches consistently across Windows CRLF and Linux LF checkouts.
- Resolve the 9 remaining governed orphan code symbols in `planning/traceability-mappings.json` (`SPECGRAPH-FOLLOWUP-GOVERNANCE-20260908`, `SPEC-SPECGRAPH-GOVERNANCE-001` `AC-07`), bringing governed code coverage to 100.0% (0 orphan code symbols, 0 orphan schemas, 0 unverified specs) while keeping `specgraph.yaml` unchanged and preserving the 4 non-code/evaluation specs as explicit residual debt (`planning/traceability-mappings.json`, `tests/test_context_delta.py`, `tests/test_governance_residual_audit.py`).
- Remove retired `tools/pilot_http.py` (which imported removed `compute_plane.{http_transport,agent_session,http_runtime}` modules), fail closed explicitly if an `http-*` pilot host is requested in `tools/qualify_context_pilot.py`, and remove the dead conditional filter in `src/specgraph/cache.py` `ImportFrom` staleness extraction.
- The pre-push hook now checks unpublished commits' author and committer emails via `tools/push_preflight.py`, refusing any non-GitHub-noreply address before pushing branches or tags (and cleanly ignoring an empty line forwarded by a hook wrapper).
- CI runs on GitHub-hosted Linux and Windows runners (`Tests (linux)`, `Tests (windows)`) with the README's full-suite commands: the kernel and runtime install from their public repositories at the pinned commits, Rust comes from the runner image with a build cache, and the deploy-key clones and the hand-installed MinGW and rustup are gone. The repository variables `CI_RUNNER_LINUX` and `CI_RUNNER_WINDOWS` move it to your own runners, and pull requests from forks then skip it.
- The source-identity pilot test expects the pinned kernel's `read` line format, `N|text` (`1|# source`).
- CI pins the agent runtime and the kernel at the first commits of their public repositories; the commits it pinned before are not published.
- First public release. The repository starts from a single commit; earlier history is not published. It contains
  SpecGraph as the README describes it: the indexer of a repository's code, specifications, ADRs and declared test
  links into a local SQLite graph, its CLI, Python SDK and read-only MCP server, the documentation and the test suite.
