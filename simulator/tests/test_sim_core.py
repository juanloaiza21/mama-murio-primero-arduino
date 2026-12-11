"""Pruebas del núcleo del simulador, con reloj y salida falsos (sin serial)."""
import random

import pytest

import papa_sim as ps


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t

    def advance(self, dt, sim=None, step=0.005):
        end = self.t + dt
        while self.t < end - 1e-9:
            self.t = min(end, self.t + step)
            if sim:
                sim.tick()


@pytest.fixture
def rig():
    clock = Clock()
    out = []
    sim = ps.ArduinoSim(out.append, clock=clock, rng=random.Random(7))
    return sim, clock, out


def test_boot_sequence_ready_then_hook_state_then_heartbeat(rig):
    sim, clock, out = rig
    assert out == ["READY"]
    clock.advance(0.049, sim)
    assert out == ["READY"]            # aún dentro del antirrebote
    clock.advance(0.011, sim)
    assert out == ["READY", "DOWN"]    # estado inicial del colgador
    clock.advance(0.95, sim)
    assert out[-1] == "HB"


def test_boot_reports_up_when_started_with_phone_lifted():
    clock, out = Clock(), []
    sim = ps.ArduinoSim(out.append, clock=clock, hook_up=True)
    clock.advance(0.1, sim)
    assert out[:2] == ["READY", "UP"]


def test_heartbeat_every_second_without_drift(rig):
    sim, clock, out = rig
    clock.advance(10.01, sim)  # el 1.er HB sale a 1 s del arranque
    assert out.count("HB") == 10


def test_pick_up_sends_single_up_even_right_after_boot(rig):
    sim, clock, out = rig
    sim.pick_up()
    clock.advance(0.2, sim)
    assert out.count("UP") == 1 and "DOWN" not in out   # sin el UP duplicado del arranque


def test_up_down_only_on_change(rig):
    sim, clock, out = rig
    clock.advance(0.1, sim)
    out.clear()
    assert sim.pick_up() and not sim.pick_up()
    assert sim.hang_up() and not sim.hang_up()
    assert out == ["UP", "DOWN"]


def test_hit_message_and_ranges(rig):
    sim, clock, out = rig
    out.clear()
    for _ in range(50):
        clock.advance(0.3, sim)
        assert sim.hit()
    hits = [m for m in out if m.startswith("HIT,")]
    assert len(hits) == 50
    for m in hits:
        _, s, f = m.split(",")
        assert 1 <= int(s) <= 4 and 0 <= int(f) <= 1023


def test_explicit_sensor_and_force(rig):
    sim, clock, out = rig
    out.clear()
    assert sim.hit(3, 777)
    assert out == ["HIT,3,777"]


def test_hits_inside_dead_time_are_ignored(rig):
    sim, clock, out = rig
    out.clear()
    assert sim.hit(1, 500)
    clock.advance(0.2)
    assert not sim.hit(2, 500)
    clock.advance(0.06)
    assert sim.hit(2, 500)
    assert out == ["HIT,1,500", "HIT,2,500"]


def test_dead_time_follows_lock_setting(rig):
    sim, clock, out = rig
    sim.feed(b"LOCK,1000\n")
    out.clear()
    assert sim.hit(1, 500)
    clock.advance(0.9)
    assert not sim.hit(1, 500)
    clock.advance(0.2)
    assert sim.hit(1, 500)


def test_dial_only_when_phone_is_lifted(rig):
    sim, clock, out = rig
    out.clear()
    assert not sim.dial(5)
    sim.pick_up()
    assert sim.dial(0) and sim.dial(9)
    assert not sim.dial(10)
    assert out == ["UP", "DIAL,0", "DIAL,9"]


def test_commands_get_thr_lock_win(rig):
    sim, _, out = rig
    out.clear()
    sim.feed(b"GET\nTHR,80\nLOCK,400\nWIN,35\n")
    assert out == ["CFG,60,250,20", "CFG,80,250,20", "CFG,80,400,20", "CFG,80,400,35"]


def test_command_errors(rig):
    sim, _, out = rig
    out.clear()
    sim.feed(b"THR,0\nTHR,1024\nLOCK,5001\nWIN,0\nWIN,201\nRAW,2\nBANANA\nTHR\nSAVE,1\n")
    assert out == ["ERR,RANGE"] * 6 + ["ERR,SYNTAX"] * 3


def test_commands_accept_crlf_case_and_split_chunks(rig):
    sim, _, out = rig
    out.clear()
    sim.feed(b"get\r\nthr,")
    sim.feed(b"70\r\n")
    assert out == ["CFG,60,250,20", "CFG,70,250,20"]


def test_line_longer_than_31_chars_is_syntax_error(rig):
    sim, _, out = rig
    out.clear()
    sim.feed(b"A" * 32 + b"\nGET\n")
    assert out == ["ERR,SYNTAX", "CFG,60,250,20"]
    out.clear()
    sim.feed(b"THR,5" + b" " * 26 + b"\n")  # 31 caracteres: aún cabe
    assert out == ["CFG,5,250,20"]


def test_save_persists_across_reboot_but_unsaved_does_not(rig):
    sim, clock, out = rig
    sim.feed(b"THR,90\nSAVE\nTHR,120\n")
    sim.boot()
    out.clear()
    sim.feed(b"GET\n")
    assert out == ["CFG,90,250,20"]


def test_raw_mode_streams_at_50hz_and_stops(rig):
    sim, clock, out = rig
    clock.advance(0.2, sim)
    out.clear()
    sim.feed(b"RAW,1\n")
    assert out == ["OK,RAW,1"]
    out.clear()
    clock.advance(1.0, sim)
    frames = [m for m in out if m.startswith("RAW,")]
    assert 48 <= len(frames) <= 51
    for m in frames:
        vals = m.split(",")[1:]
        assert len(vals) == 4 and all(0 <= int(v) <= 1023 for v in vals)
    sim.feed(b"RAW,0\n")
    out.clear()
    clock.advance(0.5, sim)
    assert not any(m.startswith("RAW,") for m in out)


def test_raw_mode_shows_the_hit_spike_on_the_right_channel(rig):
    sim, clock, out = rig
    sim.feed(b"RAW,1\n")
    clock.advance(0.1, sim)
    out.clear()
    sim.hit(3, 600)
    clock.advance(0.1, sim)
    frames = [list(map(int, m.split(",")[1:])) for m in out if m.startswith("RAW,")]
    assert max(f[2] for f in frames) >= 600
    assert all(f[0] < 20 and f[1] < 20 and f[3] < 20 for f in frames)


def test_unplugged_sends_nothing_and_reconnect_restarts_with_ready(rig):
    sim, clock, out = rig
    clock.advance(0.1, sim)
    sim.set_unplugged(True)
    out.clear()
    sim.pick_up()
    sim.hit(1, 500)
    clock.advance(5.0, sim)
    assert out == []
    sim.set_unplugged(False)       # al enchufarlo, el Uno arranca de nuevo
    assert out == ["READY"]
    clock.advance(0.1, sim)
    assert out == ["READY", "UP"]  # y vuelve a informar el estado del colgador


def test_line_assembler_basic():
    a = ps.LineAssembler()
    assert a.push(b"GE") == []
    assert a.push(b"T\r\n\r\n\n") == ["GET"]
    assert a.push(b"X" * 40 + b"\n") == [None]
    assert a.push(b"OK\n") == ["OK"]


@pytest.mark.parametrize("line,expected", [
    ("THR,45", ("THR", 45)), ("lock,300", ("LOCK", 300)), ("  Win , 25  ", ("WIN", 25)),
    ("RAW,1", ("RAW", 1)), ("SAVE", ("SAVE", None)), ("get", ("GET", None)),
    ("", ("NONE", None)), ("   ", ("NONE", None)),
    ("THR", ("INVALID", None)), ("THR,", ("INVALID", None)), ("THR,-5", ("INVALID", None)),
    ("THR,5,6", ("INVALID", None)), ("SAVE,1", ("INVALID", None)), ("HOLA", ("INVALID", None)),
    ("THR,99999999999", ("THR", 65535)), (",5", ("INVALID", None)),
])
def test_parse_command_table(line, expected):
    assert ps.parse_command(line) == expected


def test_script_parsing_waits_and_dial_tokens():
    clock = Clock()
    s = ps.Script(ps.Script.parse("u w2 m7 c"), clock)
    keys = []
    for _ in range(40):
        k = s.next_key()
        if k:
            keys.append(k)
        clock.t += 0.1
    assert keys == ["u", "m", "7", "c"]
    assert s.finished


def test_script_wait_is_respected_and_loop_repeats():
    clock = Clock()
    s = ps.Script(["h", "w1"], clock, loop=True)
    assert s.next_key() == "h"
    assert s.next_key() is None          # esperando
    clock.t += 1.01
    assert s.next_key() == "h"           # dio la vuelta
    assert not s.finished


def test_auto_session_has_four_hits_between_up_and_down():
    toks = ps.auto_session(gap=3, final_wait=12)
    assert toks[0] == "u" and "c" in toks
    assert toks.count("h") == 4
    assert toks.index("c") > max(i for i, t in enumerate(toks) if t == "h")
