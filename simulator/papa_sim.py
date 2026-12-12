#!/usr/bin/env python3
"""Simulador del Arduino de «Mi papá murió primero».

Habla el mismo protocolo serial que el firmware (ver docs/protocol.md) por un
puerto virtual, para probar TouchDesigner sin hardware:

    Linux / macOS:  socat  (simulator/virtual_ports.sh crea el par de puertos)
    Windows:        com0com (par COM10 <-> COM11)

TouchDesigner abre un extremo del par y este simulador abre el otro.

Teclas (sin pulsar Enter):
    1 2 3 4   golpe en el sensor 1 a 4
    h         golpe en un sensor al azar
    u         descolgar el teléfono (UP)
    c         colgar el teléfono (DOWN)
    m<dígito> marcar un dígito: pulsa m y luego 0 a 9 (DIAL)
    a         activar o desactivar el modo auto (sesión completa en bucle)
    x         desenchufar / enchufar el Arduino (desenchufado no envía nada, ni HB)
    r         reiniciar el Arduino (READY otra vez, recarga lo guardado con SAVE)
    v         ver u ocultar HB y RAW en pantalla
    ?         ayuda
    q         salir

El simulador es solo Python estándar más pyserial.
"""
from __future__ import annotations

import argparse
import os
import random
import re
import sys
import time
from typing import Callable, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Constantes: deben coincidir con firmware/include/config.h y lib/papa_core
# ---------------------------------------------------------------------------
BAUD = 115200
HB_PERIOD = 1.0          # HEARTBEAT_MS
RAW_PERIOD = 0.020       # RAW_PERIOD_MS
HOOK_DEBOUNCE = 0.050    # HOOK_DEBOUNCE_MS: el estado inicial se informa tras este tiempo
MAX_LINE = 31            # LineBuffer::kCapacity - 1

LIMITS = {"THR": (1, 1023), "LOCK": (0, 5000), "WIN": (1, 200)}  # settings.h
DEFAULTS = {"THR": 60, "LOCK": 250, "WIN": 20}                   # kDefaultSettings

# ---------------------------------------------------------------------------
# Interpretación de comandos (espejo de parse_command / CommandHandler del firmware)
# ---------------------------------------------------------------------------
_CMD_RE = re.compile(r"^[ \t]*([A-Za-z]*)[ \t]*(?:,[ \t]*([0-9]+))?[ \t]*$")
_NEEDS_ARG = {"THR": True, "LOCK": True, "WIN": True, "RAW": True, "SAVE": False, "GET": False}


def parse_command(line: str) -> Tuple[str, Optional[int]]:
    """Devuelve (tipo, valor). Tipo: THR LOCK WIN SAVE RAW GET NONE INVALID.

    Igual que el firmware: sin distinguir mayúsculas, tolera espacios, satura el
    valor en 65535 y rechaza argumentos de más o de menos.
    """
    m = _CMD_RE.match(line)
    if not m:
        return "INVALID", None
    name, arg = m.group(1).upper(), m.group(2)
    if name == "" and arg is None:
        return "NONE", None
    if name not in _NEEDS_ARG:
        return "INVALID", None
    if _NEEDS_ARG[name] != (arg is not None):
        return "INVALID", None
    return name, (min(int(arg), 65535) if arg is not None else None)


class LineAssembler:
    """Espejo de LineBuffer: \\n, \\r o \\r\\n terminan; vacías se ignoran; > 31 = desborde."""

    def __init__(self) -> None:
        self._buf: List[str] = []
        self._overflow = False

    def push(self, data: bytes) -> List[Optional[str]]:
        """Devuelve una lista: una cadena por línea completa, None por línea desbordada."""
        out: List[Optional[str]] = []
        for byte in data:
            ch = chr(byte)
            if ch in "\r\n":
                if self._overflow:
                    out.append(None)
                elif self._buf:
                    out.append("".join(self._buf))
                self._buf = []
                self._overflow = False
            elif not self._overflow:
                if len(self._buf) >= MAX_LINE:
                    self._overflow = True
                else:
                    self._buf.append(ch)
        return out


# ---------------------------------------------------------------------------
# Núcleo del simulador (sin serial ni teclado: se prueba con reloj y salida falsos)
# ---------------------------------------------------------------------------
class ArduinoSim:
    def __init__(
        self,
        write: Callable[[str], None],
        clock: Callable[[], float] = time.monotonic,
        rng: Optional[random.Random] = None,
        log: Optional[Callable[[str, str], None]] = None,
        hook_up: bool = False,
    ) -> None:
        self._write = write
        self._clock = clock
        self._rng = rng or random.Random()
        self._log = log or (lambda kind, text: None)
        self.hook_up = hook_up
        self.settings = dict(DEFAULTS)
        self.saved = dict(DEFAULTS)  # «EEPROM»
        self.raw_mode = False
        self.unplugged = False
        self._lock_until = 0.0
        self._asm = LineAssembler()
        self._next_hb = 0.0
        self._next_raw = 0.0
        self._hook_report_at: Optional[float] = None
        self._spike: Optional[Tuple[int, int, int]] = None  # (canal, fuerza, tramas restantes)
        self.boot()

    # -- salida ---------------------------------------------------------------
    def _send(self, line: str, kind: str = "tx") -> None:
        if self.unplugged:
            return
        self._write(line)
        self._log(kind, line)

    # -- arranque ---------------------------------------------------------------
    def boot(self) -> None:
        """Equivale a encender o resetear el Arduino."""
        now = self._clock()
        self.settings = dict(self.saved)
        self.raw_mode = False
        self.unplugged = False
        self._asm = LineAssembler()
        self._lock_until = 0.0
        self._spike = None
        self._next_hb = now + HB_PERIOD
        self._next_raw = now + RAW_PERIOD
        self._hook_report_at = now + HOOK_DEBOUNCE  # el estado se informa tras el antirrebote
        self._send("READY")

    def set_unplugged(self, value: bool) -> None:
        """Desenchufar o volver a enchufar el USB. Al enchufarlo, un Uno real se reinicia
        (arranca de cero y manda READY), así que aquí también."""
        was = self.unplugged
        self.unplugged = value
        if was and not value:
            self.boot()

    # -- eventos físicos ------------------------------------------------------------
    def pick_up(self) -> bool:
        if self.hook_up:
            return False
        self.hook_up = True
        self._hook_report_at = None  # el cambio ya se informa aquí: no repetir el del arranque
        self._send("UP")
        return True

    def hang_up(self) -> bool:
        if not self.hook_up:
            return False
        self.hook_up = False
        self._hook_report_at = None
        self._send("DOWN")
        return True

    def hit(self, sensor: Optional[int] = None, force: Optional[int] = None) -> bool:
        """Un golpe. Respeta el tiempo muerto: dentro de él se ignora, como el firmware."""
        now = self._clock()
        if now < self._lock_until:
            return False
        sensor = sensor if sensor is not None else self._rng.randint(1, 4)
        force = force if force is not None else self._rng.randint(250, 1000)
        sensor = max(1, min(4, sensor))
        force = max(0, min(1023, force))
        self._lock_until = now + self.settings["LOCK"] / 1000.0
        self._spike = (sensor - 1, force, 2)  # se ve en las próximas dos tramas RAW
        self._send(f"HIT,{sensor},{force}")
        return True

    def dial(self, digit: int) -> bool:
        """Un dígito marcado. Como el firmware, solo con el teléfono descolgado."""
        if not self.hook_up or not 0 <= digit <= 9:
            return False
        self._send(f"DIAL,{digit}")
        return True

    # -- comandos desde TouchDesigner -------------------------------------------------
    def feed(self, data: bytes) -> None:
        for line in self._asm.push(data):
            if line is None:
                self._log("rx", "(línea demasiado larga)")
                self._send("ERR,SYNTAX")
            else:
                self._log("rx", line)
                self._handle(line)

    def _cfg(self) -> str:
        s = self.settings
        return f"CFG,{s['THR']},{s['LOCK']},{s['WIN']}"

    def _handle(self, line: str) -> None:
        kind, value = parse_command(line)
        if kind == "NONE":
            return
        if kind == "INVALID":
            self._send("ERR,SYNTAX")
        elif kind in LIMITS:
            lo, hi = LIMITS[kind]
            if value is None or not lo <= value <= hi:
                self._send("ERR,RANGE")
            else:
                self.settings[kind] = value
                self._send(self._cfg())
        elif kind == "SAVE":
            self.saved = dict(self.settings)
            self._send("OK,SAVE")
        elif kind == "RAW":
            if value not in (0, 1):
                self._send("ERR,RANGE")
            else:
                self.raw_mode = value == 1
                self._spike = None
                self._next_raw = self._clock() + RAW_PERIOD
                self._send(f"OK,RAW,{value}")
        elif kind == "GET":
            self._send(self._cfg())

    # -- paso del tiempo -----------------------------------------------------------------
    def tick(self) -> None:
        if self.unplugged:
            return
        now = self._clock()
        if self._hook_report_at is not None and now >= self._hook_report_at:
            self._hook_report_at = None
            self._send("UP" if self.hook_up else "DOWN")
        if now >= self._next_hb:
            self._next_hb += HB_PERIOD
            if now >= self._next_hb:  # nos atrasamos mucho: no mandar una ráfaga
                self._next_hb = now + HB_PERIOD
            self._send("HB", kind="hb")
        if self.raw_mode and now >= self._next_raw:
            self._next_raw += RAW_PERIOD
            if now >= self._next_raw:
                self._next_raw = now + RAW_PERIOD
            self._send(self._raw_frame(), kind="raw")

    def _raw_frame(self) -> str:
        values = [self._rng.randint(2, 9) for _ in range(4)]  # ruido de reposo
        if self._spike:
            ch, force, left = self._spike
            values[ch] = min(1023, values[ch] + force)
            self._spike = (ch, force, left - 1) if left > 1 else None
        return "RAW," + ",".join(str(v) for v in values)


# ---------------------------------------------------------------------------
# Entrada de teclado (sin Enter) y guiones de teclas
# ---------------------------------------------------------------------------
class Keyboard:
    """Lee teclas sin bloquear. Si stdin no es un terminal, no entrega teclas."""

    def __init__(self) -> None:
        self._is_tty = sys.stdin.isatty()
        self._old = None
        self._win = os.name == "nt"

    def __enter__(self) -> "Keyboard":
        if self._is_tty and not self._win:
            import termios
            import tty

            self._old = termios.tcgetattr(sys.stdin.fileno())
            tty.setcbreak(sys.stdin.fileno())
        return self

    def __exit__(self, *exc) -> None:
        if self._old is not None:
            import termios

            termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, self._old)

    def poll(self) -> Optional[str]:
        if not self._is_tty:
            return None
        if self._win:
            import msvcrt

            return msvcrt.getwch() if msvcrt.kbhit() else None
        import select

        if select.select([sys.stdin], [], [], 0)[0]:
            return os.read(sys.stdin.fileno(), 1).decode(errors="ignore") or None
        return None


class Script:
    """Secuencia de teclas con esperas: «u w2 h w1.5 m7 c». Una espera es w<segundos>.
    Un token m<dígito> equivale a pulsar «m» y luego el dígito."""

    def __init__(self, tokens: List[str], clock: Callable[[], float], loop: bool = False) -> None:
        self._tokens = tokens
        self._clock = clock
        self._loop = loop
        self._i = 0
        self._wait_until = 0.0
        self._queue: List[str] = []
        self.finished = not tokens

    @staticmethod
    def parse(text: str) -> List[str]:
        return text.replace(",", " ").split()

    def next_key(self) -> Optional[str]:
        """Devuelve la próxima tecla cuando toca, o None."""
        if self._queue:
            return self._queue.pop(0)
        if self.finished or self._clock() < self._wait_until:
            return None
        tok = self._tokens[self._i]
        self._advance()
        if tok[0] in "wW" and len(tok) > 1:
            try:
                self._wait_until = self._clock() + float(tok[1:])
            except ValueError:
                pass
            return None
        if tok[0] in "mM" and len(tok) > 1:
            self._queue.extend(tok[1:])
            return "m"
        return tok[0]

    def _advance(self) -> None:
        self._i += 1
        if self._i >= len(self._tokens):
            if self._loop:
                self._i = 0
            else:
                self.finished = True


def auto_session(gap: float = 4.0, final_wait: float = 14.0) -> List[str]:
    """Una sesión completa: descolgar, 4 golpes (el 2.º activa la cámara, el 4.º la inscripción),
    esperar a que termine la inscripción y colgar."""
    return ["u", f"w{gap}", "h", f"w{gap}", "h", f"w{gap}", "h", f"w{gap}", "h",
            f"w{final_wait}", "c", "w3"]


# ---------------------------------------------------------------------------
# Puerto serial
# ---------------------------------------------------------------------------
class SerialLink:
    def __init__(self, port: str, baud: int = BAUD) -> None:
        import serial  # pyserial

        self._serial_mod = serial
        # write_timeout: si TouchDesigner no tiene abierto el otro extremo, descartar
        # en vez de bloquear (el búfer del par virtual es pequeño).
        # serial_for_url acepta nombres normales (COM3, /dev/tty…) y URL como socket://host:puerto
        self.ser = serial.serial_for_url(port, baud, timeout=0, write_timeout=0.2)

    def read(self) -> bytes:
        n = self.ser.in_waiting
        return self.ser.read(n) if n else b""

    def write_line(self, line: str) -> None:
        try:
            self.ser.write((line + "\n").encode("ascii"))
        except self._serial_mod.SerialTimeoutException:
            pass  # nadie escucha: se descarta, como un cable desenchufado

    def close(self) -> None:
        self.ser.close()


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------
HELP = __doc__.split("Teclas (sin pulsar Enter):")[1].split("El simulador es")[0]


class Console:
    def __init__(self, verbose: bool, color: bool) -> None:
        self.verbose = verbose
        self.color = color
        self.t0 = time.monotonic()

    def _p(self, color: str, tag: str, text: str) -> None:
        stamp = f"[{time.monotonic() - self.t0:7.2f}s]"
        if self.color:
            print(f"\r{stamp} \x1b[{color}m{tag}\x1b[0m {text}", flush=True)
        else:
            print(f"\r{stamp} {tag} {text}", flush=True)

    def log(self, kind: str, text: str) -> None:
        if kind in ("hb", "raw") and not self.verbose:
            return
        if kind == "rx":
            self._p("33", "TD → ARDUINO ", text)  # amarillo: lo que llega de TouchDesigner
        else:
            self._p("36", "ARDUINO → TD ", text)  # cian: lo que envía el simulador

    def info(self, text: str) -> None:
        self._p("90", "· ", text)


class Controller:
    """Traduce teclas en eventos del simulador."""

    def __init__(self, sim: ArduinoSim, console: Console, auto_script: Callable[[], Script]) -> None:
        self.sim = sim
        self.console = console
        self._auto_script = auto_script
        self.script: Optional[Script] = None
        self.auto = False
        self._expecting_digit = False

    def set_auto(self, on: bool) -> None:
        self.auto = on
        self.script = self._auto_script() if on else None

    def handle_key(self, key: str) -> bool:
        """Procesa una tecla. Devuelve False cuando hay que salir."""
        sim, say = self.sim, self.console.info
        if self._expecting_digit:
            self._expecting_digit = False
            if key.isdigit():
                if not sim.dial(int(key)):
                    say("DIAL ignorado: el teléfono está colgado")
            else:
                say("marcado cancelado")
        elif key == "m":
            self._expecting_digit = True
            say("marcar: pulsa un dígito 0 a 9")
        elif key in ("1", "2", "3", "4"):
            if not sim.hit(int(key)):
                say("golpe ignorado por tiempo muerto")
        elif key == "h":
            if not sim.hit():
                say("golpe ignorado por tiempo muerto")
        elif key == "u":
            if not sim.pick_up():
                say("ya está descolgado")
        elif key == "c":
            if not sim.hang_up():
                say("ya está colgado")
        elif key == "x":
            sim.set_unplugged(not sim.unplugged)
            say("Arduino DESCONECTADO (no envía nada)" if sim.unplugged
                else "Arduino enchufado otra vez: se reinicia y manda READY")
        elif key == "r":
            say("reinicio del Arduino")
            sim.boot()
        elif key == "a":
            self.set_auto(not self.auto)
            say("modo auto ACTIVADO" if self.auto else "modo auto desactivado")
        elif key == "v":
            self.console.verbose = not self.console.verbose
            say(f"HB y RAW {'visibles' if self.console.verbose else 'ocultos'}")
        elif key == "?":
            print(HELP)
        elif key in ("q", "\x03"):
            return False
        return True


def default_port() -> str:
    return "COM11" if os.name == "nt" else "/tmp/ttyPAPA_SIM"


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Simulador del Arduino de «Mi papá murió primero»",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Ejemplos:\n"
        "  papa_sim.py                              modo teclado\n"
        "  papa_sim.py --auto                       sesión completa en bucle\n"
        "  papa_sim.py --script 'u w3 h w3 h c' --quit-after-script\n",
    )
    ap.add_argument("--port", default=default_port(), help="puerto del simulador (default: %(default)s)")
    ap.add_argument("--baud", type=int, default=BAUD)
    ap.add_argument("--auto", action="store_true", help="reproduce sesiones completas en bucle")
    ap.add_argument("--gap", type=float, default=4.0, help="segundos entre golpes en modo auto")
    ap.add_argument("--final-wait", type=float, default=14.0,
                    help="segundos que espera tras el último golpe antes de colgar (auto)")
    ap.add_argument("--script", help="teclas con esperas, p. ej. 'u w2 h w1 m7 c'")
    ap.add_argument("--loop", action="store_true", help="repite --script sin parar")
    ap.add_argument("--quit-after-script", action="store_true", help="sale al terminar --script")
    ap.add_argument("--start-up", action="store_true", help="arranca con el teléfono descolgado")
    ap.add_argument("-v", "--verbose", action="store_true", help="muestra también HB y RAW")
    ap.add_argument("--seed", type=int, help="semilla del azar (golpes y ruido)")
    args = ap.parse_args(argv)

    console = Console(args.verbose, color=sys.stdout.isatty())
    try:
        link = SerialLink(args.port, args.baud)
    except Exception as exc:  # noqa: BLE001 - mensaje claro para quien instala
        print(f"No pude abrir {args.port}: {exc}\n"
              "¿Está corriendo simulator/virtual_ports.sh (o com0com en Windows)?", file=sys.stderr)
        return 2

    sim = ArduinoSim(link.write_line, rng=random.Random(args.seed), log=console.log,
                     hook_up=args.start_up)
    ctl = Controller(sim, console,
                     lambda: Script(auto_session(args.gap, args.final_wait), time.monotonic, loop=True))
    if args.auto:
        ctl.set_auto(True)
    elif args.script:
        ctl.script = Script(Script.parse(args.script), time.monotonic, loop=args.loop)

    console.info(f"Simulador en {args.port} a {args.baud} baud. Pulsa ? para ver las teclas, q para salir.")
    try:
        with Keyboard() as kb:
            running = True
            while running:
                incoming = link.read()
                if incoming:
                    sim.feed(incoming)

                key = kb.poll()
                if key is None and ctl.script is not None:
                    key = ctl.script.next_key()
                if key is not None:
                    running = ctl.handle_key(key)

                sim.tick()
                if (running and args.quit_after_script and ctl.script is not None
                        and ctl.script.finished and not ctl.auto):
                    end = time.monotonic() + 0.3  # deja vaciar las últimas respuestas
                    while time.monotonic() < end:
                        incoming = link.read()
                        if incoming:
                            sim.feed(incoming)
                        sim.tick()
                        time.sleep(0.005)
                    running = False
                time.sleep(0.002)
    except KeyboardInterrupt:
        pass
    finally:
        link.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
