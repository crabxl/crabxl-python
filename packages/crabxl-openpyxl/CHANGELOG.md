# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
The API is the public API of openpyxl 3.1.5, and no release changes it.

The native module is the package
[crabxl-bindings](../crabxl-bindings/CHANGELOG.md), whose changelog names the
Rust core version.

## [0.6.1]

### Changed

- The package is marked as stable on PyPI (Development Status 5,
  Production/Stable), because its API is the public API of openpyxl 3.1.5
  and stays the same in every release.

### Fixed

- Open workbooks whose content type is declared by extension in
  `[Content_Types].xml` ([#5](https://github.com/crabxl/crabxl-python/issues/5)).

## [0.6.0]

### Added

- The first release as a package of its own. Until crabxl 0.5.0, this
  interface was `crabxl.openpyxl` in the crabxl package; its version numbers
  continue from there.
- It supports Python 3.9 and newer. Import `crabxl_openpyxl` in place of
  `openpyxl`. With `pip install "crabxl[openpyxl]"` on Python 3.13 or newer,
  `crabxl.openpyxl` is the same module.
- The wheel includes the openpyxl license for the code adapted from openpyxl.

[0.6.1]: https://github.com/crabxl/crabxl-python/releases/tag/crabxl-openpyxl-0.6.1
[0.6.0]: https://github.com/crabxl/crabxl-python/releases/tag/crabxl-openpyxl-0.6.0
