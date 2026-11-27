# Public source scope

- Baseline: verified v0.5.1 r20 source release, original Web and CLI workflows.
- Source modules and runtime data definitions are retained. The public packaging
  files, documentation, sample configuration and test isolation were adapted
  specifically for review. Private case identifiers and quoted report text
  were removed from documentation.
- The public tests are the existing Python regression tests, excluding three
  tests that required a private customer DOCX (those tests were skipped in
  the distributed-project regression). One synthetic fixture filename was
  generalized. A test-only environment/network guard was added.
- The three bundled example JPEGs are documented synthetic samples. The original
  private reference indexes and article database are absent. Public-source
  metadata and the limited equipment catalogue are included as research aids;
  they do not establish current legal applicability.
- Historical browser automation scripts and screenshots tied to a local
  workstation, deployment credentials, backups and audit evidence are excluded.
  Browser behavior and Word compatibility are separate validation tasks.
- Prior focused review found unsupported legal assertions could be filtered
  on the tested paths; the implementation is not a proof of absence of all
  unsupported claims. Known gaps include heterogeneous DOCX table mapping and
  earlier approval validity after evidence/candidate changes. This publication
  does not claim that those gaps have been repaired.
- No training dataset, tuned model weights, full rule engine, or external
  production deployment is included. Any real inspection requires authorized
  data handling and qualified review.
