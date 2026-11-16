"""Explicit synthetic A input for browser QA; B/C are the real implementations.

Run from the repo with Python 3.13. This is NOT a camera/model accuracy test.
Use one squat set / one target, left-side view and experimental rules to inspect
the completed attempt, two check results and saved skeleton playback.
"""
from dataclasses import replace
from pathlib import Path
from time import monotonic_ns, sleep
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"src"))
import numpy as np
from movesight.application.storage import Store
from movesight.application.server import LocalServer
from movesight.contracts import FramePacket, Landmark, ReadResult
from movesight.motion.synthetic import demo_context, synthetic_pose

ROWS={}
class SyntheticSource:
    def open(self,spec,sid,origin):
        self.sid,self.i=sid,0
        self.angles=[170]*10+[145]*6+[120]*6+[90]*8+[110]*5+[145]*4+[170]*6
    def read(self):
        sleep(.09)
        if self.i>=len(self.angles):
            return ReadResult("eof",None)
        context=replace(demo_context("squat"),session_id=self.sid)
        pose=synthetic_pose(self.angles[self.i],self.i*100,self.i,context)
        points=list(pose.landmarks)
        for shoulder,hip in ((11,23),(12,24)):
            h=points[hip]
            points[shoulder]=Landmark(h.x,h.y-.1,0.,1.,1.)
        pose=replace(pose,landmarks=tuple(points),meta=replace(pose.meta,captured_mono_ns=monotonic_ns()))
        ROWS[self.i]=pose
        self.i+=1
        return ReadResult("frame",FramePacket(pose.meta,np.full((pose.meta.height,pose.meta.width,3),32,dtype=np.uint8)))
    def close(self):
        pass

class SyntheticPose:
    def __init__(self,model,settings):
        self.settings=settings
    def process(self,frame):
        return replace(ROWS[frame.meta.frame_id],view=self.settings.view)
    def close(self):
        pass

def main():
    store=Store(ROOT.parent/"work/web-ui-fixture-data")
    if not store.uploads():
        store.add_upload("synthetic","合成骨架序列（仅联调，非真人视频）","uploads/synthetic.fixture")
    server=LocalServer(("127.0.0.1",8878),store,"unused",ROOT/"web",source_factory=SyntheticSource,
                       pose_factory=SyntheticPose,realtime=False,synthetic=True)
    try:
        print("Synthetic UI QA only: http://127.0.0.1:8878/",flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
        store.close()

if __name__=="__main__":
    main()
