"""D's loopback HTTP bridge. Offline diagnostics only; no live session claims."""
from dataclasses import asdict
from pathlib import Path
from typing import Literal
import json

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from movesight.contracts.models import SCHEMA_VERSION


class DiagnosticRequest(BaseModel):
    exercise: Literal['squat', 'pushup']
    scenario: Literal['complete', 'shallow', 'stop_midway'] = 'complete'


def run_bc_diagnostic(request: DiagnosticRequest) -> dict:
    """Run existing B and C using their declared synthetic offline fixture.

    The JSON round trip matches the canonical B-to-C handoff script. Safe C
    configuration remains the default; no fake delivery acknowledgements.
    """
    from movesight.motion.synthetic import demo_context, demo_poses
    from movesight.motion.replay import replay_rows
    from movesight.coaching.config import CoachingConfig
    from movesight.coaching.demo import execute_stream

    context = demo_context(request.exercise)
    config = CoachingConfig()
    rows = json.loads(json.dumps(list(replay_rows(
        demo_poses(context, request.scenario), context, config.to_dict(), synthetic=True
    )), allow_nan=False))
    result = execute_stream(rows, fake_delivery=False)
    closed = [r for r in result['reps'] if r.event_type == 'rep.closed']
    final = [q for q in result['qualities'] if q.stage == 'final']
    return {
        'schema_version': SCHEMA_VERSION, 'synthetic': True,
        'source': 'B synthetic PoseFrame fixture', 'exercise': request.exercise,
        'scenario': request.scenario, 'actual_audio_played': False,
        'counts': {status: sum(r.status == status for r in closed)
                   for status in ('completed', 'incomplete', 'aborted')},
        'rep_events': [asdict(r) for r in result['reps']],
        'final_quality': [asdict(q) for q in final],
        'feedback_events': [asdict(f) for f in result['feedbacks']],
    }


def create_app(web_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title='MoveSight D local service', version='0.1.0')

    @app.get('/api/v1/capabilities')
    def capabilities():
        return {'service': 'movesight-d', 'schema_version': SCHEMA_VERSION,
                'live': False, 'recording': False, 'persistence': False,
                'diagnostics': ['bc_synthetic'],
                'exercise_ids': ['squat', 'pushup'], 'candidate_experimental': True}

    @app.post('/api/v1/diagnostics/bc')
    def diagnostic(request: DiagnosticRequest):
        try:
            return run_bc_diagnostic(request)
        except Exception as exc:
            # Local diagnostic output reports failure, never fabricates success.
            raise HTTPException(status_code=503, detail=f'BC diagnostic failed: {type(exc).__name__}') from exc

    directory = web_dir or Path(__file__).resolve().parents[3] / 'web'
    app.mount('/', StaticFiles(directory=directory, html=True), name='web')
    return app


app = create_app()
