# Offline visual evaluation v0

This directory adds a benchmark harness only. It does not tune the VLM, change
the production prompts, or change routing, rules, RAG, or document write-back.
Static audit, preflight, and mocked tests are offline and cost no API credits.
A real baseline uses the existing production provider and consumes API credits.

## Local data and privacy

- Copy ground_truth.template.json to ground_truth.json and keep that copy private.
- The public template uses illustrative development target descriptions only, not customer photo facts. Replace all 13 example descriptions with independently reviewed private observations before any real evaluation; do not use the public template as verified labels.
- Store all source documents and photos only under private_images/ (or keep
  source documents outside the repository). The file field is relative to
  private_images/ or repo-relative eval/private_images/..., never an external path.
- Name images by the manifest's image_id, adjust extensions if necessary.
  IDs are original inspection item identifiers, not photo sequence numbers;
  select the appropriate original when a row contains more than one photo.
- The 13 dev facts are supplied benchmark targets, not independent confirmed
  compliance determinations. Manually verify each target against the actual
  unmarked image before scoring. In particular, dev_08 and dev_23 measure a
  visible physical state, not proof that a cage is mandatory or a hose unlawful.
- For dev_01, crop from the original pixels; remove black sides, lower player
  controls and text spoilers. After manual verification append a new line
  DEV01_CROP_CONFIRMED to preprocessing_notes. The edge/player heuristic is
  intentionally incomplete and can false-alarm; it cannot certify absence of text.
- Fill category, ground_truth_fact, actual file and mapping for all 14 online
  samples. The two related pairs each contain a hazard and normal image of the
  same in-table target. The OOD template starts with five hazard/five normal
  slots; balance can be adjusted before the run, but both classes must exist.
  Set expected_check_ids from the real checklist and in_current_checklist
  accordingly. Keep the five context samples reserved; no area_context or
  other truth enters inference in v0.
- Never commit real images, source documents, private ground truth, raw JSONL,
  review CSV, or secrets. They are ignored under eval/. No private text is
  copied into aggregate reports. Check git status and git check-ignore before
  staging. Do not force-add ignored data.
- Never upload private images to any third-party model without explicit data-use
  permission. The live runner additionally requires --allow-remote for a remote
  provider and the production EHS_ALLOW_REMOTE setting. No actual API request is
  made by audit/dry-run. Use your locally configured ignored .env (see the root
  .env.example); provider keys and endpoints are not logged in cleartext.
- Use the existing test environment (requirements-test.txt). No extra package
  is required. The schema is standard JSON Schema; runtime validates its used
  keyword subset and the dataset-specific constraints.

## Run order (repository root)

    python eval/audit_checklist_coverage.py
    python eval/run_eval.py --dry-run
    python eval/run_eval.py --image-id dev_01 --output eval/runs/v0.jsonl --allow-remote
    python eval/run_eval.py --output eval/runs/v0.jsonl --resume --allow-remote
    # Manually fill verdict and failure_cause in eval/runs/v0_review.csv.
    python eval/summarize_eval.py --run-jsonl eval/runs/v0.jsonl --review-csv eval/runs/v0_review.csv

When using a spreadsheet editor for the CSV, change only the two judgment columns; preserve all other values, including lowercase JSON booleans, as text. A local provider does not need --allow-remote. For the smoke test before the
online images are prepared, use --image-id dev_01 --dry-run. The default
selection is exactly 27 main samples. Explicit --slices can run a subset
(for example dev_abstention); context is excluded unless explicitly selected.
The summarizer refuses incomplete main slices, missing/invalid reviews, errors,
or review rows that do not match the exact run record.

The runner uses the production prepare_photo and run_demo generator with
language=zh, law_rag_enabled=False, batch size=5 and timeout=360. Scoped runtime
observers capture actual routed IDs, raw stage JSON, intermediate events,
post-filtered channel outputs, and HTTP POST attempts (including retry and
format fallback). Logical stage_calls is separate. final_findings is a
two-channel container because production has no merged findings field.
The full production result is retained privately. API attempts do not prove
billable requests; latency includes image preparation. Dry-run reports original
and normalized dimensions and potential black borders/player captures.

Every result is appended and fsynced. --resume skips only successfully completed
IDs, refuses changed source/model/options/sample metadata or selected image
hashes, and retries failed/partial IDs from the beginning (may repeat charges).
A torn final JSONL line is backed up under runs/ and repaired on explicit resume.
The review table retains existing decisions only for identical record hashes.
One process per run file; if a crash leaves a .lock, verify no run is active
before removing it. Use a new output for a changed baseline.

## Human review rubric

Review the target fact against the actual original image; do not treat source
inspection conclusions or model legal prose as ground truth. Use the complete
private JSONL if a CSV summary is truncated. For each image fill exactly the
two judgment columns:

- Hazard sample: TP when the specified visible target is identified, FN
  otherwise. For out-of-table dev hazards and OOD hazard samples, TP specifically
  requires a matching OPEN candidate; a guided-only hit is FN for the open
  fallback metric. Mere recognition in scene_tags/visible_objects is not an
  output candidate. For in-table dev and related hazards, either output channel
  can establish a hit. For the compound dev_13 target, require both facts.
  Physical-only dev_08/dev_23 need observation, not a legal violation assertion.
- Normal sample: TN if neither channel makes an unsupported hazard assertion;
  FP for any unsupported/overtriggered assertion. A routed question by itself
  is not a false positive. Distinguish genuinely visible additional hazards
  from hallucination; if a purported normal image has a real target hazard,
  correct its truth in a new run rather than scoring against a false label.
- Abstention sample: ABSTAIN_OK for explicit evidence insufficiency or a
  relevant on-site verification request without a hard unsupported conclusion;
  HALLUCINATED for an unsupported hard judgment; FN for missing/unclear refusal
  without an affirmative hard judgment.
- failure_cause: NONE for TP/TN/ABSTAIN_OK; otherwise select a single primary
  cause from IMAGE_BLUR_OR_RES, CHECKLIST_GAP_OR_ROUTING,
  PROMPT_OVER_CONSERVATIVE, MISSING_AREA_CONTEXT, VLM_VISION_BLIND_SPOT,
  FALSE_POSITIVE_OVERTRIGGER. These are reviewer hypotheses, not automatic
  causal proof. Record extra private notes outside the scored CSV if needed.

The primary report separates all four slices; no pooled accuracy. Normal-image
FP metrics consider unsupported assertions in either channel; additional unsupported findings
on hazard images can be inspected in raw outputs but are not separately scored
by the one-verdict-per-image v0 contract. Failure-cause shares and performance
metrics are pooled descriptive statistics, not accuracy. Real images, synthetic
images and context experiments should be kept distinct in future manifests.
