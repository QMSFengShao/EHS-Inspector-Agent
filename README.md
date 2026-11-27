# EHS Inspector Agent

**Industrial safety inspection evidence → reviewable risk candidates → professional reports.**

[中文说明](README.zh-CN.md) · [Architecture](docs/ARCHITECTURE.md) · [Limitations and test scope](docs/PUBLIC_SOURCE_SCOPE.md)

A domain-specific AI prototype motivated by inspection practice. Open-ended visual
analysis can miss required inspection items. This project separates scene
recognition, open-ended hazard discovery, checklist-guided analysis, reference
retrieval, deterministic prechecks and human review. It is not a substitute
for qualified professional judgment.

```mermaid
flowchart LR
    A[Evidence] --> S[Scene]
    S --> O[Open candidates]
    S --> G[Checklist-guided review]
    R[Reference retrieval] --> G
    O --> H[Human review]
    G --> H
    P[Selected deterministic prechecks] --> H
    H --> D[Web draft / CLI DOCX write-back]
```

## Read the implementation

| Component | Source |
| --- | --- |
| Staged Web analysis, model adapter, partial failures | [inference.py](demo_server/inference.py), [app.py](demo_server/app.py), [upstream_retry.py](demo_server/upstream_retry.py) |
| Checklist selection and constrained outputs | [checklist.py](ehs_harness/checklist.py), [agent.py](ehs_harness/agent.py) |
| Citation binding and legal assertion filtering | [rag_citations.py](demo_server/rag_citations.py), [legal_corpus.py](demo_server/legal_corpus.py), [law_rag.py](demo_server/law_rag.py) |
| Selected engineering rules | [inspection_hard_rules.py](ehs_harness/inspection_hard_rules.py), [engineering_precheck.py](demo_server/engineering_precheck.py), [equipment_screen.py](demo_server/equipment_screen.py) |
| Evidence, review and original-document write-back (CLI) | [core.py](ehs_harness/core.py), [cli.py](ehs_harness/cli.py) |
| Browser evidence store and report generation | [app.js](demo_server/static/app.js), [offline_store.js](demo_server/static/offline_store.js), [offline_zip.js](demo_server/static/offline_zip.js) |
| Reproducible regression tests | [guardrail tests](tests/test_audit_repair_r20.py), [DOCX tests](tests/test_harness.py), [agent tests](tests/test_agent_v02.py) |

## Quickstart

Python 3.13 on Windows was used for the public-source verification. Use a fresh
virtual environment. No model API key is needed for the tests.

```sh
python -m venv .venv
# Activate the environment for your OS, then:
python -m pip install -r requirements-test.txt
python -m pytest -q
```

Tests generate synthetic DOCX fixtures and use deterministic/mock model responses
and local HTTP endpoints. The public test configuration isolates private local
state and rejects non-loopback socket connections. See the test source for
assertions about citation bounds, review gates, unchanged source hashes and
preserved OOXML parts.

Launch the Web interface with `python run_demo.py --host 127.0.0.1 --port 8765`.
Open http://127.0.0.1:8765. Model calls require an explicitly configured provider
and consent. The source release includes three synthetic example images, not a
live model or private legal database. Use `python -m ehs_harness --help` for the
separate CLI document workflow. Web-generated drafts and CLI write-back are
distinct paths.

## Scope and contribution

I defined the domain problem, product workflow and acceptance criteria, directed
AI coding agents, and participated in iterative testing and review. AI coding
agents implemented substantial portions of the software and engineering audits.

This is a sanitized source snapshot of the real v0.5.1 r20 project, not a rewritten
portfolio mockup. The published tests do not establish field detection accuracy,
legal applicability, or fitness for unsupervised use. Review-to-evidence version
binding and heterogeneous DOCX table mapping remain known limitations. Private
inspection records, operator credentials, local legal indexes, unpublished
training material and internal audit artifacts are excluded.

Source is published for engineering review; no additional open-source license
is granted by this release.

**Author:** Lingfeng Zhao
