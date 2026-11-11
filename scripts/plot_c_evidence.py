"""Standalone scientific plots of measured C evidence; no simulated latency claims."""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

root=Path(__file__).resolve().parents[1]
evidence=root/"docs/C/evidence"
def read(path): return json.loads((evidence/path).read_text(encoding="utf-8"))
study=read("research/study_report.json")
cold=read("feedback/cold_report.json"); warm=read("feedback/warm_report.json")
soak=read("soak_20min.json")
plt.rcParams.update({"font.size":10,"axes.spines.top":False,"axes.spines.right":False})
fig,axes=plt.subplots(1,3,figsize=(14,4.6),layout="constrained")
checks=("squat_depth","squat_knee_alignment")
for offset,field,label,color in ((-.18,"coverage","Coverage","#4775B4"),(.18,"operational_error_recall","Error recall incl. abstention","#D97541")):
    values=[study["conditions"]["calibrated_test"]["by_check"][c][field] for c in checks]
    bars=axes[0].bar(np.arange(2)+offset,values,.35,label=label,color=color)
    axes[0].bar_label(bars,fmt="%.2f",padding=3)
axes[0].set(xticks=[0,1],xticklabels=["Depth (n=36)","Knee alignment (n=37)"],ylim=(0,1.16),title="Held-out: 3 participants")
axes[0].legend(loc="upper left",bbox_to_anchor=(0,-.13),frameon=False,fontsize=8)
for offset,values,label,color in ((-.18,[cold["latency_ms"][c]["p95"] for c in ("text","voice")],"Cold process","#707E8E"),
        (.18,[warm["channels"][c]["request_to_execution_ms"]["p95"] for c in ("text","voice")],"Warm executor","#2D927E")):
    bars=axes[1].bar(np.arange(2)+offset,values,.35,label=label,color=color)
    axes[1].bar_label(bars,fmt="%.0f",padding=3)
axes[1].set(xticks=[0,1],xticklabels=["Text displayed","Voice started"],ylabel="Request to execution P95 (ms)",title="Actual Windows delivery: n=10 each",ylim=(0,1600))
axes[1].legend(frameon=False)
samples=soak["memory_samples"]
axes[2].plot([r["elapsed_seconds"]/60 for r in samples],[r["working_set_bytes"]/1048576 for r in samples],color="#4775B4")
axes[2].set(xlabel="Wall-clock minutes",ylabel="Process working set (MiB)",title="C soak: 30 FPS / 36,000 frames",ylim=(0,40))
axes[2].text(.04,.1,f"400 / 400 final results\nProcess P95: {soak['process_latency_ms']['p95']:.2f} ms\nNo exceptions",transform=axes[2].transAxes)
fig.suptitle("MoveSight C 0.3.0 — engineering evidence and remaining algorithm gaps",fontsize=14)
fig.text(.01,-.02,"Conditional quality study with author rep bounds; not live A/B accuracy. Delivery is not physical audio onset. Soak uses synthetic A/B.",fontsize=9)
for extension in ("png","svg","pdf"):
    fig.savefig(evidence/("overview."+extension),dpi=170,bbox_inches="tight")
plt.close(fig)

# Retain concrete real-pose failure cases without redistributing video/data arrays.
rows=[json.loads(line) for line in (evidence/"research/calibrated_test/diagnostics.jsonl").read_text(encoding="utf-8").splitlines()]
chosen=[next(r for r in rows if r["check_id"]==check and r["truth"]=="fail" and r["prediction"]=="pass") for check in checks]
fig,axes=plt.subplots(1,2,figsize=(8,6),layout="constrained")
edges=((11,12),(11,13),(13,15),(12,14),(14,16),(11,23),(12,24),(23,24),(23,25),(25,27),(24,26),(26,28))
for ax,row in zip(axes,chosen):
    filename=f"{row['source_video_id']}_cam{row['camera']}_2d.npy"
    array=np.load(root/"data/public/rehab26/poses/mediapipe/ex6"/filename,mmap_mode="r",allow_pickle=False)
    frame=row["source_first_frame"]+(row["adapter_bottom_index"] or 0)
    xy=array[frame,:,:2]*[1080,1920]
    for a,b in edges: ax.plot(xy[[a,b],0],xy[[a,b],1],color="#637A94",lw=2)
    joints=list(range(11,17))+list(range(23,29))
    ax.scatter(xy[joints,0],xy[joints,1],s=20,c="#D97541")
    ax.set(xlim=(0,1080),ylim=(1920,0),aspect="equal",xlabel="pixel x",ylabel="pixel y",
        title=f"{row['check_id']}\nAuthor: fail / C: pass\n{row['source_video_id']}, cam{row['camera']}, frame {frame}")
fig.suptitle("Real false negatives retained for follow-up",fontsize=13)
fig.text(.02,-.02,"Source: REHAB26 author poses and labels. Geometry adapter bottom frame; this figure does not provide a new human annotation.",fontsize=8)
fig.savefig(evidence/"failure_examples.png",dpi=170,bbox_inches="tight")
plt.close(fig)
print(evidence/"overview.png")
