"""Command line entry point."""
import argparse
import json
import sys

from . import __version__
from .core import compare, create_manifest, duplicates, load_manifest, scan


def main(argv=None):
    parser = argparse.ArgumentParser(prog="folderproof", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    snapshot = commands.add_parser("snapshot", help="Save a SHA-256 file inventory")
    snapshot.add_argument("root", help="Directory to scan")
    snapshot.add_argument("manifest", help="New JSON file outside the scanned directory")
    verify = commands.add_parser("verify", help="Compare a directory with a saved inventory")
    verify.add_argument("root", help="Directory to verify")
    verify.add_argument("manifest", help="Existing JSON snapshot")
    dup = commands.add_parser("duplicates", help="Find files with equal size and SHA-256")
    dup.add_argument("root", help="Directory to scan")
    args = parser.parse_args(argv)
    try:
        if args.command == "snapshot":
            data = create_manifest(args.root, args.manifest)
            result = {"files": len(data["files"]), "skipped": data["skipped"]}
            status = 0
        elif args.command == "verify":
            result = compare(load_manifest(args.manifest), scan(args.root))
            status = 0 if result["match"] else 1
        else:
            data = scan(args.root)
            result = {"groups": duplicates(data), "skipped": data["skipped"],
                      "files_checked": len(data["files"])}
            status = 0
        print(json.dumps(result, ensure_ascii=True, indent=2, sort_keys=True))
        return status
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"folderproof: {exc}", file=sys.stderr)
        return 2
