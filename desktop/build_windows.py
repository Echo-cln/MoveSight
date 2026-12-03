"""Build a portable Windows x64 archive from the shared web app and Electron."""
from argparse import ArgumentParser
from hashlib import file_digest
from pathlib import Path
from shutil import copy2, copytree
from subprocess import run
from tempfile import TemporaryDirectory
from urllib.request import urlretrieve
from zipfile import ZIP_DEFLATED, ZipFile

ELECTRON_VERSION = "45.6.0"
RUNTIME = f"electron-v{ELECTRON_VERSION}-win32-x64.zip"
RUNTIME_SHA256 = "db3d574a51ccedc5b113002b364a9f5d89def2764dc42f9c3bbcf4fb49759ce9"
RUNTIME_URL = f"https://github.com/electron/electron/releases/download/v{ELECTRON_VERSION}/{RUNTIME}"
DESKTOP = Path(__file__).resolve().parent


def digest(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def build(web, output, runtime):
    for name in (
        "index.html", "js/pose-coach.mjs", "models/pose_landmarker_lite.task",
        "js/pose-backup.mjs", "vendor/movenet/runtime.mjs", "vendor/movenet/model.json",
        "vendor/movenet/group1-shard1of2.bin", "vendor/movenet/group1-shard2of2.bin",
        "vendor/movenet/tfjs-backend-wasm.wasm", "vendor/movenet/tfjs-backend-wasm-simd.wasm",
        "vendor/movenet/tfjs-backend-wasm-threaded-simd.wasm",
    ):
        if not (web / name).is_file():
            raise FileNotFoundError(f"Required web asset: {web / name}")
    with TemporaryDirectory(prefix="movesight-desktop-") as directory:
        stage = Path(directory)
        if runtime is None:
            runtime = stage / RUNTIME
            urlretrieve(RUNTIME_URL, runtime)
        if digest(runtime) != RUNTIME_SHA256:
            raise ValueError("Electron Windows x64 archive has an unexpected SHA-256")
        bundle = stage / "MoveSight"
        with ZipFile(runtime) as archive:
            archive.extractall(bundle)
        executable = bundle / "MoveSight.exe"
        run(["node", str(DESKTOP / "brand_exe.mjs"), str(bundle / "electron.exe"),
             str(DESKTOP / "movesight.ico"), str(executable)], check=True)
        (bundle / "electron.exe").unlink()
        resources = bundle / "resources"
        default_app = resources / "default_app.asar"
        default_app.unlink(missing_ok=True)
        app = resources / "app"
        app.mkdir()
        for name in ("main.cjs", "package.json"):
            copy2(DESKTOP / name, app / name)
        copytree(web, app / "web")
        copy2(DESKTOP / "README.md", bundle / "README.md")
        output.parent.mkdir(parents=True, exist_ok=True)
        draft = output.with_suffix(".zip.part")
        try:
            with ZipFile(draft, "w", ZIP_DEFLATED, compresslevel=5, allowZip64=False) as archive:
                for file in sorted(bundle.rglob("*")):
                    if file.is_file():
                        archive.write(file, file.relative_to(stage).as_posix())
            with ZipFile(draft) as archive:
                if archive.testzip() is not None:
                    raise ValueError("Desktop ZIP failed its integrity check")
                if archive.read("MoveSight/MoveSight.exe")[:2] != b"MZ":
                    raise ValueError("Desktop ZIP is missing the Windows executable")
                for file in web.rglob("*"):
                    if file.is_file():
                        name = "MoveSight/resources/app/web/" + file.relative_to(web).as_posix()
                        if archive.read(name) != file.read_bytes():
                            raise ValueError(f"Packaged asset differs from source: {name}")
            draft.replace(output)
        finally:
            draft.unlink(missing_ok=True)
    print(f"{output} ({output.stat().st_size} bytes, SHA-256 {digest(output)})")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--web", type=Path, default=DESKTOP.parent / "web")
    parser.add_argument("--runtime", type=Path, help="Use a previously downloaded Electron archive")
    parser.add_argument("--output", type=Path, default=Path("dist/MoveSight-Desktop-Windows-x64.zip"))
    arguments = parser.parse_args()
    build(arguments.web.resolve(), arguments.output.resolve(), arguments.runtime)
