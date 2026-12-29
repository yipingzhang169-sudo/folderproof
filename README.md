# FolderProof

[![Tests](https://github.com/yipingzhang169-sudo/folderproof/actions/workflows/test.yml/badge.svg)](https://github.com/yipingzhang169-sudo/folderproof/actions/workflows/test.yml)

**Know whether your files made it intact.** FolderProof creates portable SHA-256 inventories of ordinary files, verifies them against a later copy, and reports duplicate content. It runs offline and never deletes, renames, or modifies scanned files.

适合检查 U 盘备份、作业文件夹、CAD 图纸归档和电脑迁移后的文件。用 SHA-256 对照保存的文件清单，不仅看文件名与大小。

## Quick start / 快速开始

Requires Python 3.9 or newer. From a cloned or downloaded source folder:

```bash
python -m pip install .
```

Runtime dependencies: none. The commands also work as `python -m folderproof`.

### 1. Snapshot / 创建清单

```bash
folderproof snapshot "My drawings" "drawings-backup.json"
```

The JSON manifest contains relative paths, byte sizes and SHA-256 hashes, not absolute root paths. Save the manifest **outside** the folder being scanned; existing files will not be overwritten.

在备份前为原始文件夹生成清单，并将清单保存在扫描目录之外。

### 2. Verify / 核对备份

```bash
folderproof verify "Copied drawings" "drawings-backup.json"
```

The location and name of the root folder can change; the relative paths and contents must match. For example:

```json
{
  "added": ["notes.txt"],
  "changed": ["drawing.dxf"],
  "files_checked": 2,
  "match": false,
  "missing": ["old.dxf"],
  "skipped": {},
  "skipped_changed": []
}
```

- `missing`：原先存在、现在缺失的文件。
- `added`：新出现的文件。
- `changed`：内容或大小发生改变，即使文件大小未变也能检测。
- `skipped_changed`：未扫描的特殊文件或链接清单发生变化。
- `match`：普通文件与特殊项清单是否完全匹配。

### 3. Find duplicates / 查找重复文件

```bash
folderproof duplicates "My drawings"
```

Reports groups with the same size and SHA-256, including empty files. The output lists paths only; it makes no deletion recommendations and never modifies source files. Hard links may appear as separate paths, so the group sizes are not a disk-space savings estimate.

## Exit codes / 退出码

| Code | Meaning |
| --- | --- |
| 0 | Completed successfully; verification matched |
| 1 | Verification completed and differences were found |
| 2 | Invalid arguments, bad manifest, inaccessible file, or scan error |

Successful command output is JSON (non-ASCII names are JSON-escaped for terminal portability). Error messages go to standard error.

## Scope and privacy / 范围与隐私

- Includes nested ordinary files, hidden files and empty files. Empty directories, permissions, timestamps, ACLs and alternate data streams are not recorded.
- Skips and reports symbolic links, Windows reparse points (including junctions and some cloud placeholders), and non-regular files such as FIFOs. Does not follow them. Use a conventional local copy for complete ordinary-file coverage.
- Reads each regular file in 1 MiB blocks. The manifest records contents, not authenticity: keep the original manifest trusted and separate from the backup.
- A folder must stay stable during a scan. Changes to individual files while being hashed are checked, but this is not a filesystem-level snapshot or a security sandbox for hostile concurrent modifications. Retry a scan if anything changes or a file is inaccessible.
- The snapshot is written after scanning, using exclusive creation. An interrupted write may leave a partial manifest; if so, choose a new output name and retry.
- No network access, telemetry, deletion or relocation. Manifest files can reveal filenames, so do not share private manifests unnecessarily.

## Development / 开发

```bash
python -m pip install .
python -m unittest discover -s tests -v
```

Tests use temporary synthetic data and never scan personal folders.

MIT License.
