// Runs checks.py on Pyodide in Node.js (which has JSPI), with mocks as navigator.serial and navigator.usb.
// Usage: uv build --wheel && cd tests/node && npm ci && node run.mjs
// The wheel is loaded and activated before pyserial and PyUSB are there, as a JupyterLite site does.
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadPyodide } from "pyodide";
import { MockSerialPort } from "./mock_port.mjs";
import { MockUsbDevice } from "./mock_usb.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const dist = path.resolve(here, "../../dist");
const wheels = readdirSync(dist).filter((name) => /^pyodide_serial-.*\.whl$/.test(name));
if (wheels.length !== 1) throw new Error(`expected one wheel in ${dist}, found ${wheels.length}`);

const ports = [new MockSerialPort(0x1a86, 0x55d3), new MockSerialPort(0x303a, 0x1001)];
Object.defineProperty(globalThis.navigator, "serial", {
  value: { getPorts: async () => [...ports] },
  configurable: true,
});
const usbDevice = new MockUsbDevice(0x0957, 0x1796, "MY001");
Object.defineProperty(globalThis.navigator, "usb", {
  value: { getDevices: async () => [usbDevice] },
  configurable: true,
});
globalThis.isSecureContext = true;

const py = await loadPyodide({ packages: [path.join(dist, wheels[0])] });
await py.loadPackage(["micropip", "ipython"]);
py.globals.set("ports", py.toPy(ports));
py.globals.set("usb_device", usbDevice);
// What IPython does when it starts: it runs the startup file that the wheel installed.
py.runPython(`
from pathlib import Path
from IPython.core.application import SYSTEM_CONFIG_DIRS
[startup] = [f for d in SYSTEM_CONFIG_DIRS for f in Path(d, "startup").glob("*pyodide-serial.py")]
exec(startup.read_text())
`);
await py.runPythonAsync(`
import micropip
await micropip.install(["pyserial", "pyusb", "pyvisa", "pyvisa-py"])
`);
await py.runPythonAsync(readFileSync(path.join(here, "checks.py"), "utf-8"));
await py.runPythonAsync(readFileSync(path.join(here, "usb_checks.py"), "utf-8"));
// The page for users who try their own device, on the same mock port.
const deviceCheck = readFileSync(path.resolve(here, "../../site/content/device_check.py"));
py.FS.writeFile("device_check.py", deviceCheck);
await py.runPythonAsync(`
import contextlib, io
import device_check
with contextlib.redirect_stdout(io.StringIO()) as output:
    device_check.main(port_name="webserial-1a86-55d3")
print(output.getvalue())
assert "RESULT: OK: the script above works." in output.getvalue()
`);
// Called by a synchronous JavaScript function, Python cannot wait: the message must say so.
py.runPython("check_called_synchronously()");
console.log("OK");
process.exit(0);
