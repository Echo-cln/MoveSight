"""Compare existing-data candidates without claiming an unseen test set."""
import argparse
from collections import defaultdict
from dataclasses import replace
import itertools
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from analyze_c_squat_features import feature_rows
from movesight.coaching.config import load_config
from movesight.coaching.io import write_json
from movesight.coaching.public_sample import sha256
from movesight.coaching.research import _cached, _prepare
from movesight.coaching._core.rules import evaluate_checks
from movesight.coaching._core.rules.side_view import _observe

PEOPLE = ("Petra", "Terka", "Honza", "Mima", "Vasil")
CALIBRATION = ("Petra", "Terka")
VALID_REASONS = (None, "EXPERIMENTAL_PROJECTION_DEVIATION", "BORDERLINE_OR_UNSTABLE_EVIDENCE")


def sustained(values, times, mode):
    """Threshold-equivalent extrema over contiguous >=100 ms windows."""
    import math
    found = []
    for first in range(len(values)):
        for last in range(first+2, len(values)):
            if times[last]-times[first] < 100:
                continue
            window = values[first:last+1]
            if (all(math.isfinite(v) for v in window)
                    and max(times[i+1]-times[i] for i in range(first,last)) <= 300):
                found.append(max(window) if mode == "min" else min(window))
            break
    return (min(found) if mode == "min" else max(found)) if found else None


def extract(reps, config):
    import numpy as np
    rows = []
    for rep, samples, close, ctx in _cached(reps, config):
        base = evaluate_checks(samples, close, ctx, config.rules)[0]
        observed = [_observe(i,p,m,rep.check,config.rules) for i,(p,m) in enumerate(samples)]
        data, reference = feature_rows(rep)
        valid = np.array([r.angle is not None for r in observed])
        times = [p.meta.t_ms for p,m in samples]
        turning = [i for i,(p,m) in enumerate(samples) if m.phase == "turning"]
        record = {"rep_id":rep.identity,"person":rep.person,"camera":rep.camera,
                  "first":rep.first,"last":rep.last,"check":rep.check,"truth":rep.truth,
                  "baseline_prediction":base.verdict,"baseline_reason":base.reason_code,
                  "eligible":base.reason_code in VALID_REASONS,"reference":reference,"features":{}}
        for name, array in data.items():
            array[~valid] = np.nan
            for scope, indices in (("all", list(range(len(samples)))), ("turn",turning)):
                for mode in ("min","max"):
                    record['features'][f'{name}_{scope}_{mode}'] = sustained(
                        [float(array[i]) for i in indices], [times[i] for i in indices], mode)
        if rep.check == 'squat_depth':
            # A measured extension reference at either end of a completed rep;
            # no assumption that the first frame is already upright.
            span = data['hip_ankle_span']
            edge = max(4, int(len(span)*.2))
            extensions = [sustained(list(span[:edge]),times[:edge],'max'),
                          sustained(list(span[-edge:]),times[-edge:],'max')]
            maximum = max((v for v in extensions if v is not None),default=None)
            for scope in ('turn','all'):
                minimum = record['features'][f'hip_ankle_span_{scope}_min']
                record['features']['excursion_'+scope] = (max(0,1-minimum/maximum)
                    if maximum is not None and maximum>=5 and minimum is not None else None)
        else:
            line = [r.angle if r.angle is not None else float('nan') for r in observed]
            record['features']['line_all_max'] = sustained(line,times,'max')
        rows.append(record)
    return rows


def metrics(rows, predictions):
    pairs = [(r['truth'],p) for r,p in zip(rows,predictions)]
    tp = sum(t==p=='fail' for t,p in pairs)
    fp = sum(t=='pass' and p=='fail' for t,p in pairs)
    fn = sum(t=='fail' and p=='pass' for t,p in pairs)
    failures = sum(t=='fail' for t,p in pairs)
    decided = sum(p!='unknown' for t,p in pairs)
    return {'n':len(pairs),'tp':tp,'fp':fp,'fn_pass':fn,'gt_fail':failures,
            'unknown':len(pairs)-decided,'coverage':decided/len(pairs) if pairs else None,
            'operational_error_recall':tp/failures if failures else None}


def references(rows):
    groups = defaultdict(list)
    for row in rows:
        if row['check']=='squat_depth' and row['truth']=='pass' and row['eligible']:
            value = row['features']['excursion_turn']
            if value is not None and value > .03:
                groups[(row['person'],row['camera'])].append(row)
    result, ids = {}, set()
    for key, items in groups.items():
        chosen = sorted(items,key=lambda r:r['first'])[:2]
        if len(chosen)<2:
            continue
        result[key] = {'excursion':sum(r['features']['excursion_turn'] for r in chosen)/2,
                       'source_rep_ids':[r['rep_id'] for r in chosen]}
        ids.update(r['rep_id'] for r in chosen)
    return result, ids


def judge(row, family, low, high, refs):
    if not row['eligible']:
        return 'unknown'
    if family == 'personal_excursion':
        ref = refs.get((row['person'],row['camera']))
        value = row['features']['excursion_turn']
        if ref is None or value is None:
            return 'unknown'
        score = 1-value/ref['excursion']
    elif family in ('ankle_augmented','ankle_hip_augmented'):
        if row['baseline_prediction']=='fail':
            return 'fail'
        if not row['reference']['baseline_valid']:
            return 'unknown'
        score = row['features']['ankle_spacing_contraction_all_max' if family=='ankle_augmented'
                                else 'ankle_hip_ratio_contraction_all_max']
    else:
        score = row['features'].get(family)
        if family.startswith('excursion') or family.startswith('leg_shortening'):
            score = -score if score is not None else None
    if score is None:
        return 'unknown'
    if score >= high:
        return 'fail'
    if score <= low:
        return row['baseline_prediction'] if family in ('ankle_augmented','ankle_hip_augmented') else 'pass'
    return 'unknown'


def select(rows, family, grid, refs):
    candidates = []
    for low,high in itertools.combinations(grid,2):
        if high-low < (5 if family.startswith('knee_angle_') else .02)-1e-9:
            continue
        score = metrics(rows,[judge(r,family,low,high,refs) for r in rows])
        candidates.append({'low':low,'high':high,**score})
    winner = max(candidates,key=lambda r:(-r['fp'],r['tp'],-r['fn_pass'],r['coverage'],r['high']-r['low']))
    return winner, candidates


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(); out=args.out
    out.mkdir(parents=True,exist_ok=False)
    config=load_config(ROOT/'docs/C/evidence/research/selected_config.json')
    families={
        'squat_depth':{
            'knee_angle_turn_min':list(range(60,151,5)),
            'knee_angle_all_min':list(range(60,151,5)),
            'thigh_down_ratio_turn_min':[i/20 for i in range(0,20)],
            'leg_shortening_turn_max':[-i/100 for i in range(5,61,5)],
            'excursion_turn':[-i/100 for i in range(5,61,5)],
            'personal_excursion':[i/20 for i in range(-2,15)]},
        'squat_knee_alignment':{
            'line_all_max':[i/100 for i in range(0,41,2)],
            'knee_spacing_contraction_all_max':[i/100 for i in range(0,41,2)],
            'knee_ankle_ratio_contraction_all_max':[i/100 for i in range(0,41,2)],
            'ankle_augmented':[i/100 for i in range(0,21,1)],
            'ankle_hip_augmented':[i/100 for i in range(0,31,1)]}}
    families={check:{key:sorted(values) for key,values in choices.items()} for check,choices in families.items()}
    write_json(out/'plan.json',{'status':'exploratory_reused_data','base_plan_sha256':sha256(ROOT/'configs/c_rule_research_v2_plan.json'),
        'config_sha256':sha256(ROOT/'docs/C/evidence/research/selected_config.json'),'families_and_grids':families,
        'personalization':'First two author-confirmed correct repetitions per person/camera are calibration references and excluded from query metrics. This requires labeled personal references, not zero-shot inference.',
        'selection':'Calibration FP, TP, false-pass, coverage, band width; no reused-test choice',
        'lopo':'Each person contributes query predictions using thresholds chosen without that person; personal reference samples still required for personalized mode. All people already examined.'})
    reps,sources=_prepare(ROOT/'data/public/rehab26',list(PEOPLE),'post_hoc_development')
    rows=extract(reps,config)
    refs,ref_ids=references(rows)
    write_json(out/'features.json',rows)
    write_json(out/'sources.json',sources)
    write_json(out/'personal_references.json',[{'person':key[0],'camera':key[1],**value} for key,value in sorted(refs.items())])
    results={}; predictions=[]
    for check,choices in families.items():
        for family,grid in choices.items():
            eligible=[r for r in rows if r['check']==check and (family!='personal_excursion' or r['rep_id'] not in ref_ids)]
            train=[r for r in eligible if r['person'] in CALIBRATION]
            test=[r for r in eligible if r['person'] not in CALIBRATION]
            winner,trials=select(train,family,grid,refs)
            key=check+'/'+family
            selected_predictions=[judge(r,family,winner['low'],winner['high'],refs) for r in test]
            folds=[]; oof_rows=[]; oof_predictions=[]
            for person in PEOPLE:
                support=[r for r in eligible if r['person']!=person]
                queries=[r for r in eligible if r['person']==person]
                selected,_=select(support,family,grid,refs)
                values=[judge(r,family,selected['low'],selected['high'],refs) for r in queries]
                folds.append({'person':person,'low':selected['low'],'high':selected['high'],**metrics(queries,values)})
                oof_rows.extend(queries);oof_predictions.extend(values)
            results[key]={'selected':winner,'reused_test':metrics(test,selected_predictions),
                'matched_baseline':metrics(test,[r['baseline_prediction'] for r in test]),
                'lopo_exploratory':metrics(oof_rows,oof_predictions),'folds':folds,'trials':trials}
            predictions.extend({'family':family,'person':r['person'],'rep_id':r['rep_id'],
                                'truth':r['truth'],'prediction':p,'baseline':r['baseline_prediction']} for r,p in zip(test,selected_predictions))
            print(json.dumps({'family':key,'selected_bounds':[winner['low'],winner['high']],
                              'reused_test':results[key]['reused_test'],'lopo':results[key]['lopo_exploratory']}),flush=True)
    write_json(out/'report.json',results)
    write_json(out/'predictions.json',predictions)


if __name__=='__main__':
    main()
