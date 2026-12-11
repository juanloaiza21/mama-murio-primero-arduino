"""El simulador debe contestar EXACTAMENTE igual que el firmware.

Compila tests/cmd_replay.cpp con el LineBuffer y el CommandHandler reales del
firmware y compara sus respuestas con las del simulador para el mismo flujo de bytes.
"""
import os
import random
import shutil
import subprocess

import pytest

import papa_sim as ps

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
CORE = os.path.join(ROOT, "firmware", "lib", "papa_core", "src")

pytestmark = pytest.mark.skipif(shutil.which("g++") is None, reason="falta g++")


@pytest.fixture(scope="module")
def replay(tmp_path_factory):
    exe = str(tmp_path_factory.mktemp("conf") / "cmd_replay")
    srcs = [os.path.join(HERE, "cmd_replay.cpp")] + [
        os.path.join(CORE, f) for f in ("command_parser.cpp", "protocol.cpp", "settings.cpp")]
    subprocess.run(["g++", "-std=c++11", "-I", CORE, *srcs, "-o", exe], check=True)
    return exe


def firmware_replies(exe, data: bytes):
    out = subprocess.run([exe], input=data, capture_output=True, check=True).stdout
    return out.decode().splitlines()


def sim_replies(data: bytes):
    out = []
    sim = ps.ArduinoSim(out.append, clock=lambda: 0.0)
    out.clear()  # descarta READY
    sim.feed(data)
    return out


CORPUS = [
    b"GET\n", b"get\n", b"  GeT  \n", b"GET\r\n", b"GET\rGET\r", b"\n\n\n",
    b"THR,1\n", b"THR,1023\n", b"THR,0\n", b"THR,1024\n", b"THR,99999999999\n", b"THR, 45\n",
    b"THR ,45\n", b"THR 45\n", b"THR,45,1\n", b"THR,\n", b"THR\n", b"THR,-1\n", b"THR,4a\n",
    b"LOCK,0\n", b"LOCK,5000\n", b"LOCK,5001\n", b"WIN,1\n", b"WIN,200\n", b"WIN,0\n", b"WIN,201\n",
    b"RAW,0\n", b"RAW,1\n", b"RAW,2\n", b"RAW\n", b"RAW,,1\n", b"SAVE\n", b"SAVE,1\n", b"save\n",
    b"BANANA\n", b"THRX,5\n", b"TH,5\n", b",5\n", b"12\n", b"\t\tTHR,\t7\t\n",
    b"A" * 31 + b"\n", b"A" * 32 + b"\n", b"A" * 100 + b"\nGET\n",
    b"THR,5" + b" " * 26 + b"\n", b"THR,5" + b" " * 27 + b"\n",
    b"THR,70\nLOCK,300\nWIN,40\nGET\nSAVE\nRAW,1\nRAW,0\nGET\n",
]


@pytest.mark.parametrize("data", CORPUS, ids=[repr(c)[:40] for c in CORPUS])
def test_same_replies_as_firmware(replay, data):
    assert sim_replies(data) == firmware_replies(replay, data)


def test_same_replies_on_random_streams(replay):
    rng = random.Random(1234)
    pieces = [b"THR", b"LOCK", b"WIN", b"RAW", b"SAVE", b"GET", b",", b" ", b"0", b"1", b"7", b"250",
              b"1023", b"5001", b"x", b"\n", b"\r\n", b"\r", b"-", b"\t", b"99999"]
    for _ in range(200):
        data = b"".join(rng.choice(pieces) for _ in range(rng.randint(1, 25)))
        assert sim_replies(data) == firmware_replies(replay, data), data
