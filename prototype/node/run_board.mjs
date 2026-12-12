// Run board_checks.py on Pyodide in Node.js with the mock board, to test the checks themselves.
// Usage: as run.mjs; node run_board.mjs [--usbser] (--usbser: as Windows' own CDC driver does DTR/RTS)
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadPyodide } from "pyodide";
import { MockBoard } from "../checks/mock_board.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const board = new MockBoard({ usbser: process.argv.includes("--usbser") });
Object.defineProperty(globalThis.navigator, "serial", {
  value: { getPorts: async () => board.ports() },
  configurable: true,
});

const wheel = path.resolve(here, "../dist/webserial_proto-0.0.0-py3-none-any.whl");
const py = await loadPyodide({ packages: [wheel] });
py.mountNodeFS("/prototype", path.resolve(here, ".."));
py.runPython("import webserial_proto; webserial_proto.activate()");
await py.loadPackage("micropip");
await py.runPythonAsync(`
import micropip
await micropip.install(["pyvisa", "pyvisa-py", "pyserial"])
import sys
sys.path.insert(0, "/prototype/checks")
import board_checks
board_checks.main()
`);
