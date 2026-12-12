# Development board

Checks with real hardware use a Waveshare ESP32-S3-DEV-KIT-N16R8-M (Waveshare 28836) running an SCPI stub
(`firmware/scpi_stub/`).

## Why this board

One USB-C connector shows two serial ports through the board's USB hub (CH334), and they are of the two kinds a
package for Web Serial meets:

| Port | Path | Stands for |
|---|---|---|
| CH343P (VID `1a86`, PID `55d3`) | USB-serial chip → the ESP32-S3's UART0 (GPIO43/44) | devices behind a USB-serial chip (FTDI, CP210x, CH34x, PL2303): baud rate, parity, auto-reset by DTR/RTS |
| The ESP32-S3's own USB (VID `303a`) | CDC-ACM device (TinyUSB) | devices that are a USB CDC device themselves (Raspberry Pi Pico, STM32, many instruments): no real baud rate |

The CH343P is the chip of the electronic load this project was started for.
Its DTR and RTS drive the board's auto-program circuit (two S8050 transistors, as on most ESP32 boards):

| DTR | RTS | Effect |
|---|---|---|
| off | off | runs |
| on | on | runs |
| on | off | GPIO0 low (download mode if the chip resets now) |
| off | on | EN low: the chip resets |

So the firmware can see DTR/RTS of the CH343P only partly (GPIO0, and resets).
The USB port reports DTR, RTS and the line coding that the host sends.

## The SCPI stub

The commands are listed at the top of `firmware/scpi_stub/stub.cpp`. In short:

- `*IDN?` → `PYODIDE_SERIAL,SCPI-STUB,UART0,0.1` or `...,USB,0.1`, depending on the port
- `FETC:ARR? <n>` → `n` bytes of the same pattern as the mock port (`prototype/checks/mock_port.mjs`), then `\n`
- `SYST:BAUD <n>` → the UART switches to `n` bps after this line (UART0 starts at 115200 bps after every reset)
- `SYST:BOOT?` → boot count, reset reason and uptime: tells whether opening or closing a port reset the chip
- `DIAG:LINE?`, `DIAG:LOG?` → DTR/RTS and line coding seen on the USB port, GPIO0 changes

The USB port, like most CDC-ACM devices on TinyUSB, sends nothing while DTR is off.

## Build

In the devcontainer (it has `arduino-cli` and the ESP32 core):

```sh
firmware/build.sh      # writes firmware/build/scpi_stub.bin
```

## Write the firmware

The devcontainer does not see USB devices, so the firmware is written from the host, for example with
[esptool-js](https://espressif.github.io/esptool-js/) in Chrome or Edge:

1. Copy `firmware/build/scpi_stub.bin` to the host (in VS Code: right-click it in the Explorer → Download).
2. Connect the board. Open esptool-js, set the baud rate to 921600, click Connect and choose the CH343 port
   (Windows: "USB-Enhanced-SERIAL CH343" or a "USB Serial Device" with VID `1A86`).
3. Flash Address `0x0`, the file `scpi_stub.bin`, Program.
4. Disconnect, then press RST on the board (or plug it in again).

Or with esptool: `esptool --chip esp32s3 --port COM3 write-flash 0x0 scpi_stub.bin`.

After that, the host shows two ports for the board. The second one (VID `303A`) is the stub's USB port.
Its product name is "SCPI stub", but Windows' Device Manager lists it as "USB Serial Device".

## Run the checks

See "With the development board" in [testing.md](testing.md).
The prototype's site has its own `board-checks.ipynb`, which also measures what the browser and driver do with DTR/RTS
by themselves (see "Run the checks with the board" in [prototype/README.md](../../prototype/README.md)).
