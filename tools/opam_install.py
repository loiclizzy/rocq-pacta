"""Build and install steps of the opam package (rocq-pacta.opam).

    python3 tools/opam_install.py build                 compile the plugin for this switch
    python3 tools/opam_install.py install SHARE BIN     copy the tool to SHARE, link BIN/rocq-pacta

The tool is installed as a folder, <switch>/share/rocq-pacta, laid out like
the checkout: the launcher, the Python package, the plugin's sources, the
example, and the plugin compiled for the switch it was installed in. A file
`.installed` marks the copy: the tool then writes nothing into it (builds for
another toolchain and the person's copy of the example go to their cache).
Nothing outside SHARE and BIN/rocq-pacta is written.
"""

import os
import shutil
import sys
from pathlib import Path

if sys.version_info < (3, 9):
    raise SystemExit("rocq-pacta needs Python 3.9 or newer; python3 here is %d.%d"
                     % sys.version_info[:2])

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from rocqpacta import toolchain  # noqa: E402

# Build products and one person's state, never shipped with the example.
_EXAMPLE_SKIP = {".vo", ".vos", ".vok", ".glob", ".aux"}


def _slug() -> str:
    return toolchain.plugin_slug(toolchain.rocq_info(toolchain.CommandLog()))


def build() -> int:
    if toolchain.INSTALLED:
        raise SystemExit("refusing to build inside an installed copy")
    lib = toolchain.ensure_plugin(toolchain.CommandLog(), toolchain.rocq_info(toolchain.CommandLog()))
    print("plugin built: %s" % lib)
    return 0


def _copy_tree(src: Path, dest: Path, keep) -> None:
    for path in sorted(src.rglob("*")):
        rel = path.relative_to(src)
        if not keep(rel) or path.is_dir():
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(path), str(target))       # follows dune's symlinks


def _keep_code(rel: Path) -> bool:
    return not any(part.startswith("_") and part != "__init__.py" and part != "__main__.py"
                   for part in rel.parts) and rel.suffix != ".pyc"


def _keep_example(rel: Path) -> bool:
    if rel.parts[0] == ".trust":
        return rel.as_posix() == ".trust/.gitignore"
    return rel.suffix not in _EXAMPLE_SKIP and not rel.name.startswith(".lia") \
        and not rel.name.startswith(".nia")


def install(share: Path, bindir: Path) -> int:
    slug = _slug()
    built = ROOT / "_build" / ("plugin-" + slug)
    if not (built / "rocq-pacta.stamp").is_file():
        raise SystemExit("the plugin is not built for %s: run the build step first" % slug)
    if share.exists():
        shutil.rmtree(str(share))
    share.mkdir(parents=True)

    for name in ("LICENSE", "README.md", "README.zh.md", "README.fr.md"):
        if (ROOT / name).is_file():
            shutil.copy2(str(ROOT / name), str(share / name))
    _copy_tree(ROOT / "bin", share / "bin", lambda rel: True)
    _copy_tree(ROOT / "rocqpacta", share / "rocqpacta", _keep_code)
    _copy_tree(ROOT / "plugin", share / "plugin", _keep_code)
    _copy_tree(ROOT / "example", share / "example", _keep_example)
    shipped = share / "_build" / built.name
    _copy_tree(built / "install", shipped / "install", lambda rel: True)
    shutil.copy2(str(built / "rocq-pacta.stamp"), str(shipped / "rocq-pacta.stamp"))
    os.chmod(str(share / "bin" / "rocq-pacta"), 0o755)
    (share / ".installed").write_text("installed by opam; the tool writes nothing here\n")

    bindir.mkdir(parents=True, exist_ok=True)
    link = bindir / "rocq-pacta"
    if link.is_symlink() or link.exists():
        link.unlink()
    link.symlink_to(os.path.relpath(str(share / "bin" / "rocq-pacta"), str(bindir)))
    print("installed in %s; command: %s" % (share, link))
    return 0


def main(argv) -> int:
    if argv[:1] == ["build"] and len(argv) == 1:
        return build()
    if argv[:1] == ["install"] and len(argv) == 3:
        return install(Path(argv[1]), Path(argv[2]))
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
