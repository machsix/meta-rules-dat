"""Build only from pinned module checksums and check the official CLI round trip."""
import gzip
import io
import os
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path
from common import ROOT, CODEC, digest
from semantic import require, source

WINDOWS = os.name == "nt"
EXPECTED = ("db4f54de11ebc2e8dcfeb1fe5bee722a4cdcafe66c5f79fc652a55ad98911609" if WINDOWS else
            "fd5dffb1d8b3a9428fc63b42dc31c7620165cb46a76e0fe313eb1d41ef4d0f69")


def prepare():
    CODEC.parent.mkdir(exist_ok=True)
    subprocess.run(["go", "build", "-mod=readonly", "-o", CODEC, "."], cwd=ROOT/"native", check=True)
    system, ext = ("windows", "zip") if WINDOWS else ("linux", "gz")
    name = f"mihomo-{system}-amd64-compatible-v1.19.36.{ext}"
    archive = CODEC.parent/name
    if not archive.exists() or digest(archive.read_bytes()) != EXPECTED:
        for attempt in range(3):
            try:
                url = "https://github.com/MetaCubeX/mihomo/releases/download/v1.19.36/"+name
                with urllib.request.urlopen(url, timeout=90) as response:
                    data = response.read()
                require(digest(data) == EXPECTED, "CLI checksum")
                archive.write_bytes(data)
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(3)
    data = archive.read_bytes()
    require(digest(data) == EXPECTED, "CLI checksum")
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp)/("mihomo.exe" if WINDOWS else "mihomo")
        if WINDOWS:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                exe.write_bytes(z.read("mihomo-windows-amd64-compatible.exe"))
        else:
            exe.write_bytes(gzip.decompress(data))
        exe.chmod(0o700)
        for behavior, sample in [("domain", "+.example.org\n.test\nx.net\n"),
                                 ("ipcidr", "192.0.2.0/24\n2001:db8::/32\n")]:
            original, binary, recovered = [Path(tmp)/x for x in ("in", "bin", "out")]
            original.write_bytes(sample.encode())
            for fmt, a, b in [("text", original, binary), ("mrs", binary, recovered)]:
                subprocess.run([exe, "convert-ruleset", behavior, fmt, a, b], check=True, timeout=60)
            require(source(sample, behavior).canonical() ==
                    source(recovered.read_text(), behavior).canonical(), behavior)


if __name__ == "__main__":
    prepare()
