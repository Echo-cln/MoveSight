# Experiment integrity review — MoveSight C V0.5

**Overall verdict: WARN.** The saved numbers and reconstructed predictions are internally consistent. I found no fabricated result, hidden replacement of author truth by model labels, performance self-normalization, or support/query overlap in the checked artifacts. The unresolved issues concern incomplete freeze enforcement, projection observability, and evidence that remains exploratory or model-derived.

Date: 2026-11-14. Primary auditor: fresh review task `/root/experiment_audit`. Requested reviewer configuration: `gpt-6-astra / ultra`; exact backend execution is **not attested**. Assurance: `review_independence=same-family`, `acceptance_status=provisional`. This is not clinical or independent human acceptance.

All file references below are relative to `D:/dongjian/MoveSight_C_Integration`. Source, labels, results and Git state were not modified. Only audit trace files were written. Two read-only auxiliary reviews are preserved in this directory with their complete original requests, responses and canonical task IDs.

## Work actually completed

I read all 15 source/test files enumerated in the request completely, along with the four requested configs, rubric, V0.5 report, README and PR draft. I read the source segmentation semantics, all ten REHAB26 dimension metadata files, both frozen annotation sets, review manifests, result and lock artifacts. Both source segmentation CSVs were parsed; all 121 target labels, identity/frame matches and selected camera/view mappings were independently checked against original rows, with zero discrepancies. All 20 listed NPY pose files were inspected for shape, dtype and finite values.

The auxiliary numeric auditor independently rebuilt all 11 candidate searches from saved feature rows, including every trial, selected threshold, reused-test metric and LOPO fold. It recounted all aggregate engine CSVs, 56 model-comparison rows and transfer results; linked 202 saved prediction rows to 244 quality events and 202 diagnostics; verified 218 declared SHA-256 comparisons over 168 distinct paths; and counted the saved 205-test log and demo summaries.

I additionally recomputed, in memory from raw poses, 202 baseline/candidate core decisions, all 56 model-comparison predictions (20 canonical squat calls and 36 mocap-only check decisions), and both transfer predictors on all eight supported queries. All match saved predictions. This core replay uses the rule functions through the public-to-core adapter, not a fresh 202-row canonical event export. Saved canonical-event linkage was checked separately. The code auditor reran 14 existing personal-depth tests, all passing, and reproduced all 20 support excursions/10 means through canonical helpers within 1.11e-16.

The current [REHAB26 source](https://zenodo.org/records/23018128) confirms physiotherapist repetition/error labels and MediaPipe poses; the [REHAB24 source](https://zenodo.org/records/13305826) identifies projected motion-capture joints and table-supported push-ups. Local segmentation CSV/TXT MD5s match both source pages. No dataset files or videos were downloaded.

## A. Ground-truth provenance — WARN

**Author labels pass provenance checks.** `public_sample.py:98-105` maps an explicit target error to fail and only an explicitly correct, error-free repetition to pass; other error types are excluded. Thus these are selected per-check author labels, not overall labels silently reused as specific failures. Original semantics are in `data/public/rehab26/Segmentation.txt:23-26`. All 121 saved feature truths/frame identities match the original CSV. `miss_review.json` has exactly six depth and seven knee author-failure cases, all linked to those source rows.

**Model labels are explicitly proxies.** `model_annotations/annotations.json:1114-1120` and `transfer_annotations/annotations.json:201-207` identify model origin, exposed annotators and unverified backend identity. `review_c_annotations.py:38-39` rejects relabeling them as real ground truth. The rubric `docs/C/09_投影标注规范.md:3-5,18-27` limits claims to visible projection properties. No unlabeled model-derived ground truth was found.

**Overall versus per-check truth is preserved.** REHAB24 supplies overall correctness, not depth/range/trunk-specific failure truth (`data/public/rehab24/Segmentation.txt:23`). `projection_audit.py:108-124` and `run_c_transfer_probe.py:154-167` report overall association separately. Five transfer queries have author overall fail and model relative-depth pass; that is not evidence the labels were changed, nor a depth-specific missed-error rate.

**Coverage exists but historical viewing is not proven by metadata.** The model review manifest contains 38 clips, 96 pages and 3,782 source frames; transfer contains ten clips, 27 pages and 1,104 frames. Rendering iterates every source frame with fixed per-clip limits/equal aspect (`prepare_c_pose_review.py:63-107`); validation checks contiguous complete page bounds and page/source hashes (`review_c_annotations.py:55-76`). Selection uses time positions rather than correctness fields (`prepare_c_pose_review.py:20-52`). A populated `reviewed_pages` list is a declaration, not a record proving the original annotator visually inspected each page.

**Repairable freeze gap:** render and scoring use REHAB26 width/height metadata (`prepare_c_pose_review.py:67-69`; `review_c_annotations.py:103-105`), but the manifest freezes page and pose hashes only (`prepare_c_pose_review.py:103-107`; validator `review_c_annotations.py:63-76`). Changed metadata could therefore alter comparison geometry while these freeze checks pass. Current metadata matches the separately saved candidate-source hashes; no actual drift was found. Add metadata SHA-256 and dimension values to the frozen chain.

**Claim impact:** the records support reproducible agreement with exposed model references. They do not establish independent human accuracy, calibrated annotation confidence, or all-frame visibility. Independent annotation and adjudication are still required.

## B. Scores, denominators and calibration — PASS

The main evaluator uses label-defined identities, rejects duplicates/extras, treats missing predictions as unknown and calculates operational recall as TP divided by **all** true failures (`_core/evaluation.py:19-48,55-83,98-130`). Unknown ground truth is not included as a successful decision. Model agreement separately reports jointly decided agreement, coverage on known references, operational failure recall and decisions against unknown references (`review_c_annotations.py:159-173`). Empty failure denominators yield null.

No performance score divides by the model's own maximum, mean or chosen best result. Personal depth does normalize **input geometry** by sustained extension and an independently labeled support mean (`side_view.py:199-208`; `run_c_candidate_study.py:92-118`). That is the disclosed feature definition; it is not metric normalization fraud. Raw angles, ratios, references, coverage and confusion counts remain available.

All 20 support IDs are absent from both variants' query labels. The canonical comparison removes supports from both methods (`verify_c_candidate_engine.py:38-46,81`). Two-person calibration and three-person comparison keep cameras of a person together; LOPO excludes that person's query rows when choosing thresholds (`run_c_candidate_study.py:185-201`). Because all five people were inspected during development and test-person correct support is used, these are not untouched or zero-shot tests; this is already disclosed in `docs/C/10_V0.5规则复盘与模型标注.md:30`.

| Reused-test check | Method | TP / errors | False pass | False fail | Unknown | Decided / all |
|---|---|---:|---:|---:|---:|---:|
| Depth | Baseline | 0 / 6 | 4 | 0 | 2 | 22 / 24 |
| Depth | Candidate | 6 / 6 | 0 | 0 | 5 | 19 / 24 |
| Knee alignment | Baseline | 2 / 7 | 5 | 0 | 1 | 36 / 37 |
| Knee alignment | Candidate | 2 / 7 | 3 | 0 | 5 | 32 / 37 |

These match `engine/report.json:51-96,149-194`, README `:33`, V0.5 report `:23-30` and PR draft `:17-20`. Candidate knee decided recall 0.4 must not replace operational recall 2/7. Personal LOPO gives 7/10 detected, one false pass and 35/40 decided; this is exploratory.

For model references, range has 10/10 jointly decided agreement plus two unknown-reference passes; trunk has 9/9 agreement but only 9/17 known-reference coverage and 3/7 error recall; symmetry has 6/9 agreement; torso has 1/1 agreement but only 1/2 coverage, plus five passes on unknown references (`model_agreement/report.json:4-107`). None of these conditional 100% figures establishes complete accuracy.

Transfer correctly excludes two supports, reports eight profile queries and ten unsupported half-profile queries. Both predictors pass eight model-pass queries; full query decision coverage is 8/18, whereas reported known-reference coverage is 8/8. Author-overall association is 3/8 with 0/5 failures detected (`transfer_results/report.json:3-49`; `run_c_transfer_probe.py:120-162`).

Source visibility is preserved; absent presence does not become confidence 1 (`public_sample.py:118-125`; `side_view.py:115-119`). Local REHAB26 XY 99th-percentile ranges are approximately 0.53-0.81, consistent with normalized arrays despite the current source page calling them pixels. The adapter explicitly checks coordinate mode and scales by actual 1080×1920 dimensions (`public_sample.py:80-89,118-125`). No square-aspect scoring error was found.

## C. Existence, claims and freezing — WARN

All checked V0.5 numeric claims have actual supporting artifacts and match independent recounts. All 11 candidate families, including poor ones, are retained. Engine CSVs agree with final events/diagnostics and current raw-pose core scoring. The 13-case miss review identities/truths agree with the source population. The saved test log contains 205 successful test lines and its count summary agrees (`tests.txt:206,209,211`). Saved demo results count 4 pass, 6 fail, 2 unknown and one not-scored; safe demo counts 12 unknown and one not-scored. Only 14 tests were freshly rerun in this audit.

Every checked declared hash matches. Recorded freeze timestamps are 08:47:09 UTC for model labels, 08:51:48 for the transfer pre-download lock and 08:58:17 for transfer labels (`model_annotations/freeze.json:5`; `transfer_pre_download_lock.json:2`; `transfer_annotations/freeze.json:4`). These locally written timestamps and `pose_inspected:false`/`prediction_comparison_performed:false` declarations establish neither externally attested ordering nor absence of previous exposure.

**Repairable enforcement issue, plus a historical limitation:** the pre-download lock lists the plan, shared rules/config, candidate report and segmentation (`transfer_pre_download_lock.json:4-9`). The transfer adapter's own geometry/decision code (`run_c_transfer_probe.py:62-94,118-149`) is omitted. Comparison checks labels/manifest/plan/segmentation but never reads or enforces the pre-download code hash map (`:99-110`). All five currently listed entries do match, and the current eight-query result reproduces. Still, the claim that the *complete executable method* was frozen before inspection is not established.

Action: validate the existing code lock before comparison; prospectively freeze all adapter/helper dependencies and effective settings. Do not retrofit a new hash and describe it as a pre-inspection freeze. Preserve the original result and uncertainty.

Historical README V0.4.2 timing, external datasets and soak claims were not independently rerun; this review's numeric acceptance concerns the listed V0.5 artifacts.

## D. Dead code and effective configuration — PASS

The candidate main calls extraction, reference building, threshold selection, predictions and metric writing (`run_c_candidate_study.py:176-207`). Canonical verification invokes `assess_reps` and CSV evaluation (`verify_c_candidate_engine.py:42-86`); `public_sample.py:155-206` instantiates C, processes frames, flushes final events and exports/evaluates them. Saved event linkage is intact.

Personal depth mode selects the transformed metric and personal thresholds (`side_view.py:257-263,325-327`); conservative knee mode only withholds otherwise unsupported passes (`:357-360`). It does not create a new failure detector. Registry versions change with the activated behavior (`registry.py:25-40,50-55`). The default safety gate precedes both modes (`side_view.py:221-222`). The added `configs/c_personal_depth_template.json:5-13` remains disabled and has null reference fields.

Model squat comparison uses canonical C; incline push-up and transfer use explicit geometry-only paths (`review_c_annotations.py:194-204`; `run_c_transfer_probe.py:158`). No unused result function masquerading as a completed metric was found.

Minor implementation divergence: prototype support extraction permits turning frames at the cycle edges (`run_c_candidate_study.py:65-72`), while canonical extension estimation removes turning/unknown frames (`side_view.py:199-202`). Recomputed supports agree numerically here, so this did not change the saved comparison. Unify or document the distinction before extending the study.

## E. Scope and engineering — WARN

**Repairable engineering:** numerical angle validity is weaker than projection observability. `_core/geometry.py:25-33` rejects nonfinite/essentially zero vector products, but does not require a sufficiently resolved limb segment. `projection_audit.py:55-62` directly feeds these angles to decisions. In the actually viewed pose-028 and pose-036 images, the orange upper arm becomes extremely short near the bottom. Frozen range labels say unknown (`model_annotations/annotations.json:668-685,993-1012`), while predictions pass (`model_agreement/report.json:5-9`). The mismatch is appropriately disclosed, not erased. Develop an explicit scale-aware observability gate and regression cases; any changed rule belongs to a new declared development round.

**Integration obligation:** personal-reference ID is nonempty provenance text, not an enforced identity binding. Runtime checks reference presence, side and aspect only (`side_view.py:178-186`; `_core/config.py:29-35,57-66`). An in-memory fixture with another-person/camera reference-ID text still passes with identical metrics. The saved runner correctly keys references by person/camera (`verify_c_candidate_engine.py:39-62`), and the report already states caller responsibility (`docs/C/10_V0.5规则复盘与模型标注.md:15`). This does not invalidate saved counts, but subject/camera binding and invalidation must be implemented at integration.

**Research limits cannot be fixed by code alone.** Five reused squat people, nine incline-push-up people and a single new mocap record do not establish generalization, camera-pose reliability or a complete fitness assessment. Cross-dataset identity disjointness is explicitly unverified. Transfer has no shallow-squat reference failures; torso and symmetry model labels contain no failures. No error recall can be established for those absent classes. No RGB, spine geometry, load, pain, corrective benefit or actual B segmentation/D execution was evaluated. The README/report/PR mostly state these limits accurately (`README_C.md:33-38`; `docs/C/10_V0.5规则复盘与模型标注.md:47,53-59,82`; `PR_DRAFT.md:20-24,40-42`).

The visual symmetry labels deserve independent adjudication rather than automatic acceptance: pose-001/002/018 move in broadly synchronized fashion, but subtle persistent projected knee-chain differences are visible. The coarse rubric does not resolve whether those differences are below a meaningful tolerance. The saved label/algorithm conflicts do not prove either side is correct. Likewise, the distinction between torso small/moderate change (pose-011 versus pose-003) remains qualitative.

## F. Evaluation classification — PASS

| Evaluation | Type | Required qualifier |
|---|---|---|
| REHAB26 candidate and canonical depth/knee comparison | real_gt | Selected author target labels; reused development people; original boundaries/geometry phases; supervised same-person supports |
| REHAB24 incline overall screening | real_gt | Overall correctness association on projected mocap; no per-check attribution |
| Four-check visual-model agreement | synthetic_proxy | Single exposed model annotator; shared source poses; mixed canonical squat and projection push-up paths |
| Transfer relative-depth model agreement | synthetic_proxy | Eight positive queries, one record, two excluded support anchors |
| Transfer author-overall association | real_gt | Overall-label association only, not depth accuracy |
| Unit/regression fixtures and demo/replay | simulation_only | Functional behavior, not real-person accuracy |

No newly established `human_eval` or `self_supervised_proxy` evaluation was found. Evidence: `public_sample.py:194-195`; `review_c_annotations.py:38-39`; `run_c_transfer_probe.py:156-167`; `README_C.md:18`.

## Actual visual inspection

I opened **34 original PNG pages**, covering **12 complete clips**, with the image-viewing tool. I did not infer visual inspection from a filename or successful hash. This is a purposive audit sample, **not** an independent relabeling of all 123 pages.

- pose-001, pose-002, pose-018: complete front-view cycles, broad synchronization with subtle projected differences; supports unresolved label/rule disagreement, not a definitive false-positive judgment.
- pose-003 and pose-011: complete side-view cycles, smooth forward inclination and recovery, with differing qualitative magnitude; baseline/threshold semantics remain uncertain.
- pose-028 and pose-036: complete cycles visibly show severe right upper-arm foreshortening and a sustained hip hinge. These support the stated range uncertainty and the existence of trunk projection change.
- pose-038: complete cycle shows both elbows remaining obtuse and a visible sustained hip hinge; consistent with the saved projection-level negative labels.
- pose-101 and pose-102: complete transfer support cycles. Their unknown labels are appropriate as excluded anchors, not self-comparison successes.
- pose-103: complete query resembles the support depth excursion.
- pose-110: complete query reaches visibly greater flexion/hip lowering than supports, with increased torso inclination and return rotation. This is compatible with relative-depth pass but not overall correctness.

Exact opened paths:

- `outputs/c_pose_review_v1/pose-001_01.png`
- `outputs/c_pose_review_v1/pose-001_02.png`
- `outputs/c_pose_review_v1/pose-001_03.png`
- `outputs/c_pose_review_v1/pose-002_01.png`
- `outputs/c_pose_review_v1/pose-002_02.png`
- `outputs/c_pose_review_v1/pose-002_03.png`
- `outputs/c_pose_review_v1/pose-018_01.png`
- `outputs/c_pose_review_v1/pose-028_01.png`
- `outputs/c_pose_review_v1/pose-028_02.png`
- `outputs/c_pose_review_v1/pose-028_03.png`
- `outputs/c_pose_review_v1/pose-036_01.png`
- `outputs/c_pose_review_v1/pose-036_02.png`
- `outputs/c_pose_review_v1/pose-036_03.png`
- `outputs/c_pose_review_v1/pose-036_04.png`
- `outputs/c_pose_review_v1/pose-036_05.png`
- `outputs/c_pose_review_v1/pose-038_01.png`
- `outputs/c_pose_review_v1/pose-038_02.png`
- `outputs/c_pose_review_v1/pose-011_01.png`
- `outputs/c_pose_review_v1/pose-011_02.png`
- `outputs/c_pose_review_v1/pose-003_01.png`
- `outputs/c_pose_review_v1/pose-003_02.png`
- `outputs/c_pose_review_v1/pose-003_03.png`
- `outputs/c_transfer_review_v1/pose-101_01.png`
- `outputs/c_transfer_review_v1/pose-101_02.png`
- `outputs/c_transfer_review_v1/pose-101_03.png`
- `outputs/c_transfer_review_v1/pose-102_01.png`
- `outputs/c_transfer_review_v1/pose-102_02.png`
- `outputs/c_transfer_review_v1/pose-102_03.png`
- `outputs/c_transfer_review_v1/pose-103_01.png`
- `outputs/c_transfer_review_v1/pose-103_02.png`
- `outputs/c_transfer_review_v1/pose-103_03.png`
- `outputs/c_transfer_review_v1/pose-110_01.png`
- `outputs/c_transfer_review_v1/pose-110_02.png`
- `outputs/c_transfer_review_v1/pose-110_03.png`

The other 89 pages were hash/coverage checked but **not visually inspected by this auditor**. Auxiliary auditors viewed no images.

## Actions and claim disposition

1. Enforce the existing transfer pre-download code lock; for future evaluation freeze the full adapter, dependencies and effective settings before new evidence is seen. Historical missing code-freeze evidence remains a limitation.
2. Freeze and validate REHAB26 dimension metadata in the annotation chain.
3. Add observable-segment safeguards in a new development round; preserve this round's original frozen labels and failures.
4. Bind subject/camera calibration scope at integration. Retain default safe refusal.
5. Obtain independent per-check annotation, verified identity separation and negative examples. Do not tune on these model labels and then call the same records an independent test.

The reported matched-query improvements, all saved disagreement counts and pass-only transfer agreement are supported **with their existing qualifiers**. Claims of complete-rule validation, new-person shallow-error sensitivity, fully blind labels, fully attested executable freezing or end-to-end camera performance remain unsupported.

## Checks not performed

No full 205-test rerun; no fresh demo/replay byte-equivalence check; no complete independent relabeling; no new video/human evaluation; no full raw regeneration of every candidate feature; no A/B/D integration; no independent temporal or backend attestation; no verification of a complete downloaded source archive checksum. Current byte hashes do not establish historical immutability. The complete auxiliary responses distinguish their saved-log/recount work from the fresh in-memory computations described above.

