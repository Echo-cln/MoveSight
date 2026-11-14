"""Fail-closed source locks for the fixed REHAB24 transfer reproduction."""
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def normalized_digest(path):
    # Git may check out LF as CRLF. Only line-ending differences are ignored.
    return hashlib.sha256(Path(path).read_bytes().replace(b'\r\n',b'\n')).hexdigest()


def verify_pre_download_lock(path, root=ROOT):
    path=Path(path);root=Path(root).resolve()
    lock=json.loads(path.read_text(encoding='utf-8'))
    names=[Path(name).name for name in lock['hashes']]
    if len(names)!=len(set(names)):
        raise ValueError('Ambiguous frozen source names')
    for name,expected in lock['hashes'].items():
        snapshot=path.parent/'transfer_frozen_inputs'/Path(name).name
        if hashlib.sha256(snapshot.read_bytes()).hexdigest()!=expected:
            raise ValueError('Historical source snapshot does not match pre-download lock: '+name)
        current=(root/name).resolve()
        if not current.is_relative_to(root):
            raise ValueError('Source lock path escapes project')
        if not current.exists() and name=='outputs/c_rules_v2_candidates_scale/report.json':
            current=path.parent/'candidate_study/report.json'
        if normalized_digest(current)!=normalized_digest(snapshot):
            raise ValueError('Pre-download source changed: '+name)
    return len(lock['hashes'])


def verify_execution_lock(path, settings, root=ROOT):
    root=Path(root).resolve();lock=json.loads(Path(path).read_text(encoding='utf-8'))
    if lock['effective_rule_settings']!=settings:
        raise ValueError('Effective transfer settings changed')
    for name,expected in lock['source_normalized_lf_sha256'].items():
        current=(root/name).resolve()
        if not current.is_relative_to(root) or normalized_digest(current)!=expected:
            raise ValueError('Transfer executable source changed: '+name)
    return len(lock['source_normalized_lf_sha256'])
