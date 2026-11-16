"""Read selected public ZIP members with HTTP Range and verify each ZIP CRC.

Partial archive retrieval cannot verify the entire archive's published MD5.
The manifest explicitly records that limitation and each extracted SHA-256.
"""
import argparse
import hashlib
import http.client
import io
import json
import re
import time
import urllib.request
import zipfile
import zlib
from pathlib import Path


class RemoteZip(io.RawIOBase):
    def __init__(self,url,max_transfer_bytes=200_000_000,*,expected_archive_bytes=None):
        self.url=url
        self.transferred_bytes=0
        self.max_transfer_bytes=max_transfer_bytes
        if expected_archive_bytes is not None:
            if type(expected_archive_bytes) is not int or expected_archive_bytes<=0:
                raise ValueError("Expected archive size must be a positive integer from source metadata")
            start=max(0,expected_archive_bytes-65557)
            range_header=f"bytes={start}-{expected_archive_bytes-1}"
        else:
            range_header="bytes=-65557"
        response,data=self._request(range_header)
        match=re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)",response)
        if not match:
            raise OSError("Server did not return a bounded Content-Range")
        start,end,total=map(int,match.groups())
        if (total<=0 or start!=max(0,total-65557) or end!=total-1
                or len(data)!=end-start+1):
            raise OSError("Archive tail does not match the requested ZIP bytes")
        if expected_archive_bytes is not None and total!=expected_archive_bytes:
            raise OSError("Archive size changed from source metadata")
        self.size=total; self.position=0
        self.tail_start=start; self.tail=data

    def _request(self,range_header):
        for attempt in range(4):
            try:
                req=urllib.request.Request(self.url,headers={"Range":range_header,
                                                           "User-Agent":"MoveSight-research/0.3"})
                with urllib.request.urlopen(req,timeout=45) as response:
                    if response.status!=206:
                        raise OSError("Server must honor Range; refusing entire archive fallback")
                    chunks=[]
                    while True:
                        allowance=self.max_transfer_bytes-self.transferred_bytes
                        if allowance<=0: raise ValueError("Network download budget exhausted")
                        chunk=response.read(min(1024*1024,allowance))
                        self.transferred_bytes+=len(chunk)
                        if not chunk: break
                        chunks.append(chunk)
                    return response.headers.get("Content-Range",""),b"".join(chunks)
            except (OSError, http.client.IncompleteRead):
                if attempt==3: raise
                time.sleep(1)

    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.position
    def seek(self,offset,whence=0):
        self.position=offset if whence==0 else self.position+offset if whence==1 else self.size+offset
        if not 0<=self.position<=self.size: raise ValueError("Invalid remote ZIP seek")
        return self.position
    def read(self,size=-1):
        if size<0: size=self.size-self.position
        size=min(size,self.size-self.position)
        if not size: return b""
        start=self.position; end=start+size-1
        if start>=self.tail_start:
            data=self.tail[start-self.tail_start:end-self.tail_start+1]
        else:
            content_range,data=self._request(f"bytes={start}-{end}")
            if content_range!=f"bytes {start}-{end}/{self.size}" or len(data)!=size:
                raise OSError("Range response does not match requested ZIP bytes")
        self.position+=len(data)
        return data


def fetch(url,out,pattern,list_only=False,max_compressed_mb=16,*,expected_archive_bytes=None):
    out=out.resolve()
    with RemoteZip(url,expected_archive_bytes=expected_archive_bytes) as remote,zipfile.ZipFile(remote) as archive:
        selected=[i for i in archive.infolist() if not i.is_dir() and re.search(pattern,i.filename)]
        print(json.dumps([{"name":i.filename,"compressed_bytes":i.compress_size,"bytes":i.file_size}
                          for i in selected],ensure_ascii=False,indent=2),flush=True)
        if list_only: return
        if sum(i.compress_size for i in selected)>max_compressed_mb*1024*1024:
            raise ValueError("Selected members exceed the small-download cap; narrow the pattern or explicitly raise --max-compressed-mb")
        if sum(i.file_size for i in selected)>200_000_000:
            raise ValueError("Selected extracted members exceed the 200 MB research cap")
        out.mkdir(parents=True,exist_ok=True)
        manifest_path=out/"selected_members_manifest.json"
        manifest={"source_url":url,"archive_bytes":remote.size,"whole_archive_checksum_verified":False,
                  "member_integrity":"ZIP CRC checked by zipfile; SHA-256 recorded after extraction",
                  "files":[]}
        previous=json.loads(manifest_path.read_text()) if manifest_path.exists() else {"files":[]}
        if previous.get("source_url",url)!=url: raise ValueError("Output belongs to another source archive")
        old={row["path"]:row for row in previous["files"]}
        manifest["files"]=list(old.values())
        for info in selected:
            destination=(out/info.filename).resolve()
            destination.relative_to(out)
            if destination.exists():
                data=destination.read_bytes()
                if info.filename not in old or hashlib.sha256(data).hexdigest()!=old[info.filename]["sha256"]:
                    raise ValueError("Existing member without matching provenance: "+info.filename)
                if len(data)!=info.file_size or zlib.crc32(data)&0xffffffff!=info.CRC:
                    raise ValueError("Existing member no longer matches the remote archive: "+info.filename)
            else:
                data=archive.read(info)  # zipfile verifies CRC, rejects encrypted/unsupported entries
                destination.parent.mkdir(parents=True,exist_ok=True)
                destination.write_bytes(data)
            old[info.filename]={"path":info.filename,"bytes":len(data),"zip_crc32":f"{info.CRC:08x}",
                                "sha256":hashlib.sha256(data).hexdigest()}
            manifest["files"]=list(old.values())
            manifest["total_verified_bytes"]=sum(x["bytes"] for x in old.values())
            manifest["last_run_transferred_bytes"]=remote.transferred_bytes
            manifest_path.write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
            print("Verified "+info.filename,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url",required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--pattern",required=True)
    p.add_argument("--list-only",action="store_true")
    p.add_argument("--max-compressed-mb",type=int,default=16)
    p.add_argument("--expected-archive-bytes",type=int,
                   help="Published archive size; use an explicit tail range for servers that reject suffix ranges")
    a=p.parse_args(); fetch(a.url,a.out,a.pattern,a.list_only,a.max_compressed_mb,
                          expected_archive_bytes=a.expected_archive_bytes)
