"""Read only MP4 metadata from a stored ZIP member; never download video payload."""
import argparse
import hashlib
import json
import struct
import zipfile
from pathlib import Path
from fetch_zip_members import RemoteZip


def boxes(data,start=0,end=None):
    end=len(data) if end is None else end
    while start+8<=end:
        size,kind=struct.unpack_from(">I4s",data,start)
        header=8
        if size==1:
            size=struct.unpack_from(">Q",data,start+8)[0]; header=16
        elif size==0:
            size=end-start
        if size<header or start+size>end: raise ValueError("Invalid MP4 metadata box")
        yield kind,data[start+header:start+size]
        start+=size


def read(url,member):
    with RemoteZip(url) as remote,zipfile.ZipFile(remote) as archive:
        info=archive.getinfo(member)
        if info.compress_type!=zipfile.ZIP_STORED:
            raise ValueError("Metadata-only reading requires an uncompressed ZIP member")
        remote.seek(info.header_offset)
        local=remote.read(30)
        name_len,extra_len=struct.unpack_from("<HH",local,26)
        base=info.header_offset+30+name_len+extra_len
        position=0; moov=None
        while position+8<=info.file_size:
            remote.seek(base+position)
            size,kind=struct.unpack(">I4s",remote.read(8)); header=8
            if size==1:
                size=struct.unpack(">Q",remote.read(8))[0]; header=16
            elif size==0: size=info.file_size-position
            if size<header or position+size>info.file_size: raise ValueError("Invalid MP4 box length")
            if kind==b"moov":
                if size>4*1024*1024: raise ValueError("Metadata exceeds the small-download limit")
                moov=remote.read(size-header); break
            position+=size  # skip mdat without fetching it
        if moov is None: raise ValueError("Missing movie metadata")
        tracks=[]
        for kind,payload in boxes(moov):
            if kind!=b"trak": continue
            for child,body in boxes(payload):
                if child==b"tkhd":
                    width,height=struct.unpack(">II",body[-8:])
                    if width and height: tracks.append({"width":width/65536,"height":height/65536})
        if len(tracks)!=1: raise ValueError("Expected exactly one video track")
        return {"source_url":url,"member":member,"width":int(tracks[0]["width"]),
                "height":int(tracks[0]["height"]),"metadata_bytes":len(moov),
                "metadata_sha256":hashlib.sha256(moov).hexdigest(),"video_payload_downloaded":False,
                "dimensions_source":"MP4 tkhd video-track display dimensions"}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url",required=True); p.add_argument("--member",required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args(); result=read(a.url,a.member)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))
