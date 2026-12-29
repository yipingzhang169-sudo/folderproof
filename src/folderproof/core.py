"""Stable, relative-path inventories of ordinary files."""
import hashlib
import json
import os
import re
import stat
from collections import defaultdict
from pathlib import Path

FORMAT = "folderproof-1"
CHUNK_SIZE = 1024 * 1024


class ScanError(ValueError):
    """An inventory could not be generated reliably."""


def _is_link(info):
    # Windows directory junctions and other reparse points must not be traversed.
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _digest(path, info):
    digest = hashlib.sha256()
    count = 0
    with path.open("rb") as stream:
        initial = os.fstat(stream.fileno())
        # Windows path stat and open-handle fstat can expose different metadata
        # (e.g. creation/change times). Compare each source with itself, and
        # compare content size across the two sources. On POSIX the full
        # path-to-handle identity check is also reliable.
        if (not stat.S_ISREG(initial.st_mode) or initial.st_size != info.st_size
                or (os.name != "nt" and _stamp(initial) != _stamp(info))):
            raise ScanError(f"File changed before reading: {path}")
        while True:
            block = stream.read(CHUNK_SIZE)
            if not block:
                break
            count += len(block)
            digest.update(block)
        final = os.fstat(stream.fileno())
    latest = path.lstat()
    if (_is_link(latest) or _stamp(initial) != _stamp(final)
            or _stamp(info) != _stamp(latest) or count != final.st_size
            or count != latest.st_size
            or (os.name != "nt" and _stamp(final) != _stamp(latest))):
        raise ScanError(f"File changed while reading: {path}")
    return {"size": count, "sha256": digest.hexdigest()}


def root_path(root):
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ScanError(f"Not a directory: {root}")
    return root


def scan(root):
    """Return a deterministic snapshot; fail rather than omit unreadable files."""
    root = root_path(root)
    files, skipped = {}, {}
    pending = [root]
    while pending:
        directory = pending.pop()
        for path in sorted(directory.iterdir(), key=lambda p: p.name):
            name = path.relative_to(root).as_posix()
            info = path.lstat()
            if _is_link(info):
                skipped[name] = "link-or-reparse-point"
            elif stat.S_ISDIR(info.st_mode):
                pending.append(path)
            elif stat.S_ISREG(info.st_mode):
                files[name] = _digest(path, info)
            else:
                skipped[name] = "non-regular-file"
    return {
        "format": FORMAT,
        "files": dict(sorted(files.items())),
        "skipped": dict(sorted(skipped.items())),
    }


def _valid_name(name):
    return isinstance(name, str) and all(part not in ("", ".", "..") for part in name.split("/"))


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ScanError(f"Duplicate JSON key in manifest: {key!r}")
        result[key] = value
    return result


def load_manifest(path):
    with Path(path).open("r", encoding="utf-8") as stream:
        data = json.load(stream, object_pairs_hook=_unique_object)
    if not isinstance(data, dict) or set(data) != {"format", "files", "skipped"} or data["format"] != FORMAT:
        raise ScanError("Unsupported or malformed manifest format")
    files, skipped = data["files"], data["skipped"]
    if not isinstance(files, dict) or not isinstance(skipped, dict):
        raise ScanError("Manifest files and skipped must be objects")
    for name, record in files.items():
        if (not _valid_name(name) or not isinstance(record, dict)
                or set(record) != {"size", "sha256"}
                or type(record["size"]) is not int or record["size"] < 0
                or not isinstance(record["sha256"], str)
                or re.fullmatch("[0-9a-f]{64}", record["sha256"]) is None):
            raise ScanError(f"Invalid file record: {name!r}")
    for name, reason in skipped.items():
        if not _valid_name(name) or reason not in ("link-or-reparse-point", "non-regular-file") or name in files:
            raise ScanError(f"Invalid skipped record: {name!r}")
    return data


def create_manifest(root, output):
    root = root_path(root)
    output = Path(output)
    # The manifest must not become part of the snapshot.
    if output.resolve().is_relative_to(root):
        raise ScanError("Store the manifest outside the scanned directory")
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Manifest already exists: {output}")
    data = scan(root)
    # Exclusive creation: never overwrite an existing manifest.
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=True, indent=2, sort_keys=True)
        stream.write("\n")
    return data


def compare(expected, actual):
    old, new = expected["files"], actual["files"]
    missing = sorted(old.keys() - new.keys())
    added = sorted(new.keys() - old.keys())
    changed = sorted(key for key in old.keys() & new.keys() if old[key] != new[key])
    old_skipped, new_skipped = expected["skipped"], actual["skipped"]
    skip_changes = sorted(key for key in old_skipped.keys() | new_skipped.keys()
                          if old_skipped.get(key) != new_skipped.get(key))
    return {
        "match": not (missing or added or changed or skip_changes),
        "missing": missing,
        "added": added,
        "changed": changed,
        "skipped_changed": skip_changes,
        "skipped": new_skipped,
        "files_checked": len(new),
    }


def duplicates(snapshot):
    """Report files with the same size and SHA-256; never remove anything."""
    groups = defaultdict(list)
    for name, record in snapshot["files"].items():
        groups[(record["size"], record["sha256"])].append(name)
    return sorted(
        ({"size": size, "sha256": digest, "paths": sorted(paths)}
         for (size, digest), paths in groups.items() if len(paths) > 1),
        key=lambda group: (-group["size"], group["paths"]),
    )
