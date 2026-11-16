"""Replay candidate settings through the actual canonical C engine."""
import argparse
import csv
from dataclasses import replace
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from movesight.coaching.config import load_config
from movesight.coaching.evaluation import evaluate_csv
from movesight.coaching.io import write_json
from movesight.coaching.public_sample import COLUMNS, assess_reps, sha256, write_csv
from movesight.coaching.research import _prepare


def read_rows(path):
    with path.open(encoding='utf-8-sig',newline='') as handle:
        return list(csv.DictReader(handle))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--study',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args();out=args.out
    out.mkdir(parents=True,exist_ok=False)
    baseline=load_config(ROOT/'docs/C/evidence/research/selected_config.json')
    refs=json.loads((args.study/'personal_references.json').read_text())
    study=json.loads((args.study/'report.json').read_text())
    bounds=study['squat_depth/personal_excursion']['selected']
    write_json(out/'plan.json',{'scope':'Actual engine, exploratory reuse, labeled personal references excluded from both baseline/candidate queries',
        'study_report_sha256':sha256(args.study/'report.json'),'selected_depth_deficit_bounds':[bounds['low'],bounds['high']],
        'knee_change':'Require absence of a sustained intermediate deviation before pass; no new fail trigger',
        'datasets_have_no_new_independent_people':True})
    reps,sources=_prepare(ROOT/'data/public/rehab26',['Petra','Terka','Honza','Mima','Vasil'],'reused_development')
    reference_ids={identity for item in refs for identity in item['source_rep_ids']}
    reference_lookup={(r['person'],r['camera']):r for r in refs}
    predictions={'baseline':[],'candidate':[]};labels={'baseline':[],'candidate':[]}
    config_records=[]
    for variant in ('baseline','candidate'):
        for person in ('Petra','Terka','Honza','Mima','Vasil'):
            for camera in (1,3):
                selected=[r for r in reps if r.person==person and r.camera==camera and
                          (r.check!='squat_depth' or r.identity not in reference_ids)]
                ref=reference_lookup[(person,camera)]
                reference_reps=[r for r in reps if r.identity in ref['source_rep_ids']]
                views={r.view for r in reference_reps}
                if len(views)!=1:
                    raise ValueError('Personal references differ in observed side')
                meta=reference_reps[0].samples[0][0].meta
                cfg=baseline
                if variant=='candidate':
                    cfg=replace(baseline,config_version=f'c-v2-personal-{person}-cam{camera}',
                        rules=replace(baseline.rules,squat_depth_mode='personal_excursion',
                            squat_depth_reference_ratio=ref['excursion'],
                            squat_depth_reference_id=';'.join(ref['source_rep_ids']),
                            squat_depth_reference_view=next(iter(views)),
                            squat_depth_reference_aspect_ratio=meta.width/meta.height,
                            squat_depth_deficit_pass_max=bounds['low'],squat_depth_deficit_fail_min=bounds['high'],
                            squat_knee_conservative_pass=True))
                directory=out/variant/f'{person}_cam{camera}'
                assess_reps(selected,cfg,directory,provenance=sources,export_trace=False)
                for name,target in (('predictions',predictions),('labels',labels)):
                    rows=read_rows(directory/(name+'.csv'))
                    for row in rows:
                        row['split']='reused_calibration' if person in ('Petra','Terka') else 'reused_test'
                    target[variant].extend(rows)
                if variant=='candidate':
                    config_records.append({'person':person,'camera':camera,'reference_ids':ref['source_rep_ids'],
                        'config_hash':cfg.digest(),'config':cfg.to_dict()})
        print('Engine replay completed: '+variant,flush=True)
    report={}
    for variant in ('baseline','candidate'):
        report[variant]={}
        for split in ('reused_calibration','reused_test'):
            directory=out/variant/split;directory.mkdir()
            truth=[r for r in labels[variant] if r['split']==split]
            preds=[r for r in predictions[variant] if r['split']==split]
            assert not any(r['rep_id'] in reference_ids and r['check_id']=='squat_depth' for r in truth)
            write_csv(directory/'labels.csv',truth,COLUMNS)
            write_csv(directory/'predictions.csv',preds,COLUMNS)
            report[variant][split]=evaluate_csv(directory/'predictions.csv',directory/'labels.csv',directory/'evaluation')['by_check']
    write_json(out/'reference_configs.json',config_records)
    write_json(out/'report.json',report)
    print(json.dumps({variant:report[variant]['reused_test'] for variant in report}),flush=True)


if __name__=='__main__':
    main()
