"""Pruebas del adaptador de TouchDesigner (papa_io + callbacks) contra un TD simulado."""
import os
import random
import struct

import pytest

from fake_td import build_network
from helpers import Clock


def box(kind, payload):
    return struct.pack(">I4s", 8 + len(payload), kind) + payload


def mp4(seconds):
    mvhd = box(b"mvhd", b"\x00\x00\x00\x00" + struct.pack(">IIII", 0, 0, 1000, int(seconds * 1000)) + b"\0" * 80)
    return box(b"ftyp", b"isom0000") + box(b"moov", mvhd)


@pytest.fixture
def net(tmp_path):
    shorts = tmp_path / "media" / "shorts"
    shorts.mkdir(parents=True)
    for i, dur in enumerate((5, 6, 7), start=1):
        (shorts / ("corto_%02d.mp4" % i)).write_bytes(mp4(dur))
    td = build_network(str(tmp_path))
    clock = Clock(500.0)
    io = td.op('papa_io').module
    io._clock = clock
    io._controller = None
    td.clock = clock
    td.io = io
    td.cb = td.op('serial_callbacks').module
    td.ex = td.op('main_execute').module
    td.cfg = td.op('papa_config').module
    td.advance = lambda secs, step=1 / 60.0: _advance(td, secs, step)
    td.rx = lambda text: td.cb.onReceive(None, 0, text, text.encode())
    td.ex.onFrameStart(1)          # la primera llamada crea el controlador
    return td


def _advance(td, secs, step):
    end = td.clock.t + secs
    next_hb = getattr(td, '_next_hb', td.clock.t)
    while td.clock.t < end - 1e-9:
        td.clock.t += step
        if td.clock.t >= next_hb:
            td.rx('HB')
            next_hb += 1.0
        td.ex.onFrameStart(0)
    td._next_hb = next_hb


def val(td, op, par):
    return getattr(td.op(op).par, par).val


# ---------------------------------------------------------------------------- selfcheck
def test_selfcheck_passes_on_a_complete_network(net, capsys):
    assert net.io.selfcheck() is True
    out = capsys.readouterr().out
    assert 'TODO LISTO' in out and '3 cortos' in out and '5.0 s' in out


def test_selfcheck_reports_a_missing_operator(tmp_path, capsys):
    (tmp_path / "media" / "shorts").mkdir(parents=True)
    td = build_network(str(tmp_path), cam_in=True)
    assert td.op('papa_io').module.selfcheck() is False
    out = capsys.readouterr().out
    assert '✘ falta «cam_in»' in out and 'HAY PROBLEMAS' in out


def test_selfcheck_reports_a_renamed_parameter(net, capsys):
    net.ops['show_level'] = type(net.ops['show_level'])(net, 'show_level', ('alpha',))
    assert net.io.selfcheck() is False
    assert "«show_level» no tiene el parámetro opacity" in capsys.readouterr().out


def test_selfcheck_reports_wrong_output_resolution_and_missing_shorts(tmp_path, capsys):
    (tmp_path / "media" / "shorts").mkdir(parents=True)
    td = build_network(str(tmp_path))
    td.op('out').width, td.op('out').height = 1920, 1080
    assert td.op('papa_io').module.selfcheck() is False
    out = capsys.readouterr().out
    assert '«out» es 1920x1080' in out and 'no hay cortos' in out


# ---------------------------------------------------------------------------- arranque
def test_startup_applies_texts_and_starts_black(net):
    assert val(net, 'hint_text', 'text') == 'GOLPEA LA TV'
    assert val(net, 'final_text', 'text').startswith('¿Quién serías ahora')
    assert val(net, 'show_level', 'opacity') == 0
    assert val(net, 'mosh_cross', 'cross') == 0


def test_serial_port_from_config_is_applied_only_if_set(tmp_path):
    (tmp_path / "media" / "shorts").mkdir(parents=True)
    td = build_network(str(tmp_path))
    td.op('papa_config').module.SERIAL_PORT = '/tmp/ttyPAPA_TD'
    io = td.op('papa_io').module
    io._clock = Clock()
    io.get()
    assert td.op('serial1').par.port.val == '/tmp/ttyPAPA_TD'


# ---------------------------------------------------------------------------- una sesión completa
def test_full_session_drives_every_operator(net):
    td = net
    td.rx('READY\n')
    assert td.op('serial1').sent == ['GET\n']            # pide su configuración al conectar
    td.advance(0.2)

    td.rx('UP')                                          # empieza un corto
    td.advance(0.5)
    path = val(td, 'movie', 'file')
    assert path.startswith(td.project.folder.replace('\\', '/')) and path.endswith('.mp4')
    assert val(td, 'audio_in', 'file') == path and val(td, 'audio_in', 'play') == 1
    assert td.op('audio_in').par.cuepulse.pulses == 1
    assert val(td, 'show_level', 'opacity') == 1          # fundido de entrada ya completo
    assert 0.3 < val(td, 'movie', 'index') < 0.7          # la imagen avanza con el reloj

    dur = {'corto_01.mp4': 5, 'corto_02.mp4': 6, 'corto_03.mp4': 7}[os.path.basename(path)]
    td.advance(dur + 0.5)                                 # termina el corto
    assert val(td, 'movie', 'index') == pytest.approx(dur - 0.04)   # imagen detenida al final
    assert val(td, 'audio_in', 'play') == 0
    assert val(td, 'hint_level', 'opacity') == 1          # GOLPEA LA TV

    td.rx('HIT,2,600')                                    # golpe 1: otro corto
    td.advance(0.5)
    assert val(td, 'hint_level', 'opacity') == 0
    assert val(td, 'cam_in', 'active') == 0 and val(td, 'mosh_cross', 'cross') == 0
    assert val(td, 'audio_in', 'play') == 1

    td.rx('HIT,3,600')                                    # golpe 2: entra la cámara
    td.ex.onFrameStart(0)
    assert val(td, 'cam_in', 'active') == 1
    assert val(td, 'inject_cross', 'cross') == 1.0        # «I-frame» de la cámara
    td.advance(0.5)
    assert 0.3 < val(td, 'mosh_cross', 'cross') < td.cfg.MOSH_AMOUNT        # entrando
    assert val(td, 'inject_cross', 'cross') == pytest.approx(td.cfg.INJECT_AMOUNT)
    td.advance(1.5)
    assert val(td, 'mosh_cross', 'cross') == pytest.approx(td.cfg.MOSH_AMOUNT)

    td.rx('HIT,1,600')                                    # golpe 3
    td.advance(0.3)
    assert val(td, 'final_level', 'opacity') == 0
    td.rx('HIT,4,600')                                    # golpe 4: inscripción
    td.advance(2.0)
    assert val(td, 'final_level', 'opacity') == 1
    assert val(td, 'audio_in', 'play') == 0               # el audio se corta
    assert val(td, 'cam_in', 'active') == 1

    td.advance(10.5)                                      # FINAL_HOLD_S
    assert val(td, 'show_level', 'opacity') == 0 and val(td, 'final_level', 'opacity') == 0
    assert val(td, 'mosh_cross', 'cross') == 0 and val(td, 'cam_in', 'active') == 0
    assert td.op('feedback').par.resetpulse.pulses >= 1   # búfer de feedback limpio


def test_frozen_image_is_the_last_frame_even_with_a_slow_frame_rate(net):
    net.rx('READY')
    net.rx('UP')
    net.advance(0.3)
    dur = {'corto_01.mp4': 5, 'corto_02.mp4': 6, 'corto_03.mp4': 7}[
        os.path.basename(val(net, 'movie', 'file'))]
    net.advance(dur + 2.0, step=1.0)                      # TouchDesigner a 1 fotograma por segundo
    assert val(net, 'movie', 'index') == pytest.approx(dur - 0.04)


def test_audio_can_come_from_a_wav_next_to_the_video(net):
    net.cfg.AUDIO_EXTENSION = '.wav'
    net.rx('READY')
    net.rx('UP')
    net.advance(0.2)
    video = val(net, 'movie', 'file')
    assert video.endswith('.mp4')
    assert val(net, 'audio_in', 'file') == video[:-4] + '.wav'


def test_down_resets_everything_immediately(net):
    net.rx('READY')
    net.rx('UP')
    net.advance(0.5)
    net.rx('HIT,1,500')
    net.rx('HIT,1,500')
    net.advance(2.0)
    net.rx('DOWN')
    net.ex.onFrameStart(0)
    assert val(net, 'show_level', 'opacity') == 0 and val(net, 'mosh_cross', 'cross') == 0
    assert val(net, 'audio_in', 'play') == 0 and val(net, 'cam_in', 'active') == 0


def test_idle_timeout_goes_black(net):
    net.rx('READY')
    net.rx('UP')
    net.advance(7.5 + 10.5)                               # corto más largo + 10 s sin golpes
    assert val(net, 'show_level', 'opacity') == 0


def test_no_hit_restarts_the_clip_from_zero(net):
    net.rx('READY')
    net.rx('UP')
    net.advance(2.0)
    assert val(net, 'movie', 'index') > 1.5
    net.rx('HIT,1,500')
    assert val(net, 'movie', 'index') == 0


# ---------------------------------------------------------------------------- serial
def test_chunked_serial_input_when_messages_are_not_lines(net):
    net.td_cfg = net.op('papa_config').module
    net.td_cfg.SERIAL_MESSAGES_ARE_LINES = False
    net.io._controller = None
    net.ex.onFrameStart(0)
    net.rx('REA')
    net.rx('DY\nU')
    net.rx('P\n')
    assert net.io.get().machine.state == 'PLAYING'


def test_hb_timeout_reopens_the_serial_port_repeatedly(net):
    net.rx('READY')
    net.advance(0.5)
    net._next_hb = float('inf')                           # el Arduino deja de mandar HB
    net.advance(3.5)
    assert not net.io.get().machine.connected
    writes_before = len(net.op('serial1').par.writes)
    net.advance(6.0)
    active = [v for n, v in net.op('serial1').par.writes[writes_before:] if n == 'active']
    assert active.count(0) >= 3 and active.count(1) >= 3
    assert active[:2] == [0, 1]                           # cierra y abre, en ese orden
    assert net.op('status').table()['arduino'] == 'DESCONECTADO'


def test_send_helper_appends_newline(net):
    net.io.send('THR,80')
    assert net.op('serial1').sent[-1] == 'THR,80\n'


def test_commands_never_carry_a_null_byte(net):
    """El send() de TouchDesigner añade un nulo si no se le da terminador, y con ese nulo el
    firmware ignora en silencio todos los comandos siguientes."""
    for command in ('THR,80', 'SAVE', 'RAW,1'):
        net.io.send(command)
    assert not any('\0' in text for text in net.op('serial1').sent)


def test_fake_hb_keeps_the_machine_connected_without_an_arduino(net):
    net.io.fake_hb(True)
    net.io.sim('READY', 'UP')
    net.td_next = net._next_hb = float('inf')             # sin HB reales
    net.advance(30)
    assert net.io.get().machine.connected
    assert val(net, 'show_level', 'opacity') in (0, 1)


def test_sim_helper_injects_arduino_messages(net):
    net.io.sim('READY', 'UP')
    assert net.io.get().machine.state == 'PLAYING'


# ---------------------------------------------------------------------------- tablas del panel
def test_status_and_log_tables_are_filled(net):
    net.rx('READY')
    net.rx('UP')
    net.advance(0.5)
    status = net.op('status').table()
    assert status['state'] == 'PLAYING' and status['arduino'] == 'conectado'
    assert any('corto:' in r[1] for r in net.op('log').rows)


def test_log_table_is_trimmed(net):
    net.td_cfg = net.op('papa_config').module
    net.td_cfg.LOG_ROWS = 20
    for _ in range(100):
        net.rx('BANANA')
    assert net.op('log').numRows <= 20


# ---------------------------------------------------------------------------- robustez
def test_missing_operators_warn_once_and_do_not_crash(tmp_path, capsys):
    (tmp_path / "media" / "shorts").mkdir(parents=True)
    (tmp_path / "media" / "shorts" / "a.mp4").write_bytes(mp4(3))
    td = build_network(str(tmp_path), movie=True, audio_in=True, mosh_cross=True)
    io = td.op('papa_io').module
    io._clock = clock = Clock()
    for line in ('READY', 'UP', 'HIT,1,500', 'HIT,1,500'):
        io.on_serial(line)
        clock.t += 0.1
        io.tick()
    out = capsys.readouterr().out
    assert out.count("no existe el operador «movie»") == 1
    assert 'ERROR' not in out


def test_an_exception_in_a_callback_is_logged_not_raised(net, monkeypatch):
    ctl = net.io.get()
    monkeypatch.setattr(ctl.machine, 'on_line', lambda line: 1 / 0)
    net.rx('UP')                                           # no debe propagar
    assert any('ERROR' in r[1] for r in net.op('log').rows)


def test_fader_moves_linearly_and_clamps():
    from fake_td import build_network as _b
    td = _b('.')
    Fader = td.op('papa_io').module.Fader
    f = Fader()
    f.go(1.0, 2.0)
    f.step(0.5)
    assert f.value == pytest.approx(0.25)
    f.step(5.0)
    assert f.value == 1.0
    f.go(0.0, 1.0)
    f.step(0.25)
    assert f.value == pytest.approx(0.75)
    f.go(0.0, 0)                                           # sin duración = salto
    assert f.value == 0.0
