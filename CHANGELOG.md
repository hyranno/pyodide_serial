# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- The package: pyserial's `Serial` and `list_ports` on Web Serial, so that unmodified pyvisa-py opens `ASRL`
  resources in Pyodide, with a button to choose a port. It activates itself at kernel start in a JupyterLite site
  that installs it. See `doc/usage.md`.
- Integration tests on Pyodide in Node.js (`tests/node/`) and in headless browsers (`tests/browser/`), and
  `board-checks.ipynb` in `site/` for the development board. See `doc/dev/testing.md`.
- Repository setup: devcontainer (uv, Node.js 26, arduino-cli with the ESP32 core),
  package skeleton, pre-commit hook and CI (ruff, pytest), and a JupyterLite site for manual tests.
- Phase 1 prototype (`prototype/`): Web Serial port for pyvisa-py, checked on Pyodide in Node.js
  with a mock port, and a JupyterLite site that loads it at kernel start. Findings in `doc/dev/design-notes.md`.
- `prototype/browser/run.py`: runs the phase 1 checks in headless Chromium and Firefox (Playwright),
  which the devcontainer now installs.
- `prototype/pyscript/` and `prototype/browser/run_pyscript.py`: the same checks on the main thread
  with PyScript, where the port is chosen with a button in the page.
- `moz-firefox` in the browser checks: a released Firefox (the devcontainer installs it in `/opt/firefox`).
- `firmware/scpi_stub/`: an SCPI stub for the development board (Waveshare ESP32-S3-DEV-KIT-N16R8-M)
  on both of its ports, the CH343P's UART and the chip's own USB CDC. See `doc/dev/dev-board.md`.
- `board-checks.ipynb` in the prototype's site: checks bulk responses and DTR/RTS with the board.
  The prototype changes DTR/RTS in an order that does not reset ESP32 boards.
