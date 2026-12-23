# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [0.2.0] - 2026-12-23

### Added

- USB instruments (USBTMC) on WebUSB, in Chrome and Edge: unmodified pyvisa-py opens `USB...::INSTR` resources, and
  PyUSB scripts run, with a button to choose the device. `select_usbtmc()` returns the name of a chosen instrument.
  Not checked with real instruments yet. Windows and Linux need a change to the system: see "USB instruments" in
  `doc/usage.md`. `usbtmc.ipynb` in the demo site tries it.
- `device-check.ipynb` in the demo site, where users check whether their own device works in the browser. It prints a
  PyVISA script for the device, or what to try.

## [0.1.0] - 2026-12-12

### Added

- The package: pyserial's `Serial` and `list_ports` on Web Serial, so that unmodified pyvisa-py opens `ASRL`
  resources in Pyodide, with a button to choose a port. It activates itself at kernel start in a JupyterLite site
  that installs it. See `doc/usage.md`.
- `doc/device-sites.md`: how a device maker publishes a JupyterLite site with this package.
- Publishing to PyPI from a version tag, and a demo site (`demo.ipynb`) for GitHub Pages. See `doc/dev/release.md`.
- Integration tests on Pyodide in Node.js (`tests/node/`) and in headless browsers (`tests/browser/`), and
  `board-checks.ipynb` in `site/` for the development board. See `doc/dev/testing.md`.
- Repository setup: devcontainer (uv, Node.js 26, arduino-cli with the ESP32 core),
  package skeleton, pre-commit hook and CI (ruff, pytest), and a JupyterLite site for manual tests.
- `firmware/scpi_stub/`: an SCPI stub for the development board (Waveshare ESP32-S3-DEV-KIT-N16R8-M)
  on both of its ports, the CH343P's UART and the chip's own USB CDC. See `doc/dev/dev-board.md`.
