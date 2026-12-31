# Changelog

All notable changes to FolderProof are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-31

First tagged release. The tool was developed and tested in the open before
this tag; 1.0.0 marks the CLI surface documented in the README as stable.

### Added

- Offline SHA-256 folder snapshots, backup verification (added/missing/changed) and duplicate-content reports. Never modifies scanned files.
- Bilingual (English/中文) README with install, usage and exit-code docs.
- Cross-platform CI (Ubuntu + Windows) running the unit test suite.
- `CONTRIBUTING.md` with development and reporting guidelines.
