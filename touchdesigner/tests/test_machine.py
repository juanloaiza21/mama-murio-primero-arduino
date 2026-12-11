"""Pruebas de la máquina de estados (Python puro, reloj falso)."""
import pytest

import papa_machine as pm
from helpers import Rig, make_shorts, Clock, RecordingIO, make_cfg
from papa_media import Short


# --------------------------------------------------------------------------- arranque
def test_starts_in_idle_black_and_disconnected():
    r = Rig(connect=False)
    assert r.m.state == pm.IDLE and not r.m.connected
    assert r.io.status['arduino'] == 'DESCONECTADO'


def test_idle_stays_black_while_phone_is_down():
    r = Rig()
    r.send('DOWN')
    r.advance(30)
    assert r.m.state == pm.IDLE
    assert r.io.count('play_short') == 0


# --------------------------------------------------------------------------- UP / cortos
def test_up_starts_a_short_and_enters_playing():
    r = Rig()
    r.send('UP')
    assert r.m.state == pm.PLAYING and r.io.count('play_short') == 1
    assert r.io.last('show_hint') == (False,)


def test_second_up_during_a_session_is_ignored():
    r = Rig()
    r.send('UP')
    r.send('UP')
    assert r.io.count('play_short') == 1


def test_never_repeats_the_same_short_twice_in_a_row():
    r = Rig(shorts=make_shorts(3), seed=5, HITS_TO_CAMERA=999, HITS_TO_FINAL=999)
    seq = []
    for _ in range(40):                       # sesiones nuevas
        r.send('UP')
        seq.append(r.io.played()[-1])
        for _ in range(5):                    # y golpes dentro de cada sesión
            r.advance(0.3)
            r.hit()
            seq.append(r.io.played()[-1])
        r.send('DOWN')
    assert all(a != b for a, b in zip(seq, seq[1:]))
    assert len(set(seq)) == 3                 # y salen todos


def test_with_a_single_short_it_repeats_instead_of_failing():
    r = Rig(shorts=make_shorts(1))
    r.send('UP')
    r.hit()
    assert r.io.played() == ['corto_01.mp4'] * 2


def test_short_choice_is_random_not_a_fixed_cycle():
    r = Rig(shorts=make_shorts(5), seed=11)
    seen = set()
    for _ in range(30):
        r.send('UP')
        seen.add(r.io.played()[-1])
        r.send('DOWN')
    assert len(seen) == 5


def test_short_end_freezes_image_and_shows_hint():
    r = Rig()
    r.send('UP')
    dur = r.io.last('play_short')[0].duration
    r.advance(dur - 0.3)
    assert r.m.state == pm.PLAYING and r.io.count('freeze_short') == 0
    r.advance(0.5)
    assert r.m.state == pm.WAITING
    assert r.io.count('freeze_short') == 1 and r.io.last('show_hint') == (True,)


def test_duration_unknown_uses_default_and_warns():
    r = Rig(shorts=[Short('/m/x.mp4', 'x.mp4', None)], DEFAULT_SHORT_SECONDS=4)
    r.send('UP')
    r.advance(3.8)
    assert r.m.state == pm.PLAYING
    r.advance(0.4)
    assert r.m.state == pm.WAITING
    assert any('duración' in l for l in r.io.logs)


def test_no_shorts_degrades_to_waiting_instead_of_crashing():
    r = Rig(shorts=[])
    r.send('UP')
    r.advance(0.3)
    assert r.m.state == pm.WAITING
    assert any('no hay cortos' in l for l in r.io.logs)
    r.hit()                                   # y la experiencia sigue avanzando
    assert r.m.hits == 1


# --------------------------------------------------------------------------- golpes
def test_every_hit_switches_to_another_short():
    r = Rig(HITS_TO_CAMERA=3, HITS_TO_FINAL=3)
    r.send('UP')
    for _ in range(4):
        r.advance(0.5)
        r.hit()
    assert r.io.count('play_short') == 5


def test_hit_while_waiting_hides_the_hint_and_plays_again():
    r = Rig()
    r.send('UP')
    dur = r.io.last('play_short')[0].duration
    r.advance(dur + 2)
    assert r.m.state == pm.WAITING and r.io.last('show_hint') == (True,)
    r.hit()
    assert r.m.state == pm.PLAYING and r.io.last('show_hint') == (False,)
    assert r.io.count('play_short') == 2


def test_hits_are_ignored_in_idle():
    r = Rig()
    r.hit()
    assert r.m.hits == 0 and r.io.count('play_short') == 0


def test_camera_enters_exactly_on_the_configured_hit():
    r = Rig()                                  # HITS_TO_CAMERA = 2
    r.send('UP')
    r.hit()
    assert r.io.count('set_camera') == 0 and not r.m.camera_on
    r.advance(0.4)
    r.hit()
    assert r.io.last('set_camera') == (True,) and r.m.camera_on
    r.advance(0.4)
    r.hit()                                    # 3.er golpe: la cámara sigue, sin repetirse
    assert r.io.count('set_camera') == 1


def test_final_appears_hits_to_final_hits_after_the_camera():
    r = Rig()                                  # 2 + 2 → golpe 4
    r.send('UP')
    for n in range(1, 5):
        r.advance(0.4)
        r.hit()
        if n < 4:
            assert r.m.state == pm.PLAYING and r.io.count('show_final') == 0
    assert r.m.state == pm.FINAL
    assert r.io.last('show_final') == (True,)
    assert r.io.last('show_hint') == (False,)


def test_final_hit_does_not_start_another_short():
    r = Rig()
    r.send('UP')
    for _ in range(3):
        r.advance(0.4)
        r.hit()
    plays = r.io.count('play_short')
    r.advance(0.4)
    r.hit()
    assert r.io.count('play_short') == plays and r.m.state == pm.FINAL


def test_final_mutes_audio_unless_configured_otherwise():
    r = Rig()
    r.send('UP')
    for _ in range(4):
        r.advance(0.4)
        r.hit()
    assert r.io.count('stop_audio') == 1
    r = Rig(FINAL_MUTE_AUDIO=False)
    r.send('UP')
    for _ in range(4):
        r.advance(0.4)
        r.hit()
    assert r.io.count('stop_audio') == 0


def test_hits_during_final_are_ignored():
    r = Rig()
    r.send('UP')
    for _ in range(4):
        r.advance(0.4)
        r.hit()
    n = r.io.count('play_short')
    r.advance(1)
    r.hit()
    assert r.m.state == pm.FINAL and r.io.count('play_short') == n and r.m.hits == 4


def test_short_ending_during_final_does_not_bring_back_the_hint():
    r = Rig(shorts=make_shorts(1, duration=3.0))
    r.send('UP')
    for _ in range(4):
        r.advance(0.2)
        r.hit()
    r.io.clear()
    r.advance(8)                               # el corto de 4 s ya terminó, pero seguimos en FINAL
    assert r.m.state == pm.FINAL
    assert r.io.count('show_hint') == 0        # el letrero no vuelve a aparecer


def test_numbers_come_from_the_config_in_one_place():
    r = Rig(HITS_TO_CAMERA=3, HITS_TO_FINAL=1)
    r.send('UP')
    for n in range(1, 5):
        r.advance(0.4)
        r.hit()
        if n == 2:
            assert not r.m.camera_on
        if n == 3:
            assert r.m.camera_on and r.m.state == pm.PLAYING
    assert r.m.state == pm.FINAL


def test_config_edits_apply_live():
    r = Rig()
    r.send('UP')
    r.advance(0.4)
    r.hit()
    r.cfg.HITS_TO_CAMERA = 5                   # se edita papa_config en marcha
    r.advance(0.4)
    r.hit()
    assert not r.m.camera_on


def test_malformed_hit_values_are_rejected():
    r = Rig()
    r.send('UP')
    for bad in ('HIT', 'HIT,2', 'HIT,x,5', 'HIT,0,5', 'HIT,5,5', 'HIT,2,5000', 'HIT,2,-1'):
        r.send(bad)
    assert r.m.hits == 0
    assert sum('inválido' in l for l in r.io.logs) == 7


# --------------------------------------------------------------------------- colgar
@pytest.mark.parametrize("hits", [0, 1, 3, 4])
def test_down_in_any_state_returns_to_idle(hits):
    r = Rig()
    r.send('UP')
    for _ in range(hits):
        r.advance(0.4)
        r.hit()
    r.io.clear()
    r.send('DOWN')
    assert r.m.state == pm.IDLE and r.m.hits == 0 and not r.m.camera_on
    assert r.io.count('show_idle') == 1


def test_down_while_waiting_returns_to_idle():
    r = Rig()
    r.send('UP')
    r.advance(r.io.last('play_short')[0].duration + 1)
    assert r.m.state == pm.WAITING
    r.send('DOWN')
    assert r.m.state == pm.IDLE


def test_a_new_session_starts_clean_after_hanging_up():
    r = Rig()
    r.send('UP')
    for _ in range(3):
        r.advance(0.4)
        r.hit()
    r.send('DOWN')
    r.io.clear()
    r.send('UP')
    assert r.m.hits == 0 and not r.m.camera_on and r.m.state == pm.PLAYING
    r.hit()
    assert r.io.count('set_camera') == 0        # un solo golpe: todavía no hay cámara


# --------------------------------------------------------------------------- inactividad
def test_idle_timeout_counts_only_while_waiting_for_hits():
    r = Rig()
    r.send('UP')
    dur = r.io.last('play_short')[0].duration
    r.advance(dur - 0.2)
    assert r.m.state == pm.PLAYING             # durante el corto no cuenta
    r.advance(0.4)
    assert r.m.state == pm.WAITING
    r.advance(9.5)
    assert r.m.state == pm.WAITING
    r.advance(0.7)                             # ya pasaron 10 s esperando
    assert r.m.state == pm.IDLE and r.io.count('show_idle') == 1


def test_a_long_short_never_times_out():
    r = Rig(shorts=make_shorts(1, duration=60.0))
    r.send('UP')
    r.advance(55)
    assert r.m.state == pm.PLAYING


def test_hit_resets_the_idle_countdown():
    r = Rig()
    r.send('UP')
    dur = r.io.last('play_short')[0].duration
    r.advance(dur + 9.0)
    assert r.m.state == pm.WAITING
    r.hit()                                    # a 1 s de reiniciar
    assert r.m.state == pm.PLAYING
    r.advance(0.3)
    assert r.m.state == pm.PLAYING
    r.advance(r.io.last('play_short')[0].duration)
    assert r.m.state == pm.WAITING
    r.advance(9.0)
    assert r.m.state == pm.WAITING             # el contador empezó de cero
    r.advance(1.5)
    assert r.m.state == pm.IDLE


def test_idle_timeout_value_comes_from_config():
    r = Rig(IDLE_TIMEOUT_S=3)
    r.send('UP')
    r.advance(r.io.last('play_short')[0].duration + 2.5)
    assert r.m.state == pm.WAITING
    r.advance(1.0)
    assert r.m.state == pm.IDLE


# --------------------------------------------------------------------------- inscripción final
def test_final_inscription_holds_then_resets():
    r = Rig()
    r.send('UP')
    for _ in range(4):
        r.advance(0.4)
        r.hit()
    assert r.m.state == pm.FINAL
    r.advance(9.5)
    assert r.m.state == pm.FINAL
    r.advance(1.0)
    assert r.m.state == pm.IDLE
    assert r.io.last('show_idle') == ()


def test_idle_timeout_does_not_apply_during_final():
    r = Rig(FINAL_HOLD_S=30)
    r.send('UP')
    for _ in range(4):
        r.advance(0.4)
        r.hit()
    r.advance(25)
    assert r.m.state == pm.FINAL


# --------------------------------------------------------------------------- conexión
def test_connected_on_first_ready_or_hb_and_asks_for_config():
    r = Rig(connect=False)
    r.send('READY')
    assert r.m.connected
    assert r.io.last('set_connected') == (True,)
    assert r.io.last('serial_send') == ('GET',)


def test_hb_timeout_disconnects_and_resets_to_idle():
    r = Rig()
    r.send('UP')
    r.hit()
    r.hit()
    assert r.m.camera_on
    r.advance(2.9, hb=False)
    assert r.m.connected
    r.advance(0.3, hb=False)
    assert not r.m.connected and r.m.state == pm.IDLE
    assert r.io.last('set_connected') == (False,)
    assert r.io.count('show_idle') == 1
    assert r.io.status['arduino'] == 'DESCONECTADO'


def test_regular_hb_keeps_the_connection_up_forever():
    r = Rig()
    r.advance(120)
    assert r.m.connected


def test_retries_opening_the_port_every_2_seconds_until_it_returns():
    r = Rig()
    r.advance(3.2, hb=False)                   # se pierde a los ~3 s
    assert not r.m.connected
    lost_at = r.clock.t
    r.io.clear()
    r.advance(10, hb=False, step=0.05)
    closes, opens = r.io.times('serial_close'), r.io.times('serial_open')
    assert len(closes) == 5 and len(opens) in (4, 5)   # el último «abrir» cae justo fuera de la ventana
    gaps = [b - a for a, b in zip(closes, closes[1:])]
    assert all(abs(g - 2.0) < 0.06 for g in gaps), gaps  # exactamente cada 2 s, sin acumular retraso
    assert all(0 < o - c < 0.5 for c, o in zip(closes, opens))     # cierra y abre en dos pasos
    r.send('READY')                            # el Arduino vuelve
    r.io.clear()
    r.advance(10)
    assert r.m.connected and r.io.count('serial_close') == 0 and r.io.count('serial_open') == 0


def test_first_retry_waits_the_full_period_after_the_loss():
    r = Rig()
    r.advance(3.2, hb=False)
    t_lost = r.clock.t
    r.io.clear()
    r.advance(1.8, hb=False, step=0.05)
    assert r.io.count('serial_close') == 0
    r.advance(0.4, hb=False, step=0.05)
    assert r.io.count('serial_close') == 1


def test_tries_to_connect_at_startup_too():
    r = Rig(connect=False)
    r.advance(2.5, hb=False)
    assert r.io.count('serial_close') >= 1 and not r.m.connected


def test_ready_in_the_middle_of_a_session_resets_to_idle():
    r = Rig()
    r.send('UP')
    r.hit()
    r.send('READY')                            # el Arduino se reinició
    assert r.m.state == pm.IDLE


def test_events_resume_after_reconnecting():
    r = Rig()
    r.advance(3.5, hb=False)
    r.send('READY')
    r.send('UP')
    assert r.m.state == pm.PLAYING


# --------------------------------------------------------------------------- disco
def test_dial_is_logged_and_calls_on_dial_with_the_digit():
    calls = []
    r = Rig()
    r.m.dial_hook = calls.append
    r.send('DIAL,7')
    r.send('DIAL,0')
    assert calls == [7, 0]
    assert sum(l.startswith('DIAL ') for l in r.io.logs) == 2


def test_default_on_dial_is_empty_and_harmless():
    assert pm.on_dial(5) is None
    r = Rig()
    r.send('DIAL,3')                           # no hace nada visible
    assert r.m.state == pm.IDLE and r.io.count('play_short') == 0


def test_dial_does_not_change_the_experience_state():
    r = Rig()
    r.send('UP')
    r.hit()
    before = (r.m.state, r.m.hits)
    r.send('DIAL,5')
    assert (r.m.state, r.m.hits) == before


@pytest.mark.parametrize("bad", ["DIAL", "DIAL,10", "DIAL,-1", "DIAL,x"])
def test_invalid_dial_digits_are_rejected(bad):
    calls = []
    r = Rig()
    r.m.dial_hook = calls.append
    r.send(bad)
    assert calls == []


# --------------------------------------------------------------------------- otros mensajes
def test_raw_and_cfg_are_stored_and_unknown_lines_do_not_crash():
    r = Rig()
    r.send('RAW,1,2,3,4')
    assert r.m.last_raw == [1, 2, 3, 4]
    r.send('CFG,60,250,20')
    assert r.m.arduino_cfg == [60, 250, 20]
    for junk in ('', '   ', 'BANANA,1', 'OK,SAVE', 'ERR,RANGE', 'RAW,1,2', '\x00\x01'):
        r.send(junk)
    assert r.m.state == pm.IDLE


def test_lowercase_and_spaces_are_tolerated():
    r = Rig()
    r.send('  up \r')
    assert r.m.state == pm.PLAYING


def test_status_reports_what_the_operator_needs():
    r = Rig()
    r.send('UP')
    r.hit()
    r.hit()
    r.advance(0.5)
    s = r.io.status
    assert s['state'] == pm.PLAYING and s['hits'] == 2 and s['camera'] == 1
    assert s['arduino'] == 'conectado' and s['short'].endswith('.mp4')
    assert float(s['seconds_left']) > 0


# --------------------------------------------------------------------------- línea a línea
def test_line_assembler_per_line_mode_accepts_unterminated_lines():
    a = pm.LineAssembler(messages_are_lines=True)
    assert a.feed('HB') == ['HB']
    assert a.feed('HIT,2,400\r\n') == ['HIT,2,400']
    assert a.feed('UP\nDOWN') == ['UP', 'DOWN']
    assert a.feed(b'HB\n') == ['HB']
    assert a.feed('') == [] and a.feed(None) == []


def test_line_assembler_chunked_mode_joins_partial_lines():
    a = pm.LineAssembler(messages_are_lines=False)
    assert a.feed('HI') == []
    assert a.feed('T,2,') == []
    assert a.feed('400\nHB\nDO') == ['HIT,2,400', 'HB']
    assert a.feed('WN\r\n') == ['DOWN']
