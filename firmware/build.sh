#!/bin/sh
# Builds the SCPI stub for the development board and writes firmware/build/scpi_stub.bin,
# one image to write at address 0x0 (bootloader, partition table and application).
# See doc/dev/dev-board.md.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out="$here/build"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# Waveshare ESP32-S3-DEV-KIT-N16R8-M: 16 MB flash, 8 MB octal PSRAM.
# USBMode=default: the chip's own USB runs TinyUSB (not the hardware CDC/JTAG, which resets the chip
# on some DTR/RTS sequences). CDCOnBoot=default: the sketch starts its own USB CDC port.
fqbn="esp32:esp32:esp32s3:USBMode=default,CDCOnBoot=default,FlashSize=16M,PSRAM=opi,PartitionScheme=app3M_fat9M_16MB"

# Compile a copy: arduino-cli also exports the binaries to a build/ folder in the sketch.
cp -R "$here/scpi_stub" "$tmp/scpi_stub"
arduino-cli compile --fqbn "$fqbn" --build-path "$tmp/build" --output-dir "$tmp/out" "$tmp/scpi_stub"
mkdir -p "$out"
# The merged image is padded with 0xFF to the size of the flash: drop the padding.
python3 - "$tmp/out/scpi_stub.ino.merged.bin" "$out/scpi_stub.bin" <<'PY'
import sys
data = open(sys.argv[1], "rb").read().rstrip(b"\xff")
data += b"\xff" * (-len(data) % 4096)
open(sys.argv[2], "wb").write(data)
print(f"{sys.argv[2]}: {len(data)} bytes")
PY
