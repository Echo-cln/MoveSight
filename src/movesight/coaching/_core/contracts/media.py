"""Explicit source-media to encoded-PTS mapping; no invented interpolation.

Every distinct source frame covers at most source_frame_duration_ms. Duplicate
encoded frames extend its PTS cell, never its source-time coverage. Frame holes
remain gaps. Quantization error is the maximum source-cell boundary overshoot
of requested endpoints, NOT measured audio/video synchronization error.
"""
from .reference import MediaGap, PlaybackRange, PlaybackSegment
from .validation import integer, require, validate


def resolve_interval(rows, start_ms, end_ms, *, recording_id,
                     source_frame_duration_ms, video_frame_duration_ms,
                     max_mapping_error_ms=50):
    integer(start_ms,"start_ms"); integer(end_ms,"end_ms")
    integer(source_frame_duration_ms,"source_frame_duration_ms",1)
    integer(video_frame_duration_ms,"video_frame_duration_ms",1)
    integer(max_mapping_error_ms,"max_mapping_error_ms")
    require(start_ms < end_ms,"INVALID_PLAYBACK_RANGE")
    groups=[]
    previous=None
    for row in rows:
        validate(row)
        require(row.recording_id==recording_id,"RECORDING_ID_MISMATCH")
        if previous:
            require(row.video_pts_ms>previous.video_pts_ms and row.video_frame_index>previous.video_frame_index,
                    "NON_MONOTONIC_VIDEO_INDEX")
            if row.source_frame_id==previous.source_frame_id:
                require(row.source_t_ms==previous.source_t_ms and row.is_duplicate,"INVALID_DUPLICATE_FRAME")
                groups[-1].append(row)
                previous=row
                continue
            require(row.source_frame_id>previous.source_frame_id and row.source_t_ms>previous.source_t_ms,
                    "NON_MONOTONIC_SOURCE_INDEX")
        require(not row.is_duplicate,"ORPHAN_DUPLICATE_FRAME")
        groups.append([row]); previous=row
    segments=[]; gaps=[]; cursor=start_ms
    for i,group in enumerate(groups):
        first,last=group[0],group[-1]
        cell_start=first.source_t_ms
        cell_end=cell_start+source_frame_duration_ms
        if i+1<len(groups):
            cell_end=min(cell_end,groups[i+1][0].source_t_ms)
        left,right=max(start_ms,cell_start),min(end_ms,cell_end)
        if left>=right:
            continue
        if cursor<left:
            reason="outside_recording" if not groups or cursor<groups[0][0].source_t_ms else "missing_frames"
            gaps.append(MediaGap(cursor,left,reason))
        error=max(left-cell_start,cell_end-right)
        if error>max_mapping_error_ms:
            gaps.append(MediaGap(left,right,"unmappable"))
        else:
            video_end=last.video_pts_ms+video_frame_duration_ms
            if i+1<len(groups):
                video_end=min(video_end,groups[i+1][0].video_pts_ms)
            segment=PlaybackSegment(left,right,first.video_pts_ms,video_end,
                                    first.video_frame_index,last.video_frame_index,error)
            if segments and segments[-1].source_end_ms==left and segments[-1].video_end_ms==segment.video_start_ms:
                old=segments.pop()
                segment=PlaybackSegment(old.source_start_ms,right,old.video_start_ms,segment.video_end_ms,
                                        old.first_video_frame_index,segment.last_video_frame_index,
                                        max(old.max_mapping_error_ms,error))
            segments.append(segment)
        cursor=right
    if cursor<end_ms:
        gaps.append(MediaGap(cursor,end_ms,"outside_recording"))
    result=PlaybackRange(recording_id,start_ms,end_ms,
                         "unavailable" if not segments else "partial" if gaps else "complete",
                         tuple(segments),tuple(gaps),max((s.max_mapping_error_ms for s in segments),default=None))
    return validate(result)
