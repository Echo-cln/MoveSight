"""Inspect decoder dimensions against saved tkhd metadata within a 3 MB cap."""
import io
import json
import struct
import sys
import zipfile
from pathlib import Path
import av
from fetch_zip_members import RemoteZip


class MemberView(io.RawIOBase):
    def __init__(self,remote,base,size): self.remote,self.base,self.size,self.pos=remote,base,size,0
    def readable(self): return True
    def seekable(self): return True
    def tell(self): return self.pos
    def seek(self,offset,whence=0):
        position=offset if whence==0 else self.pos+offset if whence==1 else self.size+offset
        if not 0<=position<=self.size: raise ValueError("Invalid member seek")
        self.pos=position; return position
    def read(self,size=-1):
        size=min(self.size-self.pos,size if size>=0 else self.size)
        self.remote.seek(self.base+self.pos); data=self.remote.read(size); self.pos+=len(data); return data


def inspect(person="Petra",cam=1):
    member=f"videos/ex6/ex6_{person}_cam{cam}.mp4"
    with RemoteZip("https://zenodo.org/records/23018128/files/videos.zip?download=1",max_transfer_bytes=3_000_000) as remote,zipfile.ZipFile(remote) as archive:
        entry=archive.getinfo(member)
        if entry.compress_type!=zipfile.ZIP_STORED: raise ValueError("Stored member required")
        remote.seek(entry.header_offset); head=remote.read(30)
        name,extra=struct.unpack_from("<HH",head,26)
        base=entry.header_offset+30+name+extra
        with av.open(MemberView(remote,base,entry.file_size),format="mov",options={"probesize":"32768","analyzeduration":"0"}) as container:
            video=container.streams.video[0]
            result={"member":member,"codec":video.codec_context.name,"coded_width":video.codec_context.width,
                "coded_height":video.codec_context.height,"average_rate":str(video.average_rate),"frames":video.frames,
                "metadata":dict(video.metadata),"network_bytes":remote.transferred_bytes,
                "cap_bytes":3_000_000,"note":"Decoder metadata audit; avformat may read a bounded initial sample while probing"}
    return result


if __name__=="__main__":
    result=inspect(*(sys.argv[1:2] or ["Petra"]))
    out=Path("outputs/audit_dimensions"); out.mkdir(parents=True,exist_ok=True)
    (out/(Path(result["member"]).stem+".json")).write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))
