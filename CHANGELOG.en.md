# Changelog

🌐 [Português](CHANGELOG.md) · [English](CHANGELOG.en.md)

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the version is the one in `pyproject.toml`. Each version gets a `vX.Y.Z` tag on the commit that delivers it.

## 1. Version 0.21.6

- Changelog, `CODEOWNERS` and the version in `CITATION.cff`.

## 2. Version 0.21.5

- The debug and bridge blocks appear in `paths.yaml` and in the README with the formal proofs that exist.
- The `dcache` headers describe the line request that the code issues.

## 3. Version 0.21.4

- The sizes and generic ranges of the vendor blocks and of the flashes get an elaboration `assert`.
- No VHDL line goes past 120 columns, and the vendor files stop using tabs.
- The `Makefile` calls Python through `uv run`, `formal/common.sh` starts with `#!/bin/bash`, and `paths.yaml` stops listing exceptions that `check-tree` rejects.

## 4. Version 0.21.3

- The `sdram_ctrl` derives the defaults of `init_cycles` and `refresh_cycles` from `tck_ps`, checks the refresh against the tREFI of the chip and takes the chip timings as generics.
- `check_chip_timing.py` also checks the SDRAM against the `chips/` catalog.

## 5. Version 0.21.2

- The `icache` is tested with the core clock shifted by fractions of the period of the fetch clock.

## 6. Version 0.21.1

- The `dcache` clears the line flag and the byte enables on reset, no longer loses the write of a hit that coincides with the region invalidation, and accumulates the invalidation request of a flush.

## 7. Version 0.21.0

- Version before the audit of 2026-12-21.

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](LICENSE).
