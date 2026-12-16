"""Build a local Windows distribution using a supplied MoveSight Electron runtime."""
import argparse,shutil,tempfile,zipfile
from pathlib import Path
from io import BytesIO
src=Path(__file__).resolve().parent
def unpack(z,d):
    for file in z.infolist():
        path=(d/file.filename).resolve()
        if not path.is_relative_to(d.resolve()):raise ValueError(file.filename)
        z.extract(file,d)
def package(base,out):
    if not (base/'MoveSight.exe').is_file():raise ValueError("Choose the folder with MoveSight.exe")
    if out.is_relative_to(base) or base.is_relative_to(out):raise ValueError("Select a separate distribution directory")
    if out.exists() and not (out/'MoveSight-Vision.txt').exists():raise FileExistsError(out)
    if not out.exists():
        shutil.copytree(base,out,ignore=lambda d,n: {'index.html','bridge.js','js','voice.js','css'} if Path(d).name=='web' else set())
        (out/'MoveSight-Vision.txt').write_text('MoveSight Vision 0.16.0',encoding='utf8')
    dest=out/'resources/app'
    for f in ['main.cjs','package.json']:shutil.copy2(src/f,dest/f)
    shutil.copytree(src/'web',dest/'web',dirs_exist_ok=True)
    for folder in ['assets','models','vendor']:
        if not (dest/'web'/folder).is_dir():raise FileNotFoundError(folder)
    for name in ('README.md','答辩验收说明.md','训练与回放实测.md'):
        shutil.copy2(src/name,out/name)
    shutil.copy2(src/'README.md',dest/'web'/'README.md')
    for script in (src/'tests').glob('*.mjs'):
        (out/'tests').mkdir(exist_ok=True)
        text=script.read_text(encoding='utf8').replace("from '../web/", "from '../resources/app/web/")
        (out/'tests'/script.name).write_text(text,encoding='utf8')
    (out/'tests'/'pose-cycle-regression.txt').write_text('Run node tests/pose-cycle-regression.mjs, node tests/vision.mjs and node tests/temporal.mjs. Synthetic tests only.\n',encoding='utf8')
if __name__=='__main__':
    arg=argparse.ArgumentParser()
    arg.add_argument('--base',type=Path,required=True)
    arg.add_argument('--out',type=Path,required=True)
    arg.add_argument('--zip',action='store_true')
    args=arg.parse_args()
    base,out=args.base.resolve(),args.out.resolve()
    with tempfile.TemporaryDirectory() as t:
        if base.is_file():
            with zipfile.ZipFile(base) as z:
                name='MoveSight-Desktop-Windows-x64.zip'
                if name in z.namelist():
                    with zipfile.ZipFile(BytesIO(z.read(name))) as sub:unpack(sub,Path(t))
                else:unpack(z,Path(t))
            base=next(Path(t).rglob('MoveSight.exe')).parent
        package(base,out)
    print(out/'MoveSight.exe')
    if args.zip:
        with zipfile.ZipFile(str(out)+'-Windows.zip','w',compression=zipfile.ZIP_DEFLATED,compresslevel=2) as z:
            for f in out.rglob('*'):
                if f.is_file():z.write(f,f.relative_to(out.parent))
