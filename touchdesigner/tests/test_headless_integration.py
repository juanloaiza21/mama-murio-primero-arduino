"""Integración: la máquina de estados REAL contra el SIMULADOR real, por un par de
puertos virtuales (socat). Se omite si no hay socat o pyserial."""
import os
import shutil
import subprocess
import sys
import time

import pytest

pytest.importorskip("serial")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SIM = os.path.join(ROOT, "simulator", "papa_sim.py")
sys.path.insert(0, os.path.join(ROOT, "touchdesigner", "tools"))

import headless                                   # noqa: E402
from helpers import make_cfg                      # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("socat") is None or os.name == "nt",
                                reason="necesita socat (Linux/macOS)")


@pytest.fixture
def ports(tmp_path):
    td, sim = str(tmp_path / "td"), str(tmp_path / "sim")
    proc = subprocess.Popen(["socat", "pty,raw,echo=0,link=" + td, "pty,raw,echo=0,link=" + sim],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        if os.path.exists(td) and os.path.exists(sim):
            break
        time.sleep(0.02)
    yield td, sim
    proc.terminate()
    proc.wait(timeout=5)


@pytest.fixture
def shorts_dir(tmp_path):
    folder = tmp_path / "shorts"
    folder.mkdir()
    if shutil.which("ffmpeg") is None:
        pytest.skip("falta ffmpeg")
    for i in (1, 2, 3):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc=size=160x120:rate=10:duration=%d" % (4 + i), "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", str(folder / ("c%d.mp4" % i))], check=True)
    return str(folder)


def start_sim(port, script):
    return subprocess.Popen([sys.executable, "-I", SIM, "--port", port, "--seed", "4", "--script",
                             script, "--quit-after-script"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def names(io):
    """Órdenes de la máquina, sin los apagados rutinarios del letrero ni el tráfico serial."""
    return [e[0] for e in io.events
            if e[0] not in ("connected", "send") and not (e[0] == "hint" and e[1] is False)]


def test_full_session_with_the_real_machine_and_the_simulator(ports, shorts_dir):
    td, sim_port = ports
    cfg = make_cfg(SHORTS_DIR=shorts_dir)
    out = []
    # Primero se abre el extremo de «TouchDesigner»; el simulador arranca un instante después.
    import threading
    box = {}

    def go():
        box["machine"], box["io"] = headless.run(
            td, shorts_dir, cfg=cfg, quiet=True, seed=2, io_out=out, timeout=20,
            until=lambda m, io: "idle" in names(io)[3:] and names(io).count("final") >= 1)

    t = threading.Thread(target=go)
    t.start()
    time.sleep(0.5)
    sim = start_sim(sim_port, "w0.3 u w0.5 h w0.5 h w0.5 h w0.5 h w0.6 c w0.5")
    t.join(timeout=25)
    sim.wait(timeout=10)
    io = out[0]
    seq = names(io)
    # UP→play, golpe1→play, golpe2→cámara y play (la cámara entra ANTES del corto nuevo, que es
    # el que la arrastra), golpe3→play, golpe4→inscripción y audio cortado, colgar→IDLE.
    assert seq[0] == "idle"
    body = seq[1:]
    assert body[:8] == ["play", "play", "camera", "play", "play", "final", "stop_audio", "idle"], body
    plays = [e[1] for e in io.events if e[0] == "play"]
    assert len(plays) == 4 and all(a != b for a, b in zip(plays, plays[1:]))
    assert ("send", "GET") in io.events                       # al conectar pide su configuración
    assert box["machine"].connected


def test_heartbeat_loss_and_recovery_against_the_simulator(ports, shorts_dir):
    td, sim_port = ports
    cfg = make_cfg(SHORTS_DIR=shorts_dir, HB_TIMEOUT_S=1.6, RECONNECT_S=0.6)
    out = []
    import threading
    box = {}

    def go():
        box["machine"], box["io"] = headless.run(
            td, shorts_dir, cfg=cfg, quiet=True, io_out=out, timeout=20,
            until=lambda m, io: [e for e in io.events if e[0] == "connected"].count(("connected", True)) >= 2)

    t = threading.Thread(target=go)
    t.start()
    time.sleep(0.5)
    # arranca, a los 1.5 s «desenchufa» el Arduino; a los 5 s lo «vuelve a enchufar» (READY)
    sim = start_sim(sim_port, "u w1.5 x w3.5 x w1 c")
    t.join(timeout=25)
    sim.wait(timeout=15)
    io = out[0]
    conn = [e[1] for e in io.events if e[0] == "connected"]
    assert conn[:4] == [False, True, False, True], conn      # arranque → conecta → pierde HB → vuelve
    assert [e[0] for e in io.events].count("close") >= 2     # reintentó abrir el puerto varias veces
    assert [e[0] for e in io.events].count("open") >= 2
    idle_after_loss = [e for e in io.events if e[0] == "idle"]
    assert len(idle_after_loss) >= 2                          # reinició a IDLE al perder el HB
