"""Build from a trusted checkout in scratch. Never install into the current environment."""
import configparser
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def require(ok):
    if not ok:
        raise ValueError("Package check failed")


def sources(root):
    files = {}
    base = root / "codeguard"
    for path in [base, root / "pyproject.toml", root / "README.md", *base.rglob("*")]:
        info = path.lstat()
        require(not path.is_symlink() and not getattr(info, "st_file_attributes", 0) & 1024)
        if path.is_dir() or "__pycache__" in path.parts:
            continue
        if path.is_relative_to(base) and path.suffix != ".py":
            continue
        require(path.is_file() and info.st_nlink == 1)
        files[path.relative_to(root).as_posix()] = path.read_bytes()
    require({"codeguard/cli.py", "codeguard/verification/environment_report.py",
             "codeguard/modules/python_analyzer.py", "codeguard/verification/evidence.py",
             "codeguard/modules/pushguard.py"} <= files.keys())
    return files


def verify(wheel, files):
    expected = {k for k in files if k.startswith("codeguard/")}
    with ZipFile(wheel) as archive:
        names = archive.namelist()
        require(len(names) == len(set(n.casefold() for n in names)))
        require({n for n in names if n.startswith("codeguard/")} == expected)
        meta = wheel.name.split("-")
        require(len(meta) == 5 and meta[0] == "codeguard_ai")
        prefix = meta[0] + "-" + meta[1] + ".dist-info/"
        for n in names:
            require("\\" not in n and ":" not in n and ".." not in PurePosixPath(n).parts
                    and PurePosixPath(n).as_posix() == n)
            if n in expected:
                require(archive.read(n) == files[n])
            else:
                require(n.startswith(prefix) and n[len(prefix):] in
                        {"METADATA", "WHEEL", "RECORD", "entry_points.txt", "top_level.txt"})
        for leaf in ("METADATA", "WHEEL", "RECORD"):
            require(prefix + leaf in names)
        config = configparser.ConfigParser(interpolation=None)
        config.read_string(archive.read(prefix + "entry_points.txt").decode())
        require(config.sections() == ["console_scripts"] and
                dict(config["console_scripts"]) == {"codeguard": "codeguard.cli:app"})
        require(archive.testzip() is None)


def run(args, cwd, expected=0, marker=b""):
    env = {k: v for k, v in os.environ.items() if k.upper() in
           {"PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR", "COMSPEC", "WINDIR",
            "PATHEXT", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "LANG"}}
    env.update(PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
               PYTHONNOUSERSITE="1", PYTHONUTF8="1", NO_COLOR="1")
    proc = subprocess.run(args, cwd=cwd, env=env, capture_output=True, timeout=180,
                          stdin=subprocess.DEVNULL)
    require(proc.returncode == expected and marker in proc.stdout)


def build(work):
    files = sources(ROOT)
    src, dist = work / "src", work / "dist"
    for name, data in files.items():
        dest = src / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    dist.mkdir()
    run([sys.executable, "-I", "-m", "pip", "wheel", "--no-index", "--no-deps",
         "--no-build-isolation", "--no-cache-dir", "--wheel-dir", dist, "."], src)
    wheel, = dist.glob("*.whl")
    verify(wheel, files)
    return wheel


def smoke(work, wheel, wheelhouse):
    require(wheelhouse.is_absolute() and wheelhouse.is_dir())
    env = work / "clean"
    run([sys.executable, "-I", "-m", "venv", env], work)
    windows = os.name == "nt"
    folder = env / ("Scripts" if windows else "bin")
    python = folder / ("python.exe" if windows else "python")
    cli = folder / ("codeguard.exe" if windows else "codeguard")
    run([python, "-I", "-m", "pip", "install", "--no-index", "--no-cache-dir",
         "--only-binary=:all:", "--find-links", wheelhouse, wheel], work)
    run([python, "-I", "-m", "pip", "check"], work)
    run([python, "-I", "-c",
         "import codeguard,sys,pathlib,importlib.metadata as m;"
         "sys.exit(0 if pathlib.Path(codeguard.__file__).resolve().is_relative_to("
         "pathlib.Path(sys.prefix).resolve()) and codeguard.__version__==m.version('codeguard-ai') else 1)"], work)
    run([python, "-I", "-m", "codeguard.verification.environment_report"], work,
        marker=b"PUBLICATION BLOCKED")
    run([cli, "--version"], work, marker=b"CodeGuard AI")
    for command in ([], ["ask"], ["discover-repair"], ["proof-report"], ["push"]):
        run([cli, *command, "--help"], work, marker=b"Usage")
    run([cli, "push", "--branch", "demo"], work, expected=3, marker=b"BLOCKED")


def main(args):
    if args != ["--check"] and not (len(args) == 2 and args[0] in ("--build", "--smoke")):
        print("Use --check, --build NEW_DIRECTORY or --smoke ABSOLUTE_WHEELHOUSE")
        return 2
    stage = "BUILD"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            require(not work.is_relative_to(ROOT))
            wheel = build(work)
            print("WHEEL CONTENT VERIFIED")
            if args[0] == "--build":
                stage = "EXPORT"
                dest = Path(args[1])
                dest.mkdir()
                with (dest / wheel.name).open("xb") as output:
                    output.write(wheel.read_bytes())
            elif args[0] == "--smoke":
                stage = "ISOLATED INSTALL OR CLI"
                smoke(work, wheel, Path(args[1]))
                print("CLEAN INSTALL AND CLI PASSED")
            stage = "CLEANUP"
        print("LIVE PUBLICATION BLOCKED")
        return 0
    except Exception:
        print(stage, "FAILED OR INCOMPLETE")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
