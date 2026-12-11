"""Prueba de extremo a extremo: simulador real + par de puertos virtuales (socat)
+ un lector serial que hace de TouchDesigner. Se omite si no hay socat."""
import os
import shutil
import subprocess
import sys
import time

import pytest

serial = pytest.importorskip("serial")

HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.join(os.path.dirname(HERE), "papa_sim.py")

pytestmark = pytest.mark.skipif(shutil.which("socat") is None or os.name == "nt",
                                reason="necesita socat (Linux/macOS)")


@pytest.fixture
def ports(tmp_path):
    td, sim = str(tmp_path / "td"), str(tmp_path / "sim")
    proc = subprocess.Popen(
        ["socat", "pty,raw,echo=0,link=" + td, "pty,raw,echo=0,link=" + sim],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        if os.path.exists(td) and os.path.exists(sim):
            break
        time.sleep(0.02)
    yield td, sim
    proc.terminate()
    proc.wait(timeout=5)


def read_until(ser, predicate, timeout):
    lines, end = [], time.time() + timeout
    while time.time() < end:
        line = ser.readline().decode(errors="replace").strip()
        if line:
            lines.append(line)
            if predicate(lines):
                break
    return lines


def test_full_exchange_over_virtual_serial_port(ports):
    td, sim_port = ports
    ser = serial.Serial(td, 115200, timeout=0.05)
    proc = subprocess.Popen(
        [sys.executable, "-I", SIM, "--port", sim_port, "--seed", "3", "--script",
         "u w0.3 2 w0.3 h w0.3 m4 w2.5 c w0.3", "--quit-after-script"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        lines = read_until(ser, lambda ls: "READY" in ls, 5)
        assert "READY" in lines
        ser.write(b"GET\nTHR,90\nRAW,1\n")
        lines += read_until(ser, lambda ls: "DOWN" in ls and "HB" in ls, 8)
        ser.write(b"RAW,0\nSAVE\n")
        lines += read_until(ser, lambda ls: "OK,SAVE" in ls, 3)
    finally:
        proc.wait(timeout=10)
        ser.close()
    assert "UP" in lines and "DOWN" in lines
    assert any(l.startswith("HIT,2,") for l in lines)
    assert sum(l.startswith("HIT,") for l in lines) == 2
    assert "DIAL,4" in lines
    assert "CFG,60,250,20" in lines and "CFG,90,250,20" in lines
    assert "OK,RAW,1" in lines and "OK,RAW,0" in lines and "OK,SAVE" in lines
    assert any(l.startswith("RAW,") for l in lines)
    assert "HB" in lines
    assert lines.index("READY") < lines.index("UP") < lines.index("DOWN")
