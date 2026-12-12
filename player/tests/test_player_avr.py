"""El Arduino EMULADO en tiempo real (firmware.elf real en simavr) y el reproductor contra él.
Se omiten si no hay simavr, gcc o el firmware compilado."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'player'))

import papa_avr  # noqa: E402


@pytest.fixture(scope='module')
def emulator():
    if not papa_avr.FIRMWARE.exists():
        pytest.skip('falta el firmware compilado: cd firmware && pio run')
    try:
        return papa_avr.build()
    except papa_avr.EmulatorUnavailable as exc:
        pytest.skip(str(exc))


def lines_until(board, expected, timeout=6.0):
    """Lee el puerto hasta que aparezca una línea que empiece por `expected`."""
    seen, buffer = [], b''
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        buffer += board.read()
        *complete, buffer = buffer.split(b'\n')
        for raw in complete:
            seen.append(raw.decode('ascii', 'replace').strip())
            if seen[-1].startswith(expected):
                return seen
        time.sleep(0.01)
    pytest.fail('no llegó «%s»; llegó %s' % (expected, seen))


def test_signals_on_the_pins_become_protocol_messages(emulator):
    board = papa_avr.EmulatedArduino()
    try:
        boot = lines_until(board, 'HB')
        assert boot[:2] == ['READY', 'DOWN']
        board.lift()
        lines_until(board, 'UP')
        board.hit(2, 2500)
        hit = lines_until(board, 'HIT')[-1]
        assert hit.startswith('HIT,2,') and 450 <= int(hit.split(',')[2]) <= 520   # 2,5 V de 5 V
        time.sleep(0.4)                                                              # tiempo muerto
        board.dial(7)
        assert lines_until(board, 'DIAL')[-1] == 'DIAL,7'
        board.dial(0)
        assert lines_until(board, 'DIAL')[-1] == 'DIAL,0'
        board.send('GET')
        assert lines_until(board, 'CFG')[-1] == 'CFG,60,250,20'
        board.hang()
        lines_until(board, 'DOWN')
    finally:
        board.stop()
    assert board.process.poll() is not None


def test_player_runs_a_session_on_the_emulated_board(emulator, tmp_path):
    pytest.importorskip('cv2')
    pytest.importorskip('pygame')
    if not list((ROOT / 'media' / 'shorts').glob('*.mp4')):
        pytest.skip('genera los cortos con tools/make_test_shorts.sh')
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    result = subprocess.run(
        [sys.executable, str(ROOT / 'player' / 'papa_player.py'), '--arduino-emulado', '--sin-ventana',
         '--camara', 'prueba', '--seed', '1', '--segundos', '25', '--capturas', str(tmp_path),
         '--guion', 'w1 u w2 1 w2 2 w2 3 w2 4 w3 m7 w2 c w1 x w5 x w3 u w2 c'],
        env=env, capture_output=True, text=True, encoding='utf-8', timeout=90)
    text = result.stdout
    assert result.returncode == 0, result.stderr
    expected = ['Arduino CONECTADO', 'empieza la sesión', '(sensor 1', '(sensor 2',
                'entra la cámara con datamoshing', '(sensor 3', '(sensor 4', 'inscripción final',
                'DIAL 7', 'el visitante colgó', 'Arduino DESCONECTADO', 'Arduino CONECTADO',
                'empieza la sesión']
    position = 0
    for step in expected:
        position = text.find(step, position)
        assert position >= 0, 'falta «%s» en orden. Registro:\n%s' % (step, text)
        position += len(step)
    assert 'ERROR' not in text, text
    assert list(tmp_path.glob('*_FINAL_4.png'))
