// Run check.py on Pyodide in Node.js, with a mock port as navigator.serial.
// Usage: (cd .. && uv build --wheel -o dist .) && npm install && node run.mjs [baudrate ...]
// The prototype's wheel is loaded like the JupyterLite site does (loadPyodideOptions.packages),
// and activated before pyserial is installed, as the kernel start does.
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadPyodide } from "pyodide";
import { MockSerialPort } from "../checks/mock_port.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const port = new MockSerialPort();
Object.defineProperty(globalThis.navigator, "serial", {
  value: { getPorts: async () => [port], requestPort: async () => port },
  configurable: true,
});

const wheel = path.resolve(here, "../dist/webserial_proto-0.0.0-py3-none-any.whl");
const py = await loadPyodide({ packages: [wheel] });
py.mountNodeFS("/prototype", path.resolve(here, ".."));
py.runPython("import webserial_proto; webserial_proto.activate()");
await py.loadPackage("micropip");
py.globals.set("baudrates", process.argv.slice(2).map(Number));
await py.runPythonAsync(`
import micropip
await micropip.install(["pyvisa", "pyvisa-py", "pyserial"])
import sys
sys.path.insert(0, "/prototype/checks")
import check
check.main(list(baudrates) or None)
`);
console.log("signals set on the mock port:", JSON.stringify(port.signalLog));
