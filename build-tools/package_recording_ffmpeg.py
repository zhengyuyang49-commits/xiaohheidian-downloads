"""Collect a standalone GPL recording utility and all four pinned project sources."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "recording-ffmpeg": "9192bfdba576103c4e248da58c23be15bfa6ce2e",
    "x264": "baee400fa9ced6f5481a728138fed6e867b0ff7f",
    "mfx": "f6aac4576826ed821c81231fdfb0d24047158e7d",
    "dav1d": "6c7bee685677fd997a431302be4fea8ea4017606",
}


def run(*args):
    return subprocess.check_output(list(map(str, args)), stderr=subprocess.STDOUT, text=True)


out = ROOT / "recording-artifacts"
out.mkdir()
package = out / "recording-ffmpeg"
package.mkdir()
source_dir = out / "corresponding-sources"
source_dir.mkdir()
exe = ROOT / "recording-build/bin/ffmpeg.exe"
version = run(exe, "-version")
encoders = run(exe, "-hide_banner", "-encoders")
protocols = run(exe, "-hide_banner", "-protocols")
for codec in ("h264_qsv", "libx264", "aac"):
    assert codec in encoders, codec
for protocol in ("https", "http", "rtmp", "rtmps"):
    assert protocol in protocols, protocol
imports = (ROOT / "recording-build/PE-IMPORTS.txt").read_text()
names = re.findall(r"DLL Name:\s*(\S+)", imports)
assert names
assert not any(name.lower().startswith(("libgcc", "libstdc++", "libwinpthread", "libmfx", "libdav1d", "zlib")) for name in names), names
shutil.copyfile(exe, package / "ffmpeg.exe")
shutil.copytree(ROOT / "recording-build/licenses", package / "licenses")
for name, sha in SOURCES.items():
    repo = ROOT / "third-party" / name
    assert run("git", "-C", repo, "rev-parse", "HEAD").strip() == sha
    run("git", "-C", repo, "archive", "--format=tar.gz", f"--output={source_dir / (name + '-' + sha + '.tar.gz')}", sha)
    notices = package / "licenses" / name
    notices.mkdir()
    for path in repo.iterdir():
        if path.is_file() and path.name.upper().startswith(("LICENSE", "COPYING", "PATENTS", "AUTHORS")):
            shutil.copyfile(path, notices / path.name)
shutil.copyfile(__file__, source_dir / "package_recording_ffmpeg.py")
shutil.copyfile(ROOT / ".github/workflows/build-recording-ffmpeg.yml", source_dir / "build-recording-ffmpeg.yml")
for name in ("TOOLCHAIN-PACKAGES.txt", "PE-IMPORTS.txt"):
    shutil.copyfile(ROOT / "recording-build" / name, source_dir / name)
sample = out / "recording-smoke-test.mp4"
run(exe, "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=320x180:r=25", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
    "-t", "3", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", sample)
report = {"sources": SOURCES, "version": version, "windowsImports": names, "requiredEncoders": ["h264_qsv", "libx264", "aac"],
          "requiredProtocols": ["http", "https", "rtmp", "rtmps"], "softwareRecordingSmoke": True,
          "hardwareQsvRecordingTest": "requires local Intel device; not claimed on hosted runner",
          "recipeCommit": os.environ["GITHUB_SHA"], "binarySha256": hashlib.file_digest(exe.open("rb"), "sha256").hexdigest()}
(package / "BUILD-REPORT.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
(out / "BUILD-REPORT.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
for filename, directory in (("recording-ffmpeg-win64.zip", package), ("recording-ffmpeg-corresponding-sources.zip", source_dir)):
    with zipfile.ZipFile(out / filename, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in directory.rglob("*"):
            if path.is_file():
                archive.write(path, path.relative_to(directory).as_posix())
checksums = [f"{hashlib.file_digest(path.open('rb'), 'sha256').hexdigest()}  {path.name}\n" for path in out.iterdir() if path.is_file()]
(out / "SHA256SUMS.txt").write_text("".join(checksums), encoding="utf-8")
print(json.dumps(report, indent=2))
