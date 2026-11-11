"""One-to-one feedback timing evaluation; request and delivery are distinct.

Targets describe desired requests on source media time. Actual delivery latency
uses monotonic request/ack/frame timestamps. Supplying no targets leaves
precision/recall undefined, rather than claiming all requests were correct.
"""
import csv
from dataclasses import dataclass, fields
from pathlib import Path
from movesight.contracts.models import FeedbackAck, FeedbackEvent, FrameMeta, QualityEvent
from movesight.contracts.validation import validate
from .io import decode, loads, write_json


@dataclass(frozen=True)
class FeedbackTarget:
    label_id: str
    session_id: str
    set_id: str
    context_rev: int
    template_id: str
    channel: str
    start_ms: int
    end_ms: int

    def __post_init__(self):
        if not all(type(v) is str and v for v in (self.label_id,self.session_id,self.set_id,self.template_id)):
            raise ValueError("Target identities must be nonempty strings")
        if self.channel not in ("text","voice"): raise ValueError("Invalid target channel")
        if any(type(v) is not int for v in (self.context_rev,self.start_ms,self.end_ms)) or self.context_rev<0 or not 0<=self.start_ms<self.end_ms:
            raise ValueError("Invalid target revision/half-open media interval")


def _ratio(a,b): return a/b if b else None


def _distribution(values):
    ordered=sorted(values)
    def quantile(p):
        if not ordered: return None
        at=(len(ordered)-1)*p; i=int(at)
        return ordered[i] if i+1==len(ordered) else ordered[i]+(at-i)*(ordered[i+1]-ordered[i])
    return {"n":len(values),"p50":quantile(.5),"p95":quantile(.95),"max":max(values) if values else None}


def _unique(events,cls):
    seen={}
    for event in events:
        if type(event) is not cls: raise ValueError("Expected canonical "+cls.__name__)
        validate(event)
        key=event.meta.event_id
        if key in seen and seen[key]!=event: raise ValueError("Conflicting event ID")
        seen[key]=event
    return list(seen.values())


def _scope(meta): return (meta.session_id,meta.set_id,meta.context_rev)


def evaluate_feedback(requests,acknowledgements,targets=None,*,tolerance_ms=500,exposure_ms=None,frames=(),quality_events=None):
    if type(tolerance_ms) is not int or tolerance_ms<0: raise ValueError("Nonnegative integer tolerance required")
    if exposure_ms is not None and (type(exposure_ms) is not int or exposure_ms<=0): raise ValueError("Positive labeled exposure required")
    requests=_unique(requests,FeedbackEvent); acks=_unique(acknowledgements,FeedbackAck)
    if any(r.meta.producer!="coaching" for r in requests) or any(a.meta.producer!="application" for a in acks):
        raise ValueError("Invalid feedback/ACK producer")
    if {r.meta.event_id for r in requests}&{a.meta.event_id for a in acks}:
        raise ValueError("Event ID reused across request and ACK")
    by_id={r.feedback_id:r for r in requests}
    if len(by_id)!=len(requests): raise ValueError("Feedback ID reused")
    qualities=None if quality_events is None else {q.meta.event_id:q for q in _unique(quality_events,QualityEvent)}
    evidence=[]
    if qualities is not None:
        if set(qualities)&{e.meta.event_id for e in (*requests,*acks)}:
            raise ValueError("Event ID reused across quality and feedback")
        for request in requests:
            for source_id in request.source_event_ids:
                quality=qualities.get(source_id)
                if quality is None: raise ValueError("Missing source quality event")
                if quality.meta.producer!="coaching" or _scope(quality.meta)!=_scope(request.meta) or quality.rep_id!=request.rep_id:
                    raise ValueError("Source quality scope/rep mismatch")
                if quality.meta.source_t_ms!=request.meta.source_t_ms or quality.meta.emitted_mono_ns>request.meta.emitted_mono_ns:
                    raise ValueError("Source quality time mismatch")
                windows=[]
                for check in quality.checks:
                    if check.verdict=="unknown": continue
                    if check.end_ms<=check.start_ms or check.end_ms-1>quality.meta.source_t_ms:
                        raise ValueError("Quality evidence extends beyond source media time")
                    windows.append({"check_id":check.check_id,"verdict":check.verdict,"start_ms":check.start_ms,
                        "end_ms":check.end_ms,"evidence_span_ms":check.end_ms-1-check.start_ms,
                        "last_evidence_to_quality_source_ms":quality.meta.source_t_ms-(check.end_ms-1)})
                evidence.append({"feedback_id":request.feedback_id,"quality_event_id":source_id,
                    "quality_to_request_monotonic_ms":(request.meta.emitted_mono_ns-quality.meta.emitted_mono_ns)/1e6,
                    "source_quality_check_windows":windows})
    source_frames={}
    for frame in frames:
        if type(frame) is not FrameMeta: raise ValueError("Expected canonical frame metadata")
        validate(frame); key=(frame.session_id,frame.frame_id)
        if key in source_frames and source_frames[key]!=frame: raise ValueError("Frame identity conflict")
        source_frames[key]=frame
    histories={}; observations={}; late=0
    for ack in acks:
        request=by_id.get(ack.feedback_id)
        if request is None: raise ValueError("ACK refers to unknown feedback")
        if _scope(ack.meta)!=_scope(request.meta) or ack.channel not in request.channels: raise ValueError("ACK scope/channel mismatch")
        allowed={"displayed","cancelled","failed"} if ack.channel=="text" else {"started","completed","cancelled","failed"}
        if ack.status not in allowed or (ack.status in ("cancelled","failed") and not ack.reason_code):
            raise ValueError("Invalid channel status or missing failure reason")
        if not request.meta.emitted_mono_ns<=ack.delivered_mono_ns<=ack.meta.emitted_mono_ns: raise ValueError("ACK clock precedes request")
        key=(ack.feedback_id,ack.channel)
        sequence=histories.setdefault(key,[])
        if any((a.status,a.delivered_mono_ns)==(ack.status,ack.delivered_mono_ns) for a in sequence): continue
        if sequence and (sequence[-1].status in ("completed","displayed","cancelled","failed") or ack.delivered_mono_ns<sequence[-1].delivered_mono_ns):
            raise ValueError("Invalid ACK lifecycle or reversed delivery clock")
        if ack.status=="completed" and (not sequence or sequence[-1].status!="started"): raise ValueError("Completed before started")
        if ack.status in ("started","displayed"):
            if sequence: raise ValueError("Duplicate start/display")
            observations[key]=ack
            late+=ack.delivered_mono_ns>=request.meta.emitted_mono_ns+request.ttl_ms*1_000_000
        sequence.append(ack)
    target_list=list(targets) if targets is not None else None
    if target_list is not None:
        if any(type(t) is not FeedbackTarget for t in target_list): raise ValueError("Expected FeedbackTarget")
        if len({t.label_id for t in target_list})!=len(target_list): raise ValueError("Duplicate target label ID")
    channels={}; all_matches=[]
    for channel in ("text","voice"):
        predictions=[r for r in requests if channel in r.channels]
        labels=[t for t in target_list if t.channel==channel] if target_list is not None else []
        edges={}
        for i,target in enumerate(labels):
            possible=[j for j,r in enumerate(predictions) if _scope(r.meta)==(target.session_id,target.set_id,target.context_rev)
                and r.template_id==target.template_id and target.start_ms-tolerance_ms<=r.meta.source_t_ms<target.end_ms+tolerance_ms]
            edges[i]=sorted(possible,key=lambda j:abs(predictions[j].meta.source_t_ms-(target.start_ms+target.end_ms)/2))
        # Maximum-cardinality bipartite matching, not greedy nearest matching.
        # This prevents two requests from claiming the same desired event.
        owner={}
        def augment(label):
            # Explicit DFS stack: a valid long overlap chain must not depend on
            # Python's recursion limit. Each occupied edge remembers its parent
            # so the alternating path can be reversed when a free request is found.
            stack=[(label,iter(edges[label]))]
            visited=set(); parents={}
            while stack:
                current,neighbors=stack[-1]
                pred=next(neighbors,None)
                if pred is None:
                    stack.pop(); continue
                if pred in visited: continue
                visited.add(pred)
                if pred not in owner:
                    owner[pred]=current
                    while current in parents:
                        parent,occupied=parents[current]
                        owner[occupied]=parent
                        current=parent
                    return True
                displaced=owner[pred]
                parents[displaced]=(current,pred)
                stack.append((displaced,iter(edges[displaced])))
            return False
        for i in sorted(edges,key=lambda k:(len(edges[k]),labels[k].label_id)): augment(i)
        pairs=[{"feedback_id":predictions[j].feedback_id,"channel":channel,"label_id":labels[i].label_id,
                "source_t_ms":predictions[j].meta.source_t_ms} for j,i in sorted(owner.items())]
        all_matches.extend(pairs)
        latency=[]; capture_latency=[]; capture_request=[]; delivered=0
        for request in predictions:
            source=source_frames.get((request.meta.session_id,request.source_frame_id))
            if source is not None:
                if source.t_ms!=request.meta.source_t_ms: raise ValueError("Source frame media time differs from request")
                if source.captured_mono_ns>request.meta.emitted_mono_ns: raise ValueError("Source capture is after request emission")
                capture_request.append((request.meta.emitted_mono_ns-source.captured_mono_ns)/1e6)
            ack=observations.get((request.feedback_id,channel))
            if ack:
                delivered+=1
                latency.append((ack.delivered_mono_ns-request.meta.emitted_mono_ns)/1e6)
                if source is not None: capture_latency.append((ack.delivered_mono_ns-source.captured_mono_ns)/1e6)
        tp=len(pairs); fp=len(predictions)-tp; fn=len(labels)-tp
        channels[channel]={"requests":len(predictions),"actually_started_or_displayed":delivered,
            "without_execution_receipt":len(predictions)-delivered,
            "request_to_execution_ms":_distribution(latency),"source_capture_to_request_ms":_distribution(capture_request),
            "source_capture_to_execution_ms":_distribution(capture_latency),
            "matching":None if target_list is None else {"tp":tp,"fp":fp,"fn":fn,
                "precision":_ratio(tp,tp+fp),"recall":_ratio(tp,tp+fn),"f1":_ratio(2*tp,2*tp+fp+fn),
                "false_requests_per_labeled_minute":fp/(exposure_ms/60000) if exposure_ms else None},
            "cancelled_after_start":sum(any(a.status=="started" for a in seq) and seq[-1].status=="cancelled"
                for (fid,ch),seq in histories.items() if ch==channel)}
    return {"channels":channels,"matches":all_matches,"executed_after_ttl":late,"source_evidence":evidence if qualities is not None else None,
        "tolerance_ms":tolerance_ms,"labeled_exposure_ms":exposure_ms,
        "matching_definition":"one-to-one maximum cardinality; scope+template+channel; source_t_ms in expanded half-open desired-request interval",
        "latency_definition":"same-machine monotonic clocks; displayed/started only, completed is not onset",
        "evidence_timing_definition":"source-quality check windows on media time; end_ms is exclusive; end_ms-1 is the last evidence millisecond. All decided checks are listed, not an inferred template-to-check mapping. Waiting includes remaining phase/rep time; it is not wall-clock latency.",
        "limitations":["request matching measures source association, not physical speech timing",
            "camera latency requires genuine capture timestamps; offline/synthetic times are not real camera latency",
            "targets and labeled exposure must cover the entire evaluated request population"]}


def evaluate_feedback_files(request_path,ack_path,output_dir,*,labels_path=None,tolerance_ms=500,exposure_ms=None,frames_path=None,quality_path=None):
    def read(path,cls):
        return [decode(cls,loads(line)) for line in Path(path).read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    targets=None
    if labels_path is not None:
        with Path(labels_path).open(encoding="utf-8-sig",newline="") as stream:
            targets=[]
            reader=csv.DictReader(stream)
            expected={field.name for field in fields(FeedbackTarget)}
            header=reader.fieldnames
            if header is None or len(header)!=len(expected) or set(header)!=expected:
                raise ValueError("Invalid feedback target CSV header")
            for row in reader:
                if None in row or any(value is None for value in row.values()):
                    raise ValueError(f"Feedback target CSV row {reader.line_num} has an invalid column count")
                try:
                    targets.append(FeedbackTarget(**{**row,**{key:int(row[key]) for key in ("context_rev","start_ms","end_ms")}}))
                except (TypeError,ValueError) as error:
                    raise ValueError(f"Invalid feedback target CSV row {reader.line_num}: {error}") from error
    result=evaluate_feedback(read(request_path,FeedbackEvent),read(ack_path,FeedbackAck),targets,
        tolerance_ms=tolerance_ms,exposure_ms=exposure_ms,frames=read(frames_path,FrameMeta) if frames_path else (),
        quality_events=read(quality_path,QualityEvent) if quality_path is not None else None)
    out=Path(output_dir)
    if out.exists() and any(out.iterdir()): raise ValueError("Choose a fresh feedback evaluation directory")
    write_json(out/"metrics.json",result)
    return result
