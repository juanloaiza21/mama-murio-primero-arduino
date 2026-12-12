#!/usr/bin/env python3
"""Corre la MÁQUINA DE ESTADOS REAL (papa_machine) sin TouchDesigner, contra un puerto
serial (el simulador, o el Arduino de verdad). Imprime lo que haría TouchDesigner.

Sirve para ver la lógica de la experiencia funcionando antes de armar la red de nodos:

    # terminal 1:  simulator/virtual_ports.sh
    # terminal 2:  python3 simulator/papa_sim.py --auto
    # terminal 3:  python3 touchdesigner/tools/headless.py
"""
import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))

import papa_config                       # noqa: E402
import papa_machine as pm                # noqa: E402
import papa_media                        # noqa: E402


class ConsoleIO(pm.NullIO):
    """Imprime cada orden de la máquina y la manda por el puerto serial."""

    def __init__(self, ser, shorts_dir, quiet=False):
        self.ser = ser
        self.shorts_dir = shorts_dir
        self.quiet = quiet
        self.events = []                       # (nombre, argumento) para las pruebas
        self.t0 = time.monotonic()

    def _say(self, text):
        if not self.quiet:
            print('[%7.2fs] %s' % (time.monotonic() - self.t0, text), flush=True)

    def _ev(self, name, arg=None):
        self.events.append((name, arg))

    def log(self, message): self._say('· ' + message)
    def list_shorts(self): return papa_media.list_shorts(self.shorts_dir, papa_config.SHORTS_EXTENSIONS)
    def show_idle(self): self._ev('idle'); self._say('■ IDLE: pantalla en negro, sin audio, sin cámara')
    def play_short(self, s): self._ev('play', s.name); self._say('▶ video+audio: %s (%.1f s)' % (s.name, s.duration or 0))
    def freeze_short(self): self._ev('freeze'); self._say('⏸ imagen detenida')
    def stop_audio(self): self._ev('stop_audio'); self._say('🔇 audio cortado')
    def show_hint(self, v): self._ev('hint', v); self._say('letrero GOLPEA LA TV: %s' % ('SÍ' if v else 'no'))
    def set_camera(self, on): self._ev('camera', on); self._say('📷 cámara con datamoshing: %s' % ('ENTRA' if on else 'sale'))
    def show_final(self, v): self._ev('final', v); self._say('✎ INSCRIPCIÓN FINAL: %s' % ('SÍ' if v else 'no'))
    def set_connected(self, c): self._ev('connected', c)

    def serial_send(self, line):
        self._ev('send', line)
        try:
            self.ser.write((line + '\n').encode('ascii'))
        except Exception:
            pass

    def serial_close(self):
        self._ev('close')
        try:
            self.ser.close()
        except Exception:
            pass

    def serial_open(self):
        self._ev('open')
        try:
            self.ser.open()
        except Exception as exc:
            self._say('no pude abrir el puerto: %s' % exc)


def run(port, shorts_dir, cfg=papa_config, until=None, timeout=None, quiet=False, seed=None, io_out=None):
    import random
    import serial

    # serial_for_url acepta nombres normales (COM3, /dev/tty…) y URL como socket://host:puerto
    ser = serial.serial_for_url(port, 115200, timeout=0)
    io = ConsoleIO(ser, shorts_dir, quiet)
    if io_out is not None:
        io_out.append(io)
    machine = pm.Machine(cfg, io, rng=random.Random(seed))
    # Bytes crudos del puerto: pueden llegar partidos (con un COM real, o con socket://, que
    # entrega de a un byte), así que se juntan hasta el salto de línea.
    assembler = pm.LineAssembler(False)
    machine.start()
    end = None if timeout is None else time.monotonic() + timeout
    try:
        while end is None or time.monotonic() < end:
            if ser.is_open:
                try:
                    data = ser.read(ser.in_waiting or 0) if ser.in_waiting else b''
                except Exception:
                    data = b''
                for line in assembler.feed(data):
                    machine.on_line(line)
            machine.tick()
            if until is not None and until(machine, io):
                break
            time.sleep(0.005)
    except KeyboardInterrupt:
        pass
    finally:
        if ser.is_open:
            ser.close()
    return machine, io


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--port', default='COM10' if os.name == 'nt' else '/tmp/ttyPAPA_TD')
    ap.add_argument('--shorts', default=os.path.join(ROOT, papa_config.SHORTS_DIR))
    ap.add_argument('--seed', type=int)
    args = ap.parse_args()
    print('Máquina de estados real, sin TouchDesigner. Puerto: %s. Ctrl+C para salir.' % args.port)
    run(args.port, args.shorts, seed=args.seed)


if __name__ == '__main__':
    main()
