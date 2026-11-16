"""Model-label provenance and denominator failures must not inflate evaluation."""
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import sys
import tempfile
import unittest

sys.path.append(str(Path(__file__).resolve().parents[1]/'scripts'))
from review_c_annotations import agreement, validate_annotations, validate_dimension_metadata
from c_research_integrity import normalized_digest, verify_pre_download_lock, verify_execution_lock


def fixture():
    manifest={'protocol':'model-visual-projection-v1','clips':[{'clip_id':'x',
        'checks':['pushup_range'],'first':10,'last':14,'frame_count':5,
        'pose_file':'unused.npy','pose_sha256':'unused','pages':[
            {'path':'one.png','first_frame':10,'last_frame':12,'sha256':'bad'},
            {'path':'two.png','first_frame':13,'last_frame':14,'sha256':'bad'}]}]}
    labels={'protocol':'model-visual-projection-v1','origin':'model_visual_annotation',
        'evaluation_type':'synthetic_proxy','annotations':[{'clip_id':'x',
        'check_id':'pushup_range','verdict':'unknown','confidence':'high',
        'rationale':'Overlapping joints','uncertainty':'No usable elbow projection',
        'evidence_frames':[11,13],'reviewed_pages':['one.png','two.png']}]}
    return manifest,labels


class AnnotationIntegrityTests(unittest.TestCase):
    def test_complete_unknown_is_a_record_not_missing_label(self):
        manifest,labels=fixture()
        self.assertEqual(set(validate_annotations(manifest,labels,Path('.'),verify_files=False)),{'x'})
        labels['annotations']=[]
        with self.assertRaisesRegex(ValueError,'Missing annotation'):
            validate_annotations(manifest,labels,Path('.'),verify_files=False)

    def test_duplicate_slots_and_fabricated_source_are_rejected(self):
        for mutate in (lambda a:a['annotations'].append(deepcopy(a['annotations'][0])),
                       lambda a:a.update(origin='original_physiotherapist'),
                       lambda a:a.update(evaluation_type='real_gt')):
            manifest,labels=fixture();mutate(labels)
            with self.assertRaises(ValueError):
                validate_annotations(manifest,labels,Path('.'),verify_files=False)

    def test_evidence_cannot_escape_rep_interval(self):
        manifest,labels=fixture();labels['annotations'][0]['evidence_frames']=[9]
        with self.assertRaisesRegex(ValueError,'outside source'):
            validate_annotations(manifest,labels,Path('.'),verify_files=False)

    def test_skipped_review_page_or_missing_source_frame_fails(self):
        manifest,labels=fixture();labels['annotations'][0]['reviewed_pages']=['one.png']
        with self.assertRaisesRegex(ValueError,'All source-frame'):
            validate_annotations(manifest,labels,Path('.'),verify_files=False)
        manifest,labels=fixture();manifest['clips'][0]['pages'][1]['first_frame']=14
        with self.assertRaisesRegex(ValueError,'missing/overlapping'):
            validate_annotations(manifest,labels,Path('.'),verify_files=False)

    def test_changed_review_image_is_rejected(self):
        manifest,labels=fixture()
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'one.png').write_bytes(b'changed image')
            with self.assertRaisesRegex(ValueError,'page hash mismatch'):
                validate_annotations(manifest,labels,root)

    def test_unknowns_do_not_inflate_agreement_or_error_recall(self):
        report=agreement([{'reference':a,'prediction':b} for a,b in
            [('fail','fail'),('fail','unknown'),('pass','pass'),('unknown','pass')]])
        self.assertEqual(report['selective_agreement'],1)
        self.assertEqual(report['error_recall_vs_model_reference'],.5)
        self.assertEqual(report['coverage_on_decided_reference'],2/3)
        self.assertEqual(report['unknown_reference_rule_decisions'],1)

    def test_no_errors_means_unmeasured_recall_not_perfect(self):
        report=agreement([{'reference':'pass','prediction':'pass'}])
        self.assertIsNone(report['error_recall_vs_model_reference'])

    def test_dimension_metadata_must_be_bound(self):
        with self.assertRaisesRegex(ValueError,'must be bound'):
            validate_dimension_metadata({'metadata_file':'not-used.json'})

    def test_changed_dimensions_cannot_reuse_frozen_labels(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'metadata.json';path.write_text('{"width":1080,"height":1920}')
            clip={'metadata_file':str(path),'metadata_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                  'metadata_dimensions':{'width':1080,'height':1920}}
            validate_dimension_metadata(clip)
            clip['metadata_dimensions']['width']=1920
            with self.assertRaisesRegex(ValueError,'values mismatch'): validate_dimension_metadata(clip)
            clip['metadata_dimensions']['width']=1080
            path.write_text('{"width":1920,"height":1080}')
            with self.assertRaisesRegex(ValueError,'hash mismatch'): validate_dimension_metadata(clip)

    def test_pre_download_lock_rejects_code_changes_but_allows_git_line_endings(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);frozen=root/'transfer_frozen_inputs';frozen.mkdir()
            original=b'value = 1\r\n';(frozen/'rules.py').write_bytes(original)
            (root/'rules.py').write_bytes(original.replace(b'\r\n',b'\n'))
            path=root/'lock.json';path.write_text(json.dumps({'hashes':{'rules.py':hashlib.sha256(original).hexdigest()}}))
            self.assertEqual(verify_pre_download_lock(path,root),1)
            (root/'rules.py').write_text('value = 2\n')
            with self.assertRaisesRegex(ValueError,'source changed'): verify_pre_download_lock(path,root)

    def test_pre_download_lock_rejects_changed_historical_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);frozen=root/'transfer_frozen_inputs';frozen.mkdir()
            (frozen/'rules.py').write_text('changed')
            path=root/'lock.json';path.write_text(json.dumps({'hashes':{'rules.py':'0'*64}}))
            with self.assertRaisesRegex(ValueError,'snapshot does not match'): verify_pre_download_lock(path,root)

    def test_execution_lock_binds_adapter_and_effective_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);code=root/'probe.py';code.write_text('threshold = 0.4\n')
            path=root/'lock.json';path.write_text(json.dumps({'effective_rule_settings':{'minimum':3},
                'source_normalized_lf_sha256':{'probe.py':normalized_digest(code)}}))
            self.assertEqual(verify_execution_lock(path,{'minimum':3},root),1)
            with self.assertRaisesRegex(ValueError,'settings changed'): verify_execution_lock(path,{'minimum':1},root)
            code.write_text('threshold = 0.2\n')
            with self.assertRaisesRegex(ValueError,'executable source changed'): verify_execution_lock(path,{'minimum':3},root)


if __name__=='__main__':
    unittest.main()
