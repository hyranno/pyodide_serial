// SCPI stub for the development board (Waveshare ESP32-S3-DEV-KIT-N16R8-M).
//
// The board shows two serial ports to the host through its USB hub, and the stub answers on both:
//   UART0: through the CH343P USB-serial chip (and its DTR/RTS auto-program circuit).
//   USB:   the ESP32-S3's own USB as a CDC-ACM device (TinyUSB), which reports DTR/RTS and the line coding.
//
// Commands, one per line ("\n"; "\r" is ignored). Headers follow SCPI: short or long form, any case.
//   *IDN?               -> "PYODIDE_SERIAL,SCPI-STUB,<UART0|USB>,<version>"
//   *RST                -> no reply
//   FETCh:ARRay? [n]    -> n bytes (default 4096) of a fixed pattern, then "\n" (same pattern as the mock port)
//   SYSTem:BAUD <n>     -> UART0 only: switch the UART to n bps after this line; no reply. Not kept over a reset
//   SYSTem:BAUD?        -> the current baud rate (UART0) or the host's line coding (USB)
//   SYSTem:BOOT?        -> "<boot count>,<reset reason>,<uptime ms>"
//   SYSTem:ERRor?       -> "0,\"No error\"" or the oldest error
//   DIAGnostic:LINE?    -> USB: "<DTR>,<RTS>,<baud>,<data bits>,<parity>,<stop bits>"; UART0: "<IO0 level>"
//   DIAGnostic:LOG?     -> events since the last read, ";"-separated, then the log is cleared:
//                          "<ms>:USB,<DTR>,<RTS>"            line state from the host (USB port)
//                          "<ms>:CODING,<baud>,<data>,<parity>,<stop>"  line coding from the host (USB port)
//                          "<ms>:IO0,<level>"                 GPIO0 (low while the CH343P has DTR on and RTS off)
//                          "<ms>:USBRX_OVERFLOW,<n>"          bytes dropped by the USB port
//
// The USB port, like most CDC-ACM devices on TinyUSB, sends nothing while the host keeps DTR off:
// the log still records what happened, and can be read once DTR is on.
//
// Build: see doc/dev/dev-board.md.

#include <Arduino.h>
#include <Preferences.h>
#include <USB.h>
#include <esp_system.h>

#if ARDUINO_USB_MODE != 0 || ARDUINO_USB_CDC_ON_BOOT
#error "Build with USBMode=default (USB-OTG, TinyUSB) and CDCOnBoot=default (disabled)"
#endif

static const char *VERSION = "0.1";
static const uint32_t UART_DEFAULT_BAUD = 115200;
static const int IO0_PIN = 0;

USBCDC usbSerial(0);

// ---- Event log (written from the USB event task and the GPIO0 interrupt) ----

struct Event {
  uint32_t ms;
  uint8_t kind;  // 'S' line state, 'C' line coding, 'I' IO0, 'O' RX overflow
  uint32_t a, b, c, d;
};

static const size_t LOG_SIZE = 128;
static Event eventLog[LOG_SIZE];
static size_t logHead = 0, logCount = 0, logDropped = 0;
static portMUX_TYPE logMux = portMUX_INITIALIZER_UNLOCKED;

static void IRAM_ATTR pushEvent(uint8_t kind, uint32_t a, uint32_t b = 0, uint32_t c = 0, uint32_t d = 0) {
  Event e = {millis(), kind, a, b, c, d};
  bool isr = xPortInIsrContext();
  if (isr) {
    portENTER_CRITICAL_ISR(&logMux);
  } else {
    portENTER_CRITICAL(&logMux);
  }
  if (logCount == LOG_SIZE) {
    logHead = (logHead + 1) % LOG_SIZE;
    logCount--;
    logDropped++;
  }
  eventLog[(logHead + logCount) % LOG_SIZE] = e;
  logCount++;
  if (isr) {
    portEXIT_CRITICAL_ISR(&logMux);
  } else {
    portEXIT_CRITICAL(&logMux);
  }
}

static String takeLog() {
  Event copy[LOG_SIZE];
  size_t n, dropped;
  portENTER_CRITICAL(&logMux);
  n = logCount;
  dropped = logDropped;
  for (size_t i = 0; i < n; i++) {
    copy[i] = eventLog[(logHead + i) % LOG_SIZE];
  }
  logHead = logCount = logDropped = 0;
  portEXIT_CRITICAL(&logMux);

  static const char PARITY[] = "NOEMS";
  String out;
  if (dropped) {
    out += "DROPPED," + String(dropped);
  }
  for (size_t i = 0; i < n; i++) {
    const Event &e = copy[i];
    if (out.length()) {
      out += ';';
    }
    out += String(e.ms) + ':';
    switch (e.kind) {
      case 'S': out += "USB," + String(e.a) + ',' + String(e.b); break;
      case 'C':
        out += "CODING," + String(e.a) + ',' + String(e.b) + ',' + String(e.c < 5 ? PARITY[e.c] : '?') + ','
               + String(e.d == 0 ? "1" : e.d == 1 ? "1.5" : "2");
        break;
      case 'I': out += "IO0," + String(e.a); break;
      case 'O': out += "USBRX_OVERFLOW," + String(e.a); break;
    }
  }
  return out;
}

// ---- USB CDC state ----

static volatile bool usbDtr = false, usbRts = false;
static volatile uint32_t usbBaud = 0;
static volatile uint8_t usbDataBits = 0, usbParity = 0, usbStopBits = 0;

static void onUsbEvent(void *, esp_event_base_t base, int32_t id, void *data) {
  if (base != ARDUINO_USB_CDC_EVENTS) {
    return;
  }
  auto *d = (arduino_usb_cdc_event_data_t *)data;
  switch (id) {
    case ARDUINO_USB_CDC_LINE_STATE_EVENT:
      usbDtr = d->line_state.dtr;
      usbRts = d->line_state.rts;
      pushEvent('S', d->line_state.dtr, d->line_state.rts);
      break;
    case ARDUINO_USB_CDC_LINE_CODING_EVENT:
      usbBaud = d->line_coding.bit_rate;
      usbDataBits = d->line_coding.data_bits;
      usbParity = d->line_coding.parity;
      usbStopBits = d->line_coding.stop_bits;
      pushEvent('C', d->line_coding.bit_rate, d->line_coding.data_bits, d->line_coding.parity,
                d->line_coding.stop_bits);
      break;
    case ARDUINO_USB_CDC_RX_OVERFLOW_EVENT: pushEvent('O', d->rx_overflow.dropped_bytes); break;
  }
}

static void IRAM_ATTR onIo0Change() {
  pushEvent('I', digitalRead(IO0_PIN));
}

// ---- Boot information ----

static uint32_t bootCount = 0;

static const char *resetReason() {
  switch (esp_reset_reason()) {
    case ESP_RST_POWERON: return "POWERON";  // also the EN pin (the CH343P's RTS, or the RST button)
    case ESP_RST_EXT: return "EXT";
    case ESP_RST_SW: return "SW";
    case ESP_RST_PANIC: return "PANIC";
    case ESP_RST_INT_WDT: return "INT_WDT";
    case ESP_RST_TASK_WDT: return "TASK_WDT";
    case ESP_RST_WDT: return "WDT";
    case ESP_RST_DEEPSLEEP: return "DEEPSLEEP";
    case ESP_RST_BROWNOUT: return "BROWNOUT";
    case ESP_RST_USB: return "USB";
    default: return "OTHER";
  }
}

// ---- SCPI ----

// True if token matches the mnemonic: its upper-case letters are the short form, the whole is the long form.
static bool matches(const String &token, const char *mnemonic) {
  String longForm(mnemonic), shortForm;
  for (char c : longForm) {
    if (isupper(c) || isdigit(c) || c == '*' || c == '?') {
      shortForm += c;
    }
  }
  String t = token;
  t.toUpperCase();
  longForm.toUpperCase();
  return t == shortForm || t == longForm;
}

// True if header ("A:B:C?") matches the mnemonics, e.g. {"FETCh", "ARRay?"}.
static bool header(const String &h, std::initializer_list<const char *> parts) {
  int start = h.startsWith(":") ? 1 : 0;
  size_t i = 0;
  for (const char *p : parts) {
    int end = h.indexOf(':', start);
    String token = h.substring(start, end < 0 ? h.length() : end);
    if (!matches(token, p)) {
      return false;
    }
    i++;
    if (end < 0) {
      return i == parts.size();
    }
    start = end + 1;
  }
  return false;
}

static uint8_t patternByte(uint32_t i) {
  return 0x41 + ((i * 7 + (i >> 8)) % 26);
}

static String errorQueue[8];
static size_t errorCount = 0;

static void pushError(const char *e) {
  if (errorCount < 8) {
    errorQueue[errorCount++] = e;
  }
}

struct Port {
  const char *name;
  Stream &stream;
  bool isUart;
  String line;
};

static Port uartPort = {"UART0", Serial0, true, ""};
static Port usbPort = {"USB", usbSerial, false, ""};

static void sendPattern(Stream &s, uint32_t n) {
  uint8_t buf[256];
  for (uint32_t i = 0; i < n;) {
    size_t len = min<uint32_t>(sizeof(buf), n - i);
    for (size_t j = 0; j < len; j++) {
      buf[j] = patternByte(i + j);
    }
    size_t sent = s.write(buf, len);
    if (sent == 0) {
      return;  // the host stopped reading (USB), give up
    }
    i += sent;
  }
  s.write('\n');
}

static void execute(Port &port, String cmd) {
  cmd.trim();
  if (cmd.isEmpty()) {
    return;
  }
  int sp = cmd.indexOf(' ');
  String h = sp < 0 ? cmd : cmd.substring(0, sp);
  String arg = sp < 0 ? "" : cmd.substring(sp + 1);
  arg.trim();
  Stream &s = port.stream;

  if (header(h, {"*IDN?"})) {
    s.printf("PYODIDE_SERIAL,SCPI-STUB,%s,%s\n", port.name, VERSION);
  } else if (header(h, {"*RST"})) {
    // nothing to reset
  } else if (header(h, {"FETCh", "ARRay?"})) {
    long n = arg.isEmpty() ? 4096 : arg.toInt();
    if (n < 0 || n > 16 * 1024 * 1024) {
      pushError("-222,\"Data out of range\"");
      return;
    }
    sendPattern(s, n);
  } else if (header(h, {"SYSTem", "BAUD"})) {
    long baud = arg.toInt();
    if (!port.isUart) {
      pushError("-221,\"Settings conflict; the USB port has no baud rate\"");
    } else if (baud < 300 || baud > 5000000) {
      pushError("-222,\"Data out of range\"");
    } else {
      Serial0.flush();
      Serial0.updateBaudRate(baud);
    }
  } else if (header(h, {"SYSTem", "BAUD?"})) {
    s.printf("%lu\n", port.isUart ? (unsigned long)Serial0.baudRate() : (unsigned long)usbBaud);
  } else if (header(h, {"SYSTem", "BOOT?"})) {
    s.printf("%lu,%s,%lu\n", (unsigned long)bootCount, resetReason(), (unsigned long)millis());
  } else if (header(h, {"SYSTem", "ERRor?"}) || header(h, {"SYSTem", "ERRor", "NEXT?"})) {
    if (errorCount == 0) {
      s.print("0,\"No error\"\n");
    } else {
      s.print(errorQueue[0] + "\n");
      for (size_t i = 1; i < errorCount; i++) {
        errorQueue[i - 1] = errorQueue[i];
      }
      errorCount--;
    }
  } else if (header(h, {"DIAGnostic", "LINE?"})) {
    if (port.isUart) {
      s.printf("%d\n", digitalRead(IO0_PIN));
    } else {
      s.printf("%d,%d,%lu,%u,%u,%u\n", usbDtr, usbRts, (unsigned long)usbBaud, usbDataBits, usbParity, usbStopBits);
    }
  } else if (header(h, {"DIAGnostic", "LOG?"})) {
    s.print(takeLog() + "\n");
  } else {
    pushError("-113,\"Undefined header\"");
  }
}

static void poll(Port &port) {
  while (port.stream.available()) {
    char c = port.stream.read();
    if (c == '\n') {
      String cmd = port.line;
      port.line = "";
      execute(port, cmd);
    } else if (c != '\r' && port.line.length() < 256) {
      port.line += c;
    }
  }
}

void setup() {
  Preferences prefs;
  prefs.begin("scpi_stub", false);
  bootCount = prefs.getUInt("boots", 0) + 1;
  prefs.putUInt("boots", bootCount);
  prefs.end();

  Serial0.setRxBufferSize(1024);
  Serial0.setTxBufferSize(4096);
  Serial0.begin(UART_DEFAULT_BAUD);

  usbSerial.enableReboot(false);  // no download mode on the 1200 bps touch or DTR/RTS sequences
  usbSerial.setRxBufferSize(1024);
  usbSerial.onEvent(onUsbEvent);
  usbSerial.begin();
  USB.manufacturerName("pyodide_serial");
  USB.productName("SCPI stub");
  USB.begin();

  pinMode(IO0_PIN, INPUT);
  attachInterrupt(IO0_PIN, onIo0Change, CHANGE);
}

void loop() {
  poll(uartPort);
  poll(usbPort);
  delay(1);
}
