"""List long repository source files and enforce the 800-line limit.

Run from any directory: python scripts/audit_source_lengths.py [--check].
Includes tracked and untracked files, but respects .gitignore (caches and downloads).
"""
import argparse
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXTENSIONS = {".py", ".js", ".css", ".html", ".java", ".ps1", ".spec"}
LIMIT = 800


def inventory():
    paths = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=ROOT,
    ).decode("utf-8").split("\0")
    owned = []
    for name in sorted(set(paths)):
        path = ROOT / name
        if path.suffix.lower() not in EXTENSIONS or not path.is_file():
            continue
        owned.append((len(path.read_text(encoding="utf-8-sig").splitlines()), name))
    return sorted(owned, reverse=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if an owned source exceeds 800 lines")
    args = parser.parse_args(argv)
    owned = inventory()
    long = [(lines, name) for lines, name in owned if lines > LIMIT]
    print(f"{len(owned)} owned source files; {len(long)} exceed {LIMIT:,} lines.")
    print("Longest owned files:")
    for lines, name in owned[:20]:
        print(f"{lines:5}  {name}")
    return int(args.check and bool(long))


if __name__ == "__main__":
    raise SystemExit(main())
