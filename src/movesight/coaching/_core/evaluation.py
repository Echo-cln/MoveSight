"""Align per-repetition checks and measure errors without treating abstention as pass.

This evaluates exported labels, not video or medical correctness. Reported
precision/recall/F1 use only rows where ground truth and prediction are both
decided. Operational error recall additionally penalizes unknown/missing
predictions on ground-truth failures. Overall metrics are micro counts across
check rows, not participant-level or whole-repetition accuracy.
"""
import csv
import json
from pathlib import Path

_KEYS = ("session_id", "set_id", "rep_id", "check_id")
_VERDICTS = {"pass", "fail", "unknown"}
_LABEL_METADATA = ("participant_id", "split", "annotator", "notes", "start_ms", "end_ms",
                   "exercise_id", "view", "profile_id", "check_version", "source_video_id", "data_version", "interval_kind")


def _read_csv(path: Path) -> dict[tuple[str, ...], dict[str, str]]:
    """A header-only or zero-byte CSV is an empty collection, not a perfect score."""
    rows = {}
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source, strict=True)
            if reader.fieldnames is None:
                return rows
            if len(set(reader.fieldnames)) != len(reader.fieldnames):
                raise ValueError(f"{path.name}: duplicate column name")
            missing = set(_KEYS + ("verdict",)) - set(reader.fieldnames)
            if missing:
                raise ValueError(f"{path.name}: missing columns {sorted(missing)}")
            for number, row in enumerate(reader, start=2):
                if None in row:
                    raise ValueError(f"{path.name}:{number}: too many CSV fields")
                if any(row.get(k) is None or not row[k].strip() for k in _KEYS):
                    raise ValueError(f"{path.name}:{number}: empty identity field")
                key = tuple(row[k].strip() for k in _KEYS)
                verdict = (row.get("verdict") or "").strip()
                if verdict not in _VERDICTS:
                    raise ValueError(f"{path.name}:{number}: invalid verdict {verdict!r}")
                if key in rows:
                    raise ValueError(f"{path.name}:{number}: duplicate key {key}")
                rows[key] = {k: (v or "") for k, v in row.items()}
                rows[key].update(zip(_KEYS, key))
                rows[key]["verdict"] = verdict
    except csv.Error as error:
        raise ValueError(f"{path.name}: invalid CSV: {error}") from error
    return rows


def _divide(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _metrics(rows: list[dict]) -> dict:
    known = [row for row in rows if row["gt_verdict"] != "unknown"]
    result = {
        "labeled_count": len(rows),
        "gt_decided_count": len(known),
        "gt_unknown_count": len(rows) - len(known),
        "gt_fail_count": sum(row["gt_verdict"] == "fail" for row in known),
        "gt_pass_count": sum(row["gt_verdict"] == "pass" for row in known),
        "pred_decided_count": sum(row["predicted_verdict"] != "unknown" for row in known),
        "pred_unknown_count": sum(row["predicted_verdict"] == "unknown" and
                                  not row["missing_prediction"] for row in known),
        "missing_prediction_count": sum(row["missing_prediction"] for row in known),
        # Diagnostics retain information even when the GT itself is unknown.
        "missing_prediction_count_all_gt": sum(row["missing_prediction"] for row in rows),
        "pred_unknown_count_all_gt": sum(row["predicted_verdict"] == "unknown" and
                                         not row["missing_prediction"] for row in rows),
    }
    for name in ("tp", "fp", "tn", "fn_on_decided"):
        result[name] = sum(row["outcome"] == name for row in known)
    tp, fp, tn, fn = (result[k] for k in ("tp", "fp", "tn", "fn_on_decided"))
    result.update({
        "coverage": _divide(result["pred_decided_count"], len(known)),
        "decided_precision": _divide(tp, tp + fp),
        "decided_recall": _divide(tp, tp + fn),
        "decided_f1": _divide(2 * tp, 2 * tp + fp + fn),
        "decided_accuracy": _divide(tp + tn, tp + fp + tn + fn),
        "operational_error_recall": _divide(tp, result["gt_fail_count"]),
        "all_errors_missed": result["gt_fail_count"] - tp,
    })
    return result


def evaluate_csv(predictions_path, labels_path, output_dir) -> dict:
    """Validate, align, aggregate, and write metrics.json plus alignment.csv.

    Both CSVs require session_id,set_id,rep_id,check_id,verdict. Additional
    columns are allowed. Only labels define the evaluation population; missing
    predictions are abstentions, while extra predictions or duplicate keys
    raise ValueError. This function does not infer whether data are synthetic.
    All input validation completes before creating output files.
    """
    prediction_file, label_file = Path(predictions_path), Path(labels_path)
    destination = Path(output_dir)
    predictions, labels = _read_csv(prediction_file), _read_csv(label_file)
    # Declared independent splits must actually be disjoint by person/source.
    for field in ("participant_id","source_video_id"):
        memberships={}
        for row in labels.values():
            identity,split=row.get(field,""),row.get("split","")
            if identity and split in ("calibration","validation","test"):
                memberships.setdefault(identity,set()).add(split)
        if any(len(splits)>1 for splits in memberships.values()):
            raise ValueError(f"{field} appears across independent dataset splits")
    extras = predictions.keys() - labels.keys()
    if extras:
        example = sorted(extras)[0]
        raise ValueError(f"predictions contain {len(extras)} unlabeled key(s), e.g. {example}")
    inputs = {prediction_file.resolve(), label_file.resolve()}
    if any((destination / name).resolve() in inputs for name in ("metrics.json", "alignment.csv")):
        raise ValueError("output files would overwrite an input file")
    alignment = []
    for key, label in labels.items():
        prediction = predictions.get(key)
        missing = prediction is None
        predicted = "unknown" if missing else prediction["verdict"]
        ground_truth = label["verdict"]
        if ground_truth == "unknown":
            outcome = "gt_unknown"
        elif missing:
            outcome = "missing"
        elif predicted == "unknown":
            outcome = "abstained"
        else:
            outcome = {("fail", "fail"): "tp", ("pass", "fail"): "fp",
                       ("pass", "pass"): "tn", ("fail", "pass"): "fn_on_decided"}[
                           (ground_truth, predicted)]
        row = dict(zip(_KEYS, key))
        row.update(gt_verdict=ground_truth, predicted_verdict=predicted,
                   missing_prediction=missing, outcome=outcome)
        row.update({name: label.get(name, "") for name in _LABEL_METADATA})
        alignment.append(row)
    check_ids = sorted({row["check_id"] for row in alignment})
    result = {
        "schema_version": "1.0.0",
        "manifest": {
            "predictions_file": prediction_file.name,
            "labels_file": label_file.name,
            "prediction_rows": len(predictions),
            "label_rows": len(labels),
            "synthetic": None,
        },
        "overall": _metrics(alignment),
        "by_check": {check: _metrics([row for row in alignment if row["check_id"] == check])
                     for check in check_ids},
    }
    result["stratified"]={}
    for field in ("participant_id","exercise_id","view","profile_id","split"):
        names=sorted({row[field] for row in alignment if row[field]})
        if names:
            result["stratified"][field]={name:_metrics([row for row in alignment if row[field]==name]) for name in names}
    participants=result["stratified"].get("participant_id",{})
    available=[r["decided_f1"] for r in participants.values() if r["decided_f1"] is not None]
    result["participant_macro"]={"participant_count":len(participants),"defined_f1_count":len(available),
                                  "decided_f1":sum(available)/len(available) if available else None,
                                  "note":"Equal participant weight; undefined F1 excluded and counted. Not an independent-test claim."}
    interval_rows=[]
    for key,label in labels.items():
        prediction=predictions.get(key)
        if label.get("interval_kind")!="error_evidence" or label["verdict"]!="fail" or prediction is None or prediction["verdict"]!="fail":
            continue
        try:
            a,b,c,d=(int(value) for value in (label["start_ms"],label["end_ms"],prediction["start_ms"],prediction["end_ms"]))
        except (KeyError,ValueError) as error:
            raise ValueError("Explicit error-evidence intervals require integer boundaries") from error
        if min(a,c)<0 or a>=b or c>=d: raise ValueError("Invalid error-evidence interval")
        interval_rows.append({"iou":max(0,min(b,d)-max(a,c))/(max(b,d)-min(a,c)),
                              "start_abs_error_ms":abs(a-c),"end_abs_error_ms":abs(b-d)})
    result["error_localization"]={"matched_true_positive_count":len(interval_rows),
                                   **{name:sum(r[name] for r in interval_rows)/len(interval_rows) if interval_rows else None
                                      for name in ("iou","start_abs_error_ms","end_abs_error_ms")},
                                   "note":"Conditional on matched fail predictions and explicit error_evidence labels; rep_boundary labels are not localization ground truth."}
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "metrics.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    columns = _KEYS + ("gt_verdict", "predicted_verdict", "missing_prediction", "outcome") + _LABEL_METADATA
    with (destination / "alignment.csv").open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        writer.writerows(alignment)
    return result
