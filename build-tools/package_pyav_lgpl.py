"""Package only the pinned third-party PyAV/FFmpeg build, never application data."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import wave
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FFMPEG_SHA = "db69d06eeeab4f46da15030a80d539efb4503ca8"
PYAV_SHA = "bc0ca08670b2672fc7a7fc8c1c73f2803f5ff6ec"


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def prepare():
    wheel = next((ROOT / "third-party/pyav/dist").glob("*.whl"))
    unpacked = ROOT / "wheel-edit"
    run(sys.executable, "-m", "wheel", "unpack", str(wheel), "--dest", str(unpacked))
    package = next(unpacked.iterdir())
    licenses = next(package.glob("*.dist-info")) / "licenses"
    licenses.mkdir(exist_ok=True)
    for name in ("COPYING.LGPLv2.1", "COPYING.GPLv2", "LICENSE.md"):
        shutil.copyfile(ROOT / "third-party/ffmpeg" / name, licenses / ("FFmpeg-" + name))
    recipe = os.environ["GITHUB_SHA"]
    references = {
        "pyav": {"version": "14.2.0", "commit": PYAV_SHA,
                 "source": f"https://github.com/PyAV-Org/PyAV/archive/{PYAV_SHA}.tar.gz"},
        "ffmpeg": {"version": "7.1.1", "commit": FFMPEG_SHA,
                   "source": f"https://github.com/FFmpeg/FFmpeg/archive/{FFMPEG_SHA}.tar.gz",
                   "license": "LGPL-2.1-or-later", "linkage": "shared",
                   "externalLibraries": False, "x86Assembly": True},
        "recipe": f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/tree/{recipe}/build-tools",
        "changes": "FFmpeg rebuilt from unmodified pinned sources with GPL/nonfree/version3 and external-library autodetection disabled. PyAV functional sources unmodified. License and source references added; DLL dependencies repaired with delvewheel.",
    }
    (licenses / "SOURCE-REFERENCES.json").write_text(json.dumps(references, indent=2) + "\n", encoding="utf-8")
    (ROOT / "prepared-wheel").mkdir(exist_ok=True)
    (ROOT / "artifacts").mkdir(exist_ok=True)
    run(sys.executable, "-m", "wheel", "pack", str(package), "--dest-dir", str(ROOT / "prepared-wheel"))


def verify():
    import av

    assert av.__version__ == "14.2.0", av.__version__
    libraries = av._core.library_meta
    for name, meta in libraries.items():
        assert "LGPL" in meta["license"], (name, meta)
        assert "--enable-gpl" not in meta["configuration"], (name, meta)
        assert "--enable-nonfree" not in meta["configuration"], (name, meta)
    codecs = ("h264", "hevc", "aac", "mp3", "opus", "vorbis", "flac", "pcm_s16le")
    for name in codecs:
        assert av.Codec(name, "r").is_decoder, name
    with tempfile.TemporaryDirectory() as directory:
        sample = Path(directory) / "test.wav"
        with wave.open(str(sample), "wb") as output:
            output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            output.writeframes(b"\0\0" * 32000)
        with av.open(str(sample)) as container:
            frames = list(container.decode(audio=0))
            assert sum(frame.samples for frame in frames) == 32000
            resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
            assert sum(frame.samples for source in frames for frame in resampler.resample(source)) == 32000
    artifact = ROOT / "artifacts"
    source_dir = artifact / "corresponding-sources"
    source_dir.mkdir()
    for name, sha in (("ffmpeg", FFMPEG_SHA), ("pyav", PYAV_SHA)):
        repository = ROOT / "third-party" / name
        actual = subprocess.check_output(["git", "-C", str(repository), "rev-parse", "HEAD"], text=True).strip()
        assert actual == sha, (name, actual)
        run("git", "-C", str(repository), "archive", "--format=tar.gz",
            f"--output={source_dir / (name + '-' + sha + '.tar.gz')}", sha)
    shutil.copyfile(__file__, source_dir / "package_pyav_lgpl.py")
    shutil.copyfile(ROOT / ".github/workflows/build-pyav-lgpl.yml", source_dir / "build-pyav-lgpl.yml")
    report = {"python": sys.version, "pyavVersion": av.__version__, "libraries": libraries,
              "decoders": codecs, "waveSamples": 32000, "recipeCommit": os.environ["GITHUB_SHA"],
              "sources": {"FFmpeg": FFMPEG_SHA, "PyAV": PYAV_SHA}, "success": True}
    (artifact / "BUILD-REPORT.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    with zipfile.ZipFile(artifact / "pyav-lgpl-corresponding-sources.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for source in source_dir.iterdir():
            archive.write(source, source.name)
        archive.write(artifact / "BUILD-REPORT.json", "BUILD-REPORT.json")
    checksums = []
    for path in artifact.iterdir():
        if path.is_file():
            checksums.append(f"{hashlib.file_digest(path.open('rb'), 'sha256').hexdigest()}  {path.name}\n")
    (artifact / "SHA256SUMS.txt").write_text("".join(checksums), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    {"prepare": prepare, "verify": verify}[sys.argv[1]]()
