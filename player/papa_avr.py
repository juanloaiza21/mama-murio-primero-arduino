"""papa_avr — el Arduino Uno emulado: el firmware REAL en simavr (ver simulator/papa_avr.c).

EmulatedArduino tiene la misma interfaz que el puerto serial del reproductor (read, send,
open, close) y además las «manos» del visitante: descolgar, golpear, marcar.
"""
import collections
import glob
import os
import random
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'simulator' / 'papa_avr.c'
BINARY = ROOT / 'player' / 'build' / ('papa_avr.exe' if os.name == 'nt' else 'papa_avr')
FIRMWARE = ROOT / 'firmware' / '.pio' / 'build' / 'uno' / 'firmware.elf'
CONFIG_H = ROOT / 'firmware' / 'include' / 'config.h'
MSYS_GCC = Path('C:/msys64/ucrt64/bin/gcc.exe')


class EmulatorUnavailable(Exception):
    pass


def find_simavr():
    """(carpeta de cabeceras, carpeta de libsimavr.a o None). Se puede forzar con las mismas
    variables que usan las pruebas: PAPA_SIMAVR_INCLUDE y PAPA_SIMAVR_LIBDIR."""
    include = os.environ.get('PAPA_SIMAVR_INCLUDE')
    if include:
        return include, os.environ.get('PAPA_SIMAVR_LIBDIR')
    if os.name == 'nt':
        for base in glob.glob('C:/msys64/home/*/build/simavr/simavr'):
            libs = glob.glob(base + '/obj-*mingw32')
            if libs and os.path.exists(base + '/sim/sim_avr.h'):
                return base + '/sim', libs[0]
    elif os.path.exists('/usr/include/simavr/sim_avr.h'):
        return '/usr/include/simavr', None
    raise EmulatorUnavailable('no encuentro simavr (define PAPA_SIMAVR_INCLUDE y PAPA_SIMAVR_LIBDIR; '
                              'ver README, «Arduino emulado»)')


def build(force=False):
    """Compila el emulador si hace falta y devuelve la ruta del ejecutable."""
    if not force and BINARY.exists() and BINARY.stat().st_mtime >= SOURCE.stat().st_mtime:
        return BINARY
    include, libdir = find_simavr()
    gcc = str(MSYS_GCC) if os.name == 'nt' and MSYS_GCC.exists() else shutil.which('gcc')
    if not gcc:
        raise EmulatorUnavailable('falta gcc')
    BINARY.parent.mkdir(exist_ok=True)
    command = [gcc, '-O2', '-Wall', '-I', include, '-o', str(BINARY), str(SOURCE)]
    if libdir:
        command += ['-L', libdir]
    command += ['-lsimavr', '-lelf', '-lpthread']
    if os.name == 'nt':
        command += ['-static', '-lws2_32']
    env = dict(os.environ, PATH=os.path.dirname(gcc) + os.pathsep + os.environ.get('PATH', ''))
    result = subprocess.run(command, capture_output=True, text=True, env=env)
    if result.returncode != 0:
        raise EmulatorUnavailable('no se pudo compilar el emulador:\n' + result.stderr[-800:])
    return BINARY


def lifted_level(config=CONFIG_H):
    """Nivel de D2 con el teléfono descolgado, según el config.h del firmware: el teléfono
    emulado se «cablea» como el firmware supone (en la obra eso hay que comprobarlo)."""
    match = re.search(r'^\s*#define\s+HOOK_UP_LEVEL\s+(LOW|HIGH)', config.read_text(encoding='utf-8'), re.M)
    return 1 if match and match.group(1) == 'HIGH' else 0


class EmulatedArduino:
    def __init__(self, log=print, firmware=FIRMWARE, rng=None):
        if not Path(firmware).exists():
            raise EmulatorUnavailable('falta el firmware compilado (%s): ejecuta «pio run» en firmware/' % firmware)
        self.log = log
        self.rng = rng or random.Random()
        self.up_level = lifted_level()
        self.lifted = False
        self.plugged = True
        self.led_until = 0.0
        self.last_signal = 'ninguna todavía'
        self.monitor = collections.deque(maxlen=200)      # ('->' | '<-', línea), sin HB
        self.last_heartbeat = 0.0
        self._is_open = True
        self._buffer = bytearray()
        self._partial = b''
        self._lock = threading.Lock()
        env = dict(os.environ)
        self.process = subprocess.Popen([str(build()), str(firmware)], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                                        bufsize=0, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self._command('hook %d' % (1 - self.up_level))        # arranca colgado
        threading.Thread(target=self._read_serial, daemon=True).start()
        threading.Thread(target=self._read_events, daemon=True).start()

    # -- hilos --------------------------------------------------------------
    def _read_serial(self):
        while True:
            data = self.process.stdout.read(256)
            if not data:
                break
            with self._lock:
                if self.plugged and self._is_open:
                    self._buffer += data

    def _read_events(self):
        for raw in self.process.stderr:
            line = raw.decode('utf-8', 'replace').strip()
            if line == 'LED 1':
                self.led_until = time.monotonic() + 0.25
            elif line and not line.startswith('LED') and not line.startswith('Loaded'):
                self.log('emulador: ' + line)

    def _command(self, text):
        try:
            self.process.stdin.write((text + '\n').encode('ascii'))
        except (OSError, ValueError):
            self.log('ERROR: el emulador se cerró')

    # -- como un puerto serial ----------------------------------------------
    def open(self):
        if not self._is_open:
            self._is_open = True
            if self.plugged:
                self._command('reset')          # abrir el puerto reinicia un Uno (línea DTR)

    def close(self):
        self._is_open = False
        with self._lock:
            self._buffer = bytearray()
            self._partial = b''

    def read(self):
        with self._lock:
            data, self._buffer = bytes(self._buffer), bytearray()
        lines = (self._partial + data).split(b'\n')
        self._partial = lines.pop()
        for line in lines:
            text = line.decode('ascii', 'replace').strip()
            if text == 'HB':
                self.last_heartbeat = time.monotonic()
            elif text:
                self.monitor.append(('->', text))
        return data

    def send(self, line):
        if self.plugged and self._is_open:
            self.monitor.append(('<-', line))
            self._command('tx ' + line)

    def stop(self):
        if self.process.poll() is None:
            self._command('quit')
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()

    # -- lo que hace el visitante -------------------------------------------
    def lift(self):
        self.lifted = True
        self.last_signal = 'D2 colgador: descolgado (nivel %d)' % self.up_level
        self._command('hook %d' % self.up_level)

    def hang(self):
        self.lifted = False
        self.last_signal = 'D2 colgador: colgado (nivel %d)' % (1 - self.up_level)
        self._command('hook %d' % (1 - self.up_level))

    def hit(self, sensor, millivolts=None):
        millivolts = millivolts or self.rng.randint(700, 4200)
        self.last_signal = 'A%d (PZ%d): pulso de %.1f V, 3 ms' % (sensor - 1, sensor, millivolts / 1000.0)
        self._command('hit %d %d' % (sensor - 1, millivolts))

    def dial(self, digit):
        self.last_signal = 'D3 disco: %d pulsos' % (digit or 10)
        self._command('dial %d' % digit)

    def toggle_usb(self):
        self.plugged = not self.plugged
        self.last_signal = 'USB enchufado' if self.plugged else 'USB desenchufado'
        self.log(self.last_signal)
        with self._lock:
            self._buffer = bytearray()
            self._partial = b''
        if self.plugged:
            self._command('reset')
