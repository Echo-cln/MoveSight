"""Count and temporal-boundary evaluation against explicit cycle annotations."""
import argparse
import json
from pathlib import Path
import statistics

from movesight.contracts import EventMeta, RepEvent, EventLedger
from .io import atomic_output, loads


def iou(a, b):
    overlap = max(0, min(a[1], b[1])-max(a[0], b[0]))
    union = max(a[1], b[1])-min(a[0], b[0])
    return overlap/union if union else 0.


def match_cycles(predicted, truth, threshold=.3):
    """Maximum-cardinality one-to-one overlap matching; deterministic ordering."""
    edges = [sorted((j for j, gt in enumerate(truth) if iou(pred, gt) >= threshold),
                    key=lambda j: (-iou(pred, truth[j]), j)) for pred in predicted]
    assigned = {}
    def place(index, visited):
        for j in edges[index]:
            if j in visited:
                continue
            visited.add(j)
            if j not in assigned or place(assigned[j], visited):
                assigned[j] = index
                return True
        return False
    for index in range(len(predicted)):
        place(index, set())
    return sorted((index, j) for j, index in assigned.items())


def read_events(paths, *, allow_synthetic=True):
    ledger = EventLedger()
    completed = {}
    opened = set()
    for path in paths:
        for line in Path(path).read_text(encoding='utf-8-sig').splitlines():
            row = loads(line)
            if row.get('synthetic') is True and not allow_synthetic:
                raise ValueError('Synthetic predictions cannot be reported as real-video metrics')
            if row.get('event_type') in ('rep.started', 'rep.closed'):
                events = [row]
            elif row.get('kind') == 'motion':
                events = row['result']['rep_events']
            elif row.get('kind') == 'frame':
                events = row['motion']['rep_events']
            elif row.get('kind') in ('flush', 'boundary'):
                events = row.get('rep_events', row.get('events', []))
            elif row.get('kind') in ('header', 'input', 'context', 'summary'):
                continue
            else:
                raise ValueError('Unknown event container; evaluation cannot silently ignore rows')
            for data in events:
                event = RepEvent(**{**data, 'meta': EventMeta(**data['meta'])})
                if ledger.accept(event):
                    if event.status == 'started':
                        opened.add(event.rep_id)
                    else:
                        opened.discard(event.rep_id)
                    if event.status == 'completed':
                        key = (event.meta.session_id, event.meta.set_id, event.exercise_id)
                        completed.setdefault(key, []).append((event.start_ms, event.end_ms))
    if opened:
        raise ValueError('Input has open cycles; flush the analysis before evaluation')
    return completed


def evaluate(predicted, labels, threshold=.3):
    if type(labels.get('synthetic')) is not bool:
        raise ValueError('Labels must declare synthetic=true/false')
    if not 0 < threshold <= 1:
        raise ValueError('IoU threshold must be in (0, 1]')
    if not labels.get('sets'):
        raise ValueError('An explicitly annotated set list is required')
    groups, start_errors, end_errors = [], [], []
    seen = set()
    for item in labels['sets']:
        key = (item['session_id'], item['set_id'], item['exercise_id'])
        if key in seen:
            raise ValueError('Duplicate annotated set')
        seen.add(key)
        truth = item['reps']
        if not item.get('source'):
            raise ValueError('Every annotation requires source/provenance')
        for span in truth:
            if len(span) != 2 or any(type(x) is not int for x in span) or not 0 <= span[0] < span[1]:
                raise ValueError('Invalid truth interval')
        if any(a[1] > b[0] for a, b in zip(truth, truth[1:])):
            raise ValueError('Truth cycles must be sorted and non-overlapping')
        pred = sorted(predicted.get(key, []))
        if any(a[1] > b[0] for a, b in zip(pred, pred[1:])):
            raise ValueError('Predicted cycles overlap within one set')
        matches = match_cycles(pred, truth, threshold)
        for i, j in matches:
            start_errors.append(abs(pred[i][0]-truth[j][0]))
            end_errors.append(abs(pred[i][1]-truth[j][1]))
        error = abs(len(pred)-len(truth))
        groups.append({'session_id': key[0], 'set_id': key[1], 'exercise_id': key[2],
                       'predicted_count': len(pred), 'truth_count': len(truth),
                       'absolute_count_error': error, 'within_one': error <= 1,
                       'normalized_count_error': error/len(truth) if truth else None,
                       'matched_cycles': len(matches), 'unmatched_predictions': len(pred)-len(matches),
                       'unmatched_truth': len(truth)-len(matches)})
    if set(predicted)-seen:
        raise ValueError('Predictions contain unannotated groups')
    normalized = [x['normalized_count_error'] for x in groups if x['normalized_count_error'] is not None]
    return {'synthetic': labels['synthetic'], 'groups': groups, 'annotated_sets': len(groups),
            'MAE_count': statistics.mean(x['absolute_count_error'] for x in groups),
            'OBO': statistics.mean(x['within_one'] for x in groups),
            'NMAE_nonzero_truth': statistics.mean(normalized) if normalized else None,
            'NMAE_denominator_sets': len(normalized), 'temporal_iou_threshold': threshold,
            'matched_cycles': len(start_errors),
            'start_boundary_MAE_ms': statistics.mean(start_errors) if start_errors else None,
            'end_boundary_MAE_ms': statistics.mean(end_errors) if end_errors else None}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--events', type=Path, nargs='+', required=True)
    parser.add_argument('--labels', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    labels = loads(args.labels.read_text(encoding='utf-8-sig'))
    result = evaluate(read_events(args.events, allow_synthetic=labels.get('synthetic') is not False), labels)
    with atomic_output(args.out) as output:
        output.write(json.dumps(result, ensure_ascii=False, indent=2)+'\n')


if __name__ == '__main__':
    main()
