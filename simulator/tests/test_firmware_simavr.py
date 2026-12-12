"""El firmware REAL (el .elf que compila `pio run`) ejecutándose en un ATmega328P emulado.

A diferencia del resto de pruebas, aquí no se usa ninguna reimplementación: se carga el
binario del Uno en simavr (16 MHz), se le dan tensiones en A0..A3, niveles en D2/D3 y
comandos por la UART, y se comprueba lo que el firmware escribe por el puerto serie y
cuándo enciende el LED. Cubre `main.cpp` (ADC, pines, UART, EEPROM, millis), que las
pruebas nativas no ejecutan.

Requisitos (si falta algo, las pruebas se omiten con el motivo):
  * gcc y las cabeceras/biblioteca de simavr:  apt install simavr libsimavr-dev libelf-dev
  * el firmware compilado:  cd firmware && pio run
    (o PAPA_FIRMWARE_ELF=/ruta/al/firmware.elf)

Supone la configuración de fábrica de config.h: HOOK_UP_LEVEL = LOW (descolgado = contacto
cerrado a GND), THR 60, LOCK 250 ms, WIN 20 ms. Si cambias HOOK_UP_LEVEL a HIGH, las
pruebas del colgador deben invertir los niveles de «pin hook».

Límites: simavr emula el micro y sus periféricos, no la electrónica. No dice nada del
ruido real de los piezos, del rebote real de los contactos ni de los cables.
"""
import os
import re
import shutil
import subprocess
from collections import namedtuple
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
HARNESS_SRC = HERE / 'simavr_harness.c'
DEFAULT_ELF = REPO / 'firmware' / '.pio' / 'build' / 'uno' / 'firmware.elf'
SIMAVR_INCLUDE = Path(os.environ.get('PAPA_SIMAVR_INCLUDE', '/usr/include/simavr'))
# Extras para enlazar si simavr no está instalado en el sistema (p. ej. compilado a mano en
# Windows con MSYS2): PAPA_SIMAVR_LIBDIR=<carpeta con libsimavr.a>
SIMAVR_LIBDIR = os.environ.get('PAPA_SIMAVR_LIBDIR')

Ev = namedtuple('Ev', 't kind text')
LINE = re.compile(r'^(\d+(?:\.\d+)?) (RX|LED|RESET|CRASH)\s*(.*)$')


# ---------------------------------------------------------------------------- fixtures
@pytest.fixture(scope='module')
def elf():
    path = Path(os.environ.get('PAPA_FIRMWARE_ELF', DEFAULT_ELF))
    if not path.exists():
        pytest.skip('falta el firmware compilado (%s): ejecuta «cd firmware && pio run»' % path)
    return path


@pytest.fixture(scope='module')
def harness(tmp_path_factory):
    if shutil.which('gcc') is None:
        pytest.skip('falta gcc')
    if not (SIMAVR_INCLUDE / 'sim_avr.h').exists():
        pytest.skip('faltan las cabeceras de simavr (apt install libsimavr-dev libelf-dev)')
    exe = tmp_path_factory.mktemp('simavr') / 'simavr_harness'
    cmd = ['gcc', '-O1', '-Wall', '-Wextra', '-I', str(SIMAVR_INCLUDE),
           '-o', str(exe), str(HARNESS_SRC)]
    if SIMAVR_LIBDIR:
        cmd += ['-L', SIMAVR_LIBDIR]
    cmd += ['-lsimavr', '-lelf']
    if os.name == 'nt':
        cmd += ['-lws2_32']      # simavr usa sockets (gdb) y en Windows son una biblioteca aparte
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip('no se pudo compilar el arnés de simavr: ' + r.stderr[-300:])
    return exe


@pytest.fixture
def run(harness, elf):
    """run(escenario) -> lista de Ev. El escenario es el texto del arnés (ver su cabecera)."""
    def _run(scenario):
        r = subprocess.run([str(harness), str(elf)], input=scenario, capture_output=True,
                           text=True, timeout=120)
        assert r.returncode == 0, 'el arnés falló (%d): %s %s' % (r.returncode, r.stdout[-200:], r.stderr[-200:])
        events = []
        for line in r.stdout.splitlines():
            m = LINE.match(line)
            if m:
                events.append(Ev(float(m.group(1)), m.group(2), m.group(3)))
        assert not [e for e in events if e.kind == 'CRASH'], 'el micro se colgó'
        return events
    return _run


def rx(events, prefix=None):
    """Mensajes recibidos (texto), opcionalmente solo los que empiezan por `prefix`."""
    out = [e for e in events if e.kind == 'RX']
    return [e for e in out if e.text.startswith(prefix)] if prefix else out


def spike(t, channel, mv, width=3):
    """Un golpe: sube a `mv` y vuelve a 0 `width` ms después."""
    return '%s adc %d %d\n%s adc %d 0\n' % (t, channel, mv, t + width, channel)


def pulses(t0, n, open_ms=40, closed_ms=20):
    """n pulsos del disco desde t0 (el contacto se abre y vuelve a cerrar). Devuelve
    (texto, instante en que se cerró por última vez)."""
    out, t = '', t0
    for _ in range(n):
        out += '%s pin dial 1\n' % t
        t += open_ms
        out += '%s pin dial 0\n' % t
        t += closed_ms
    return out, t - closed_ms


BASE = '0 pin hook 1\n'      # teléfono colgado (contacto abierto, pull-up)


# ---------------------------------------------------------------------------- arranque
def test_boot_sequence_and_heartbeat(run):
    ev = rx(run(BASE + '3200 end\n'))
    texts = [e.text for e in ev]
    assert texts[0] == 'READY'
    assert ev[0].t < 5
    assert texts[1] == 'DOWN'                              # informa el estado del colgador
    assert 50 <= ev[1].t < 65                              # tras el antirrebote de 50 ms
    hbs = [e.t for e in ev if e.text == 'HB']
    assert len(hbs) == 3
    for i, t in enumerate(hbs, start=1):
        assert abs(t - i * 1000) < 5                       # cada segundo, sin deriva


def test_boot_with_handset_already_up_reports_up(run):
    ev = rx(run('0 pin hook 0\n500 end\n'))
    assert [e.text for e in ev[:2]] == ['READY', 'UP']
    assert 50 <= ev[1].t < 65


# ---------------------------------------------------------------------------- golpes
def test_hit_reports_sensor_and_force_after_the_window(run):
    events = run(BASE + spike(300, 2, 2500) + '1000 end\n')
    hits = rx(events, 'HIT')
    assert [h.text.split(',')[:2] for h in hits] == [['HIT', '3']]       # A2 = PZ3
    assert abs(int(hits[0].text.split(',')[2]) - 511) <= 3               # 2500 mV ≈ 511
    assert 318 <= hits[0].t <= 326                                       # ventana de 20 ms


def test_each_sensor_maps_to_its_own_number(run):
    scenario = BASE
    for i in range(4):
        scenario += spike(300 + i * 400, i, 2000)
    hits = rx(run(scenario + '2200 end\n'), 'HIT')
    assert [h.text.split(',')[1] for h in hits] == ['1', '2', '3', '4']


def test_simultaneous_sensors_count_as_one_hit_with_the_strongest(run):
    scenario = BASE + '300 adc 0 1000\n300 adc 1 2000\n302 adc 0 0\n301 adc 1 0\n' + '900 end\n'
    hits = rx(run(scenario), 'HIT')
    assert len(hits) == 1
    _, sensor, force = hits[0].text.split(',')
    assert sensor == '2'
    assert abs(int(force) - 409) <= 3                                    # 2000 mV


def test_dead_time_ignores_a_second_hit_then_accepts_one_after_it(run):
    scenario = (BASE + spike(300, 0, 2000)        # golpe emitido ≈ 321 ms → bloqueo hasta ≈ 571
                + spike(450, 1, 2000)             # dentro del tiempo muerto: se ignora
                + spike(800, 2, 2000)             # después: se acepta
                + '1300 end\n')
    hits = rx(run(scenario), 'HIT')
    assert [h.text.split(',')[1] for h in hits] == ['1', '3']


def test_hit_below_threshold_is_ignored(run):
    # umbral de fábrica 60 cuentas ≈ 293 mV: 250 mV no cuenta, 400 mV sí.
    scenario = BASE + spike(300, 0, 250) + spike(700, 0, 400) + '1200 end\n'
    hits = rx(run(scenario), 'HIT')
    assert len(hits) == 1 and hits[0].t > 700


def test_led_lights_for_about_40_ms_on_each_hit(run):
    events = run(BASE + spike(300, 0, 2000) + '800 end\n')
    leds = [e for e in events if e.kind == 'LED']
    on = [e for e in leds if e.text == '1']
    off = [e for e in leds if e.text == '0' and e.t > 100]
    assert len(on) == 1 and len(off) == 1
    assert 35 <= off[0].t - on[0].t <= 45
    hit = rx(events, 'HIT')[0]
    assert abs(on[0].t - hit.t) < 3                                      # el LED sigue al golpe


# ---------------------------------------------------------------------------- colgador
def test_hook_debounce_ignores_bounces_and_reports_once(run):
    scenario = (BASE + '400 pin hook 0\n410 pin hook 1\n420 pin hook 0\n'   # rebotes
                + '1500 pin hook 1\n1503 pin hook 0\n'                      # glitch de 3 ms
                + '2000 end\n')
    ev = [e for e in rx(run(scenario)) if e.text in ('UP', 'DOWN')]
    assert [e.text for e in ev] == ['DOWN', 'UP']       # el glitch de 3 ms no cambia nada
    assert 468 <= ev[1].t <= 480                        # 50 ms después del último cambio (420)


def test_hang_up_is_reported(run):
    ev = [e for e in rx(run(BASE + '300 pin hook 0\n900 pin hook 1\n1400 end\n'))
          if e.text in ('UP', 'DOWN')]
    assert [e.text for e in ev] == ['DOWN', 'UP', 'DOWN']
    assert 945 <= ev[2].t <= 960


# ---------------------------------------------------------------------------- disco
def _dial_scenario(n, hook_up=True):
    pre = BASE + ('200 pin hook 0\n' if hook_up else '')
    body, last_close = pulses(400, n)
    return pre + body, last_close


@pytest.mark.parametrize('n,digit', [(1, 1), (2, 2), (3, 3), (9, 9), (10, 0)])
def test_dial_digit_from_pulse_count(run, n, digit):
    scenario, last_close = _dial_scenario(n)
    dials = rx(run(scenario + '%s end\n' % (last_close + 800)), 'DIAL')
    assert [d.text for d in dials] == ['DIAL,%d' % digit]
    assert last_close + 295 <= dials[0].t <= last_close + 320   # ≈ 300 ms después del último pulso


def test_two_digits_in_a_row(run):
    a, close_a = pulses(400, 4)
    b, close_b = pulses(close_a + 700, 7)
    dials = rx(run(BASE + '200 pin hook 0\n' + a + b + '%s end\n' % (close_b + 800)), 'DIAL')
    assert [d.text for d in dials] == ['DIAL,4', 'DIAL,7']


def test_dial_is_ignored_with_the_handset_down(run):
    scenario, last_close = _dial_scenario(5, hook_up=False)
    assert rx(run(scenario + '%s end\n' % (last_close + 800)), 'DIAL') == []


def test_hanging_up_in_the_middle_of_a_digit_discards_it(run):
    body, last_close = pulses(400, 3)
    scenario = BASE + '200 pin hook 0\n' + body + '%s pin hook 1\n' % (last_close + 100)
    assert rx(run(scenario + '%s end\n' % (last_close + 900)), 'DIAL') == []


def test_more_than_ten_pulses_are_discarded(run):
    scenario, last_close = _dial_scenario(12)
    assert rx(run(scenario + '%s end\n' % (last_close + 800)), 'DIAL') == []


# ---------------------------------------------------------------------------- comandos
def test_get_and_setters_reply_with_cfg(run):
    scenario = (BASE + '100 tx GET\n200 tx THR,100\n300 tx LOCK,100\n400 tx WIN,5\n'
                + '500 tx thr, 90 \n600 end\n')
    cfg = [e.text for e in rx(run(scenario), 'CFG')]
    assert cfg == ['CFG,60,250,20', 'CFG,100,250,20', 'CFG,100,100,20', 'CFG,100,100,5', 'CFG,90,100,5']


def test_invalid_commands_get_an_error_and_change_nothing(run):
    scenario = (BASE + '100 tx THR,0\n200 tx THR,5000\n300 tx LOCK,9999\n400 tx WIN,0\n'
                + '500 tx foo\n600 tx THR\n700 tx THR,abc\n800 tx GET\n900 end\n')
    ev = [e.text for e in rx(run(scenario)) if e.text.startswith(('ERR', 'CFG'))]
    assert ev == ['ERR,RANGE', 'ERR,RANGE', 'ERR,RANGE', 'ERR,RANGE',
                  'ERR,SYNTAX', 'ERR,SYNTAX', 'ERR,SYNTAX', 'CFG,60,250,20']


def test_new_threshold_changes_what_counts_as_a_hit(run):
    scenario = (BASE + '100 tx THR,200\n' + spike(300, 0, 1000)       # 204 cuentas: justo por encima
                + spike(700, 0, 700)                                   # 143 cuentas: ya no cuenta
                + '1200 end\n')
    hits = rx(run(scenario), 'HIT')
    assert len(hits) == 1 and hits[0].t < 400


def test_new_lock_time_is_applied(run):
    scenario = (BASE + '100 tx LOCK,50\n' + spike(300, 0, 2000)
                + spike(400, 1, 2000) + '900 end\n')                   # 79 ms después > 50 ms
    hits = rx(run(scenario), 'HIT')
    assert [h.text.split(',')[1] for h in hits] == ['1', '2']


def test_command_split_across_the_byte_stream_and_a_long_garbage_line(run):
    scenario = BASE + '100 tx ' + 'X' * 100 + '\n300 tx GET\n500 end\n'
    texts = [e.text for e in rx(run(scenario))]
    assert 'ERR,SYNTAX' in texts and 'CFG,60,250,20' in texts          # se recupera tras la basura


# ---------------------------------------------------------------------------- EEPROM
def test_save_survives_a_reset_and_unsaved_changes_do_not(run):
    scenario = (BASE + '100 tx THR,100\n150 tx LOCK,100\n200 tx WIN,5\n300 tx SAVE\n'
                + '400 tx THR,200\n'                                    # sin SAVE
                + '600 reset\n800 tx GET\n900 end\n')
    ev = rx(run(scenario))
    texts = [e.text for e in ev]
    assert 'OK,SAVE' in texts
    after = [e for e in ev if e.t > 600]
    assert after[0].text == 'READY'
    assert [e.text for e in after if e.text.startswith('CFG')] == ['CFG,100,100,5']


def test_fresh_eeprom_starts_with_defaults_and_second_reset_keeps_saved_values(run):
    scenario = (BASE + '100 tx GET\n200 tx THR,77\n300 tx SAVE\n400 reset\n600 reset\n800 tx GET\n900 end\n')
    cfg = [e.text for e in rx(run(scenario), 'CFG')]
    assert cfg[0] == 'CFG,60,250,20'
    assert cfg[-1] == 'CFG,77,250,20'


def test_saved_threshold_is_used_after_reset(run):
    scenario = (BASE + '100 tx THR,200\n200 tx SAVE\n300 reset\n' + spike(700, 0, 700)    # 143 < 200
                + spike(1200, 0, 1500) + '1800 end\n')                                    # 306 > 200
    hits = rx(run(scenario), 'HIT')
    assert len(hits) == 1 and hits[0].t > 1200


# ---------------------------------------------------------------------------- RAW
def test_raw_mode_streams_every_20_ms_and_stops(run):
    scenario = BASE + '100 tx RAW,1\n150 adc 2 2500\n600 tx RAW,0\n1200 end\n'
    events = run(scenario)
    raws = [e for e in rx(events) if e.text.startswith('RAW,') and e.text.count(',') == 4]
    assert 15 <= len(raws) <= 30
    gaps = [b.t - a.t for a, b in zip(raws, raws[1:])]
    assert all(15 <= g <= 25 for g in gaps)
    assert raws[-1].text == 'RAW,0,0,511,0' or abs(int(raws[-1].text.split(',')[3]) - 511) <= 3
    assert 'OK,RAW,1' in [e.text for e in rx(events)]
    assert 'OK,RAW,0' in [e.text for e in rx(events)]
    assert not [e for e in raws if e.t > 650]                    # tras RAW,0 no llegan más


def test_raw_holds_the_peak_between_frames(run):
    # un golpe de 2 ms entre dos tramas de 20 ms debe verse igualmente (retención de pico)
    scenario = BASE + '100 tx RAW,1\n' + spike(333, 3, 3000, width=2) + '600 end\n'
    vals = [int(e.text.split(',')[4]) for e in rx(run(scenario))
            if e.text.startswith('RAW,') and e.text.count(',') == 4]
    assert max(vals) >= 600                                     # 3000 mV ≈ 613
