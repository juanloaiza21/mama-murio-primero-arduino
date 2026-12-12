"""El reproductor de verdad (sin ventana) contra el simulador del Arduino, por el cable TCP de
tools/tcp_pair.py: sirve también en Windows. Incluye desenchufar y volver a enchufar."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip('numpy')
pytest.importorskip('cv2')
pytest.importorskip('pygame')
pytest.importorskip('serial')

ROOT = Path(__file__).resolve().parents[2]


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def test_full_session_and_reconnection(tmp_path):
    if not list((ROOT / 'media' / 'shorts').glob('*.mp4')):
        pytest.skip('genera los cortos con tools/make_test_shorts.sh')
    port = free_port()
    url = 'socket://127.0.0.1:%d' % port
    env = dict(os.environ, PYTHONIOENCODING='utf-8', SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy')
    relay = subprocess.Popen([sys.executable, str(ROOT / 'tools' / 'tcp_pair.py'), '--port', str(port)],
                             stdout=subprocess.DEVNULL)
    player = None
    log = tmp_path / 'player.log'
    try:
        time.sleep(0.5)
        with open(log, 'w', encoding='utf-8') as out:
            player = subprocess.Popen(
                [sys.executable, str(ROOT / 'player' / 'papa_player.py'), '--port', url,
                 '--sin-ventana', '--camara', 'prueba', '--segundos', '26', '--seed', '1',
                 '--capturas', str(tmp_path / 'capturas')],
                stdout=out, stderr=subprocess.STDOUT, env=env)
            time.sleep(1.5)
            # sesión completa; luego desenchufa (x) 5 s y vuelve a enchufar
            subprocess.run(
                [sys.executable, str(ROOT / 'simulator' / 'papa_sim.py'), '--port', url, '--seed', '1',
                 '--script', 'u w2 h w2 h w2 h w2 h w3 m7 w1 c w1 x w5 x w3 u w2 c w1',
                 '--quit-after-script'],
                env=env, capture_output=True, timeout=60, check=True)
            player.wait(timeout=60)
    finally:
        for process in (player, relay):
            if process is not None and process.poll() is None:
                process.terminate()
    text = log.read_text(encoding='utf-8')
    expected = ['Arduino CONECTADO', 'empieza la sesión', 'golpe 1', 'golpe 2',
                'entra la cámara con datamoshing', 'golpe 4', 'inscripción final', 'DIAL 7',
                'el visitante colgó', 'Arduino DESCONECTADO', 'Arduino CONECTADO',
                'empieza la sesión']
    position = 0
    for step in expected:
        position = text.find(step, position)
        assert position >= 0, 'falta «%s» en orden. Registro:\n%s' % (step, text)
        position += len(step)
    assert 'ERROR' not in text, text
    assert any((tmp_path / 'capturas').glob('*_FINAL_4.png'))
