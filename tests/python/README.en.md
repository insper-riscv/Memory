# `tests/python`: per-entity VHDL unit tests (cocotb + GHDL)

🌐 [Português](README.md) · [English](README.en.md)

Cocotb testbenches for the simulation models of this repository. They drive the ports of the entity straight from Python, without the compiler or the simulation flow of `riscv-tools`.

## 1. Structure

```text
tests/python/
├── runner.py                    # catalog loader and cocotb/GHDL driver
├── tests.json                   # catalog: name -> {toplevel, sources, test_module, ...}
├── unittests/{barramento,block_ram,cache,latency,ram,rom,sim}/  # one file per entity or per simulation model
│   └── rom/data/                # fixtures read by a test (for example testROM.hex)
├── ../vhdl/                     # testbench wrappers a cocotb test needs
└── sim_build/                   # generated: <group>/<name>/{waves.ghw, ...} per test
```

## 2. Running

```bash
make test                # every entry of tests.json (skips the "skip": true ones)
make test TEST=RAM       # one entry, by its tests.json key
```

The `SIM` variable picks the simulator (the default is `ghdl`).

## 3. The catalog (`tests.json`)

| Field | Meaning |
| :--- | :--- |
| `toplevel` | The VHDL entity under test |
| `sources` | Its source files, relative to the root of this repository, in dependency order |
| `test_module` | The Python module with the cocotb tests |
| `skip`, `skip_reason` | Optional: `true` leaves the entry out of a full run |
| `parameters` | Optional: generics passed to the simulator (paths are resolved against the root) |

---

Copyright 2026 Insper. Licensed under the [Apache License, Version 2.0](../../LICENSE).
