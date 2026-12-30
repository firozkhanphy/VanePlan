"""Assemble the x64 desktop preview from a checkout and verified distributions."""
import hashlib
from pathlib import Path
import shutil
import sys
import zipfile


def assemble(source, inputs, destination):
    here = Path(__file__).resolve().parent
    runtime = destination / "runtime"
    app = destination / "app"
    app.mkdir(parents=True, exist_ok=False)
    for line in (here / "windows-inputs.sha256").read_text().splitlines():
        digest, filename = line.split()
        artifact = inputs / filename
        if hashlib.sha256(artifact.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected digest for {filename}")
        target = runtime if filename.endswith(".zip") else runtime / "Lib/site-packages"
        with zipfile.ZipFile(artifact) as dist:
            dist.extractall(target)
    # The window and its worker both use the same isolated interpreter.
    (runtime / "python312._pth").write_bytes(
        b"python312.zip\r\n.\r\n../app\r\nLib/site-packages\r\n"
    )
    for name in ("*.py", "VanePlan.html", "*.csv", "LICENSE", "pyproject.toml", "README.md"):
        for path in source.glob(name):
            shutil.copyfile(path, app / path.name)
    shutil.copyfile(here / "Start-VanePlan.cmd", destination / "Start-VanePlan.cmd")
    shutil.copyfile(here / "windows-inputs.sha256", destination / "windows-inputs.sha256")


if __name__ == "__main__":
    assemble(*(Path(arg) for arg in sys.argv[1:]))
