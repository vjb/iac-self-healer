"""Download cfn-guard from its GitHub release into .tools/, after checking the file is the expected one."""

import hashlib
import io
import platform
import tarfile
import urllib.request
from pathlib import Path

VERSION = "3.2.2"
BASE = f"https://github.com/aws-cloudformation/cloudformation-guard/releases/download/{VERSION}"
FOLDER = Path(__file__).resolve().parent.parent / ".tools"
SHA256 = {
    ("Linux", "x86_64"): ("ubuntu", "65ce4d16c4cc26fac37176a7127ba3f36b5aef12e3afd9b847f7c1e8c3d823d7"),
    ("Linux", "aarch64"): ("ubuntu", "fe288505ccc4b2a2bc042be4119bcc8ebd511e9e9adab77917839a17c20745ce"),
    ("Darwin", "x86_64"): ("macos", "dbb49a185cacaf4545521d487c659cc016ed814bf55d0c05c018cc5ae4876f39"),
    ("Darwin", "aarch64"): ("macos", "2228eaa4c8efc5b54bf4118f458e3b9d7ff53f6c21cbedba04cb50f7f859c206"),
    ("Windows", "x86_64"): ("windows", "84af0bcedf5de0d5d704f29dc16372d065125d14de1132a68f42355ee93da38f"),
}


def binary() -> Path:
    return FOLDER / ("cfn-guard.exe" if platform.system() == "Windows" else "cfn-guard")


def install() -> Path:
    machine = {"AMD64": "x86_64", "arm64": "aarch64"}.get(platform.machine(), platform.machine())
    known = SHA256.get((platform.system(), machine))
    if known is None:
        raise SystemExit(f"No known cfn-guard download for {platform.system()} {machine}. Install it yourself.")
    system, expected = known
    name = f"cfn-guard-v3-{machine}-{system}-latest"
    with urllib.request.urlopen(f"{BASE}/{name}.tar.gz", timeout=120) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != expected:
        raise SystemExit("The downloaded cfn-guard is not the expected file. Nothing was installed.")
    target = binary()
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        member = archive.extractfile(f"{name}/{target.name}")
        assert member is not None
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(member.read())
    target.chmod(0o755)
    return target
