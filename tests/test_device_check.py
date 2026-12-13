"""site/content/device_check.py with simulated devices."""

import json
import re
import sys
from pathlib import Path

import fake_bridge
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "site" / "content"))

import device_check  # noqa: E402

NAME = "webserial-1a86-55d3"


class Device(fake_bridge.Port):
    """Answers each command after 10 ms, once it has started."""

    ending = b"\n"
    boot_time = 0  # s; it restarts at every opening
    boot_text = b""
    baud_rate = 115200

    def __init__(self, answer=b"ACME,Model 1,1234,1.0"):
        super().__init__()
        self.answer = answer
        self.commands = 0

    def on_open(self, options):
        self.baud_now = options["baudRate"]
        self.ready = fake_bridge.clock.now + self.boot_time
        self.incoming.clear()
        if self.boot_text:
            self.receive(self.boot_text, after=self.boot_time / 2)

    def on_write(self, data):
        if fake_bridge.clock.now < self.ready:
            return
        self.commands += 1
        if reply := self.reply(data):
            self.receive(reply, after=0.01)

    def reply(self, data):
        if self.baud_now != self.baud_rate:
            return b"\xfe\x80\x13"
        return self.answer + self.ending


@pytest.fixture
def run(bridge, monkeypatch, capsys):
    monkeypatch.setattr(device_check, "time", bridge.clock)
    monkeypatch.setattr("time.sleep", bridge.clock.sleep)  # for the script that it runs
    monkeypatch.setattr(device_check, "environment", lambda: ("Test Browser", []))

    def run(device, **kwargs):
        bridge.ports.append(device)
        bridge.choice = device
        device_check.main(**kwargs)
        assert not device.is_open
        output = capsys.readouterr().out
        return output, output.splitlines()[-1]

    return run


@pytest.mark.parametrize("ending", [b"\n", b"\r\n", b"\r"])
def test_works(run, ending):
    device = Device()
    device.ending = ending
    output, result = run(device)
    assert result == "RESULT: OK: the script above works."
    assert "100 of 100" in output
    assert f"ASRL{NAME}::INSTR" in output
    assert f"read_termination={json.dumps(ending.decode())}" in output
    assert "sleep" not in output


@pytest.mark.parametrize("text", [b"", b"booting\r\nready\r\n", b"\x80\xff no line ending"])
def test_restarts_when_opened(run, text):
    device = Device()
    device.boot_time = 1.6
    device.boot_text = text
    output, result = run(device)
    assert result.startswith("RESULT: OK, if the script waits"), output
    [wait] = re.findall(r"time\.sleep\((.*)\)", output)
    assert 1.6 < float(wait) <= 3


def test_starts_slowly(run):
    device = Device()
    device.boot_time = 6
    assert run(device)[1].startswith("RESULT: OK, if the script waits")


def test_wrong_baud_rate(run):
    assert "baud rate is probably wrong" in run(Device(), baud_rate=9600)[1]


def test_no_answer(run):
    class Silent(Device):
        def reply(self, data):
            return None

    assert "does not answer" in run(Silent())[1]


def test_no_answer_after_reopening(run):
    class Stuck(Device):
        def on_open(self, options):
            super().on_open(options)
            if len(self.log) > 1:
                self.ready = float("inf")

    assert "does not answer after closing and opening" in run(Stuck())[1]


def test_lost_bytes(run):
    class Lossy(Device):
        def reply(self, data):
            reply = super().reply(data)
            return reply[:-5] if self.commands % 20 == 0 else reply

    output, result = run(Lossy())
    assert result.startswith("RESULT: PROBLEM: 5 of "), output


def test_answer_changes(run):
    class Meter(Device):
        def reply(self, data):
            return b"%d\n" % self.commands

    assert "answers were different" in run(Meter())[1]


@pytest.mark.parametrize(
    ("answer", "ending", "message"),
    [
        (b"*IDN?\r\nACME", b"\r\n", "echo"),
        (b"ACME\nOK", b"\n", "one line"),
        (b"ACME", b"", "no line ending"),
    ],
)
def test_unsuitable_answer(run, answer, ending, message):
    device = Device(answer)
    device.ending = ending
    result = run(device)[1]
    assert result.startswith("RESULT: CANNOT TELL")
    assert message in result


def test_sends_by_itself(run):
    class Logger(Device):
        def on_open(self, options):
            super().on_open(options)
            for i in range(100):
                self.receive(b"21.5 C\r\n", after=i / 2)

    assert run(Logger())[1].startswith("RESULT: RECEIVING WORKS")


def test_without_query(run):
    device = Device()
    device.boot_text = b"hello\n"
    assert run(device, query="")[1].startswith("RESULT: RECEIVING WORKS")
    assert not device.written


def test_port_in_use(run, bridge):
    device = Device()

    def fail(options):
        device.is_open = False
        raise fake_bridge.error("NetworkError: Failed to open serial port.")

    device.on_open = fail
    assert "Close other programs" in run(device)[1]


def test_unusable_browser(run, monkeypatch):
    monkeypatch.setattr(device_check, "environment", lambda: ("Old Browser", ["Web Serial"]))
    _, result = run(Device())
    assert "lacks Web Serial" in result
