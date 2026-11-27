# EHS Inspector Agent

**From industrial inspection evidence to reviewable findings and structured professional reports.**

[中文说明](README.zh-CN.md) · [Product walkthrough](https://drive.google.com/file/d/1H5dWln2nD0Caji--cDoEHiUBnnIOZEYX/view) · [Standalone portfolio demo](https://drive.google.com/file/d/1RSUhDH3H2mGsPP3do8P7rzF2AdvYlkFm/view)

## Overview

EHS Inspector Agent is an independently developed, domain-specific AI prototype for environmental, health and safety inspection. It combines visual evidence, professional checklists, regulatory retrieval, selected deterministic engineering rules, human review, and DOCX reporting.

The project began with a simple question: could a safety practitioner photograph a site and use AI to identify hazards? Working with actual inspection documents revealed a larger problem. Images alone cannot establish every equipment parameter, applicable rule, or inspection conclusion. The practitioner needs a traceable relationship between evidence, model suggestions, applicable requirements and reviewed findings.

The design treats AI analysis as one step in a professional workflow, rather than the final authority.

## Workflow

```mermaid
flowchart TD
    A["Site photographs / existing inspection DOCX"] --> B["Evidence and inspection items"]
    B --> C["Scene understanding"]
    C --> D["Open-ended hazard identification"]
    D --> E["Checklist-guided analysis"]
    R["Regulatory retrieval / citation checks"] --> E
    E --> F["Risk candidates and supporting evidence"]
    P["Selected deterministic rules / engineering calculations"] --> F
    F --> H["Human review and correction"]
    H --> W["Reviewed original-document write-back (CLI)"]
    F --> G["Professional draft generation (Web)"]
    W --> O["DOCX artifact inspection"]
    G --> O
```

*Conceptual workflow across prototype components. Web draft generation and reviewed original-document write-back are distinct paths.*

| Component | Responsibility |
| --- | --- |
| Evidence intake | Extract inspection items and embedded photographs; associate findings with source material. |
| Multi-stage analysis | Scene → open → guided analysis makes professional checklist priorities explicit. |
| Regulatory references | Retrieve relevant passages and check citation identifiers; distinguish retrieval from applicability. |
| Engineering rules | Apply selected deterministic checks and calculations using defined inputs. |
| Human review | Inspect, correct and confirm candidates while preserving human-entered text. |
| Document processing | Generate professional drafts or write reviewed findings into supported original DOCX structures. |

## Engineering decisions

### 1. Guide the model with the inspection checklist

A single open-ended visual analysis can overlook inspection items. Searching regulations only for hazards already identified cannot reliably recover something the model never considered. I specified a staged workflow that revisits the evidence using professional inspection items. This increases calls and latency but makes inspection priorities explicit.

### 2. Separate retrieval, rules and judgment

Finding a regulation is not the same as deciding whether it applies. Industry, equipment, date, process and measurements can change the answer. The design uses retrieval for references, deterministic code for selected calculations, and model reasoning for interpretation and missing-information prompts. A future standard can be referenced for a specified purpose without presenting it as currently mandatory.

### 3. Preserve evidence and existing documents

An actual inspection document motivated the original-document workflow. Rather than replacing the existing form with a generic report, the application associates inspection items, evidence and review decisions and writes results into intended cells. Document integrity is part of acceptance, not just HTTP success.

## Engineering validation

**27 November 2026 · v0.5.1 / r20 · Focused independent review**

Tests used isolated execution, synthetic inspection documents, deterministic model responses, actual local HTTP calls and generated DOCX files. Results apply to the tested paths.

| Engineering challenge | Validation | Observed result |
| --- | --- | --- |
| Unsupported legal assertions | Replay identical English and Chinese synthetic responses through archived pre-r20 and current inference modules with RAG disabled. | Two assertion cases changed from failing to passing. Two cautious controls remained intact. |
| Reviewed DOCX write-back | Perform named review and export a seven-column fixture; inspect the actual document and package. | Correct conclusion cell; photograph and remarks retained; source hash unchanged; 17 supporting OOXML parts byte-identical. |
| Evidence and review | Exercise missing review information, changed source files and repeated analysis. | Tested unreviewed export, unnamed review and changed source document rejected; human text retained during rerun. |
| Rule and reference constraints | Exercise selected citation, date, applicability and numeric-rule contracts. | Verified working constraints and identified concrete follow-up gaps. |

The review also reproduced failures involving heterogeneous table layouts and earlier approvals after evidence or candidate changes. These are explicit repair and regression targets. A successful export is not sufficient: the artifact must match the intended business record.

## Technology

- **Application:** Python, FastAPI, browser interface and CLI inspection workflow
- **AI:** visual-language model APIs, explicit staged orchestration, structured candidates and RAG
- **Domain logic:** inspection checklists, selected hard rules, equipment screening and engineering prechecks
- **Documents:** DOCX/OOXML extraction, embedded media relationships, review records and table write-back
- **Engineering:** AI coding agents, specifications, isolated regression tests, artifact inspection and SHA-256 verification

SafeNote is a separate companion Android prototype for field capture and preliminary review, with Flutter UI, local media retention and bundled offline speech recognition.

## Development approach

I initiate and direct the project, define domain requirements and acceptance criteria, coordinate AI coding agents, review their outputs and prioritize fixes using reproducible evidence. As complexity grew, I organized an architecture audit before choosing whether to introduce a larger framework. The goal is inspectable behavior and reliable business artifacts.

## Try the demo

1. Watch the [product walkthrough](https://drive.google.com/file/d/1H5dWln2nD0Caji--cDoEHiUBnnIOZEYX/view).
2. Download and extract the [standalone portfolio demo](https://drive.google.com/file/d/1RSUhDH3H2mGsPP3do8P7rzF2AdvYlkFm/view).
3. Follow the included setup instructions. The demo uses synthetic case replay.

## Current focus

Evidence-to-review version binding, robust table mapping, regulatory provenance and applicability, and evaluation with representative industrial samples.

This repository is a public portfolio for a working prototype, not an open-source distribution of the full application. Private industrial records, credentials and internal engineering evidence are not published here. Professional findings require qualified review.

**Author:** Lingfeng Zhao
