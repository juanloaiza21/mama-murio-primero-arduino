# Mi papá murió primero — software de la instalación

Una cabina con teléfono antiguo, televisor de tubo, cámara de cinta, un Arduino Uno y un
computador con TouchDesigner. El visitante levanta el teléfono y ve cortos en el televisor, con
el audio por el auricular. Golpea el televisor para cambiar de corto. En cierto golpe entra la
cámara con datamoshing, y en el último aparece la inscripción:

> *¿Quién serías ahora si hubieras muerto hace 10 años?*

El Arduino **solo manda eventos** (golpes, colgador, disco). **TouchDesigner decide todo.**

> Los planos (`docs/planos.pdf`) se contrastaron con el software: pines, disco, piezos, cámara y
> salida de video coinciden (tabla en [`docs/protocol.md` §7](docs/protocol.md)). Lo que **solo se
> puede resolver en obra**: la polaridad del colgador (`HOOK_UP_LEVEL` en
> `firmware/include/config.h`; los planos dicen «si lee al revés, se cambia en el programa») y
> que el auricular solo recibe el **canal izquierdo** (E04 nota 4).

## Qué hay aquí

```
docs/protocol.md              El protocolo serial (el contrato entre las tres partes) y lo que se asumió
docs/planos.pdf               Planos de la instalación física (P01, E00 a E06)
docs/simulacion.pdf           Láminas de la simulación (S01, S02): qué reemplaza a qué
                              (se dibujan con tools/make_plano_simulacion.py)
player/                       Reproductor en Python (alternativa a TouchDesigner) y Arduino emulado
firmware/                     Arduino Uno, PlatformIO
  include/config.h              pines, polaridades y tiempos
  src/main.cpp                  solo hardware: pines, Serial, EEPROM, millis()
  lib/papa_core/src/            lógica pura (golpes, disco, antirrebote, comandos, EEPROM)
  test/                         pruebas Unity de la lógica pura (pio test -e native)
simulator/                    Simulador del Arduino en Python (mismo protocolo, por puerto virtual)
touchdesigner/
  GUIA_RED_NODOS.md             guía paso a paso para armar la red de nodos
  scripts/                      scripts listos para pegar en Text DATs
  tools/headless.py             la máquina de estados real, sin TouchDesigner
  tests/                        pruebas de la máquina, del adaptador y de integración
tools/make_test_shorts.sh     genera cortos de prueba (ffmpeg)
media/shorts/                 los cortos 640x480 (los de prueba se generan; no se suben a git)
```

## Requisitos

| Para | Necesitas |
|---|---|
| Firmware | [PlatformIO Core](https://platformio.org/install/cli) (`pip install platformio`) |
| Simulador y pruebas | Python 3.9 o más, `pip install -r requirements-dev.txt` (pyserial, pytest) |
| Puerto virtual | **macOS / Linux:** `socat` (`brew install socat`, `sudo apt install socat`). **Windows:** [com0com](https://com0com.sourceforge.net/) |
| Cortos de prueba | `ffmpeg` con libx264, aac y drawtext |
| Pruebas del firmware en el PC | un compilador de C++ (lo trae PlatformIO `native` si ya tienes `g++`/`clang`) |
| Instalación | TouchDesigner (versión reciente) |

## 1. Firmware

```bash
cd firmware
pio run                    # compila para el Uno
pio run -t upload          # sube al Uno
pio test -e native         # pruebas de la lógica pura, en el PC (no necesita la placa)
pio device monitor         # monitor serial a 115200
```

Antes de instalar, **revisa `firmware/include/config.h`** contra los planos:

| Constante | Valor | Qué es |
|---|---|---|
| `PIEZO_PINS` | A0 a A3 | piezos PZ1 a PZ4 |
| `PIN_HOOK` | D2, `INPUT_PULLUP` | colgador S1 |
| `PIN_DIAL` | D3, `INPUT_PULLUP` | disco S2: en reposo cerrado (LOW), cada pulso lo abre |
| `HOOK_UP_LEVEL` | `LOW` | **nivel con el teléfono descolgado. Los planos no lo fijan (nota 3 de E03): si con el auricular colgado llega `UP`, ponlo en `HIGH`.** |

**Ajustar el umbral de golpe con la instalación montada.** Con un monitor serial (o desde
TouchDesigner con `op('papa_io').module.send(...)`):

```
RAW,1        el Arduino manda RAW,a,b,c,d cada 20 ms (el pico de cada canal)
             → golpea cada lado de la TV y mira cuánto suben los canales y cuánto vale el reposo
THR,80       umbral en cuentas sobre la línea base (por omisión 60)
LOCK,250     tiempo muerto tras cada golpe (ms)
WIN,20       ventana en la que varios piezos cuentan como un solo golpe (ms)
SAVE         guarda en EEPROM (con número mágico, versión y checksum)
RAW,0        apaga el flujo crudo
GET          imprime CFG,<thr>,<lock>,<win>
```

Cómo funciona cada cosa (línea base, ventana, tiempo muerto, disco, EEPROM) está en
[`docs/protocol.md`](docs/protocol.md) §5 y §6.

## 2. Simulador

Simula el Arduino para probar TouchDesigner sin hardware. Habla el mismo protocolo por un
**par de puertos serial virtuales**: TouchDesigner abre un extremo y el simulador el otro.

**Linux / macOS (socat).** En una terminal, déjalo corriendo:

```bash
simulator/virtual_ports.sh
#   Puerto para TouchDesigner : /tmp/ttyPAPA_TD
#   Puerto para el simulador  : /tmp/ttyPAPA_SIM
```

**Windows (com0com).** Instala com0com, abre su *Setup Command Prompt* y crea el par:
`install PortName=COM10 PortName=COM11`. TouchDesigner usa `COM10`; el simulador, `COM11`
(es su valor por omisión).

**Windows sin com0com (sin instalar drivers).** `tools/tcp_pair.py` es un cable virtual por TCP;
el simulador y `headless.py` aceptan la URL de pyserial `socket://127.0.0.1:7777` en `--port`:

```powershell
python tools/tcp_pair.py                                                   # terminal 1
python touchdesigner/tools/headless.py --port socket://127.0.0.1:7777      # terminal 2
python simulator/papa_sim.py --port socket://127.0.0.1:7777 --auto         # terminal 3
```

Luego, en otra terminal:

```bash
pip install -r simulator/requirements.txt
python3 simulator/papa_sim.py                      # modo teclado
python3 simulator/papa_sim.py --auto               # sesión completa en bucle
python3 simulator/papa_sim.py --script "u w3 h w3 h w3 h w3 h w14 c" --quit-after-script
```

| Tecla | Hace |
|---|---|
| `1` `2` `3` `4` | golpe en ese sensor |
| `h` | golpe en un sensor al azar |
| `u` / `c` | descolgar (`UP`) / colgar (`DOWN`) |
| `m` y luego un dígito | marcar ese dígito (`DIAL,d`; solo con el teléfono descolgado) |
| `a` | activar o desactivar el modo auto |
| `x` | desenchufar / enchufar el Arduino (al enchufarlo se reinicia y manda `READY`) |
| `r` | reiniciar el Arduino (recarga lo guardado con `SAVE`) |
| `v` | mostrar u ocultar `HB` y `RAW` |
| `?` / `q` | ayuda / salir |

El simulador **muestra todo lo que recibe de TouchDesigner** (`THR`, `RAW`, `SAVE`…) y lo
que contesta, con la misma validación que el firmware (`CFG`, `OK`, `ERR`). Esto último se
comprueba en las pruebas: compilan el `CommandHandler` real del firmware y exigen que ambos
respondan igual (ver «Pruebas»). Diferencia conocida: el golpe del simulador sale al instante;
el firmware real lo informa 20 ms después, al cerrarse la ventana.

## 3. TouchDesigner

**No se puede generar el `.toe`**: hay que armar la red siguiendo
[`touchdesigner/GUIA_RED_NODOS.md`](touchdesigner/GUIA_RED_NODOS.md). Los scripts de
[`touchdesigner/scripts/`](touchdesigner/scripts) se pegan tal cual en Text DATs:

| Script | Text DAT | Qué hace |
|---|---|---|
| `papa_config.py` | `papa_config` | **todos los números** (`HITS_TO_CAMERA`, `HITS_TO_FINAL`, `IDLE_TIMEOUT_S`, `FINAL_HOLD_S`…) en un solo lugar |
| `papa_machine.py` | `papa_machine` | la máquina de estados, Python puro; aquí está `on_dial(digit)`, vacío por ahora |
| `papa_media.py` | `papa_media` | lista los cortos y lee su duración del MP4 |
| `papa_io.py` | `papa_io` | traduce la máquina a parámetros de nodos; `selfcheck()` |
| `serial_callbacks.py` | `serial_callbacks` | callbacks del Serial DAT |
| `main_execute.py` | `main_execute` (Execute DAT) | el pulso, una vez por fotograma |

**Cortos de prueba** (640×480, un número grande y un tono distinto en cada uno):

```bash
tools/make_test_shorts.sh        # 6 cortos en media/shorts/ (5 a 10 s)
```

**Ver la lógica funcionando sin TouchDesigner** (la máquina de estados real, contra el simulador):

```bash
simulator/virtual_ports.sh                              # terminal 1
python3 simulator/papa_sim.py --auto                    # terminal 2
python3 touchdesigner/tools/headless.py                 # terminal 3: imprime lo que haría TouchDesigner
```

## 4. Reproductor en Python (sin TouchDesigner)

`player/` hace lo mismo que la red de TouchDesigner, gratis y sin cuenta, con OpenCV y pygame.
**Usa los mismos archivos** `papa_machine`, `papa_config`, `papa_media`, los mismos cortos y el
mismo protocolo, así que se puede pasar de uno a otro; `player/tests/test_player_td_compat.py`
vigila que los dos adaptadores sigan cubriendo las mismas órdenes. Los números que se ajusten en
`papa_config` (golpes, tiempos, textos, datamoshing) valen para ambos; solo `PLAYER_FPS` y
`PLAYER_FLOW_GAIN` son propios del reproductor.

Necesita `pip install -r player/requirements.txt` y **ffmpeg** en el PATH (para el audio).

```powershell
python player/papa_player.py --arduino-emulado --camara prueba --pantalla 1   # firmware real emulado
python player/papa_player.py --teclado --camara prueba --pantalla 1           # solo la lógica
python player/papa_player.py --port COM3 --pantalla 1 --completa              # instalación
```

Teclas: `u` descuelga, `c` cuelga, `1` a `4` golpes, `m` y un dígito marca, `x` desenchufa o
enchufa el USB (solo emulado), `Esc` sale.

### Arduino emulado (sin placa)

Con `--arduino-emulado` corre el **mismo `firmware.elf` que se cargaría en el Uno**, en un
ATmega328P emulado por [simavr](https://github.com/buserror/simavr) en tiempo real
(`simulator/papa_avr.c`). Las teclas no mandan mensajes: **mueven los pines** (nivel en D2,
pulsos en D3, picos de tensión en A0 a A3), y el reproductor lee su puerto serial igual que el
de la placa. A la derecha de la imagen se ve el monitor serial. Lo que no emula: ruido y
respuesta real de los piezos, rebotes de los contactos, cables; la polaridad del colgador se
toma de `HOOK_UP_LEVEL` y **sigue sin comprobarse en la obra**.

Necesita `pio run` (en `firmware/`), un `gcc` y simavr. Linux: `apt install simavr
libsimavr-dev libelf-dev`. Windows, con [MSYS2](https://www.msys2.org/), en la terminal UCRT64:

```bash
pacman -S mingw-w64-ucrt-x86_64-gcc mingw-w64-ucrt-x86_64-libelf mingw-w64-ucrt-x86_64-pkgconf git make
mkdir -p ~/build && cd ~/build && git clone https://github.com/buserror/simavr.git
make -C simavr/simavr RELEASE=1
```

El reproductor lo encuentra solo en `C:\msys64\home\<usuario>\build\simavr` y compila el
emulador la primera vez (en `player/build/`). En otra ubicación, define `PAPA_SIMAVR_INCLUDE`
y `PAPA_SIMAVR_LIBDIR`.

| Opción | Para qué |
|---|---|
| `--port` | `COM3` (Arduino) o `socket://127.0.0.1:7777` (simulador con `tools/tcp_pair.py`) |
| `--camara` | número del dispositivo de video (por omisión `0`), `prueba` (imagen sintética) o `no` |
| `--pantalla`, `--completa` | monitor de salida y pantalla completa (imagen 640×480, 4:3) |
| `--audio`, `--listar-audio` | salida que va al auricular |
| `--ambos-canales` | por omisión el audio va **solo al canal izquierdo** (E04 nota 4) |
| `--capturas DIR` | guarda una imagen tras cada cambio de estado |

El datamoshing es, igual que en TouchDesigner, una aproximación (flujo óptico + arrastre); no se
verá idéntico en los dos.

### Desde un clon nuevo, en Windows

Una vez por computador: instala Python, ffmpeg, Git y MSYS2 (`winget install
Python.Python.3.12 Gyan.FFmpeg Git.Git MSYS2.MSYS2`, uno por uno) y, en la terminal
**MSYS2 UCRT64**, desde la carpeta del repositorio:

```bash
bash tools/build_simavr.sh
```

Después, este comando instala las dependencias, compila el firmware, genera los cortos de
prueba si faltan y abre la simulación:

```powershell
powershell -File tools\simular.ps1
```

`-Pantalla 1` la abre en el segundo monitor.

## Cómo se recorre la experiencia

| Estado | Qué pasa |
|---|---|
| **IDLE** | Teléfono colgado, pantalla en negro. |
| `UP` | Empieza un corto al azar (nunca el mismo dos veces seguidas); su audio sale por el auricular. |
| Fin del corto | La imagen se detiene y aparece **GOLPEA LA TV**. Desde aquí corre `IDLE_TIMEOUT_S` (10 s) sin golpes. |
| Cada `HIT` | Otro corto al azar, con su audio. |
| Golpe nº `HITS_TO_CAMERA` (2) | Entra la cámara, mezclada con el video por datamoshing. |
| `HITS_TO_FINAL` (2) golpes después | Aparece la inscripción final; se mantiene `FINAL_HOLD_S` (10 s) y reinicia. |
| `DOWN` | Reinicia a IDLE desde cualquier estado. |
| 3 s sin `HB` | Arduino «desconectado»: reinicia a IDLE y reintenta abrir el puerto cada 2 s. |
| `DIAL,d` | Se registra en el log y llama a `on_dial(d)` (vacío: el efecto del disco no está definido). |

Los detalles que el pedido dejaba abiertos (qué pasa con el audio en la inscripción, si el último
golpe cambia de corto, qué hace un reinicio con el teléfono aún descolgado…) están decididos y
explicados en [`docs/protocol.md` §8](docs/protocol.md).

## Pruebas

```bash
pip install -r requirements-dev.txt
python3 -m pytest simulator/tests touchdesigner/tests player/tests   # Python: simulador, máquina, adaptadores, integración
cd firmware && pio test -e native                         # C++: lógica pura del firmware
cd firmware && pio run                                    # compila el .elf que usan las pruebas de simavr
```

Las pruebas de `test_firmware_simavr.py` ejecutan el **firmware real** en un ATmega328P emulado
([simavr](https://github.com/buserror/simavr)). Necesitan `gcc` y simavr (en Ubuntu:
`apt install simavr libsimavr-dev libelf-dev`) y el `.elf` de `pio run`; si falta algo, se omiten
diciendo el motivo (`PAPA_FIRMWARE_ELF=/ruta/firmware.elf` para usar otro binario).

| Qué | Dónde | Cuántas |
|---|---|---|
| Lógica pura del firmware (golpes, disco, antirrebote, ajustes/EEPROM, comandos, mensajes) | `firmware/test/` | 73 |
| Núcleo del simulador y su interfaz | `simulator/tests/test_sim_core.py` | 38 |
| El simulador contesta **igual que el firmware real** (compila el `CommandHandler` en C++) | `simulator/tests/test_conformance.py` | 46 casos + 200 flujos al azar |
| Simulador real + lector serial por socat | `simulator/tests/test_serial_e2e.py` | 1 |
| Máquina de estados (reloj falso) | `touchdesigner/tests/test_machine.py` | 54 |
| Medios: duración leída del MP4 | `touchdesigner/tests/test_media.py` | 16 |
| Adaptador contra un TouchDesigner simulado (`fake_td.py`) | `touchdesigner/tests/test_papa_io.py` | 22 |
| **Máquina real + simulador real** por un par de puertos virtuales | `touchdesigner/tests/test_headless_integration.py` | 2 |
| **El `.elf` real en un ATmega328P emulado** (simavr): golpes por el ADC, colgador y disco por D2/D3, comandos por la UART, EEPROM, LED | `simulator/tests/test_firmware_simavr.py` (arnés en C: `simavr_harness.c`) | 29 |

Las pruebas de socat se omiten solas si no hay `socat` (y en Windows).

## Qué está verificado y qué no

El contraste con los planos está en [`docs/protocol.md`](docs/protocol.md) §7. El estado real:

| | Estado |
|---|---|
| Lógica pura del firmware | ✔ `pio test -e native`: 73 pruebas, 73 correctas |
| **Firmware real ejecutándose** | ✔ el `.elf` de `pio run` corre en simavr (ATmega328P a 16 MHz) y se comprueba con señales en A0 a A3, D2 y D3 y comandos por la UART: arranque (`READY`, estado del colgador, `HB` cada segundo), golpes (sensor, fuerza, ventana, tiempo muerto, umbral, LED), colgador con rebotes, disco (1 a 9 y 0 = 10 pulsos, ignorado con el teléfono colgado), comandos y errores, `RAW`, y que `SAVE` sobrevive a un reinicio. Se rompió el firmware a propósito de 4 maneras y las pruebas lo detectaron. **Límite:** simavr emula el micro, no la electrónica: no dice nada del ruido real de los piezos, de los rebotes reales de los contactos, de los cables ni de la placa. |
| Firmware compila para el ATmega328P | ✔ `pio run -e uno`: 6792 B de flash (21,1 %), 456 B de RAM (22,3 %); las 4 advertencias son del núcleo Arduino, ninguna de este código. (Antes también con `avr-gcc 7.3.0` suelto: 7684 B / 469 B, otra versión del compilador.) |
| Simulador y protocolo | ✔ probados (incluida la conformidad con el firmware) |
| Máquina de estados y adaptador | ✔ probados con relojes y TouchDesigner simulados |
| `platformio.ini` | ✔ `pio run -e uno` y `pio test -e native` ejecutados con PlatformIO real. ✘ **No** se cargó el firmware en una placa (`pio run -t upload`). |
| **Puesta en marcha en Windows, SIN Arduino** (2026-12-11) | ✔ `pio test -e native`: 73/73. ✔ `pio run`: compila (6792 B flash, 456 B RAM). ✔ Python: 177 correctas, 32 omitidas (29 de simavr por falta de cabeceras y 3 de socat, ninguno disponible en Windows). ✔ Sesión completa con el simulador y la máquina real de `headless.py` por `tools/tcp_pair.py` (UP, 4 golpes, cámara en el 2.º, inscripción y audio cortado en el 4.º, DIAL, DOWN, desconexión por falta de HB). ✔ Cortos de prueba generados con ffmpeg. ✔ Corregido: `headless.py` trataba cada lectura del puerto como una línea completa (con un puerto real podía partir mensajes); ahora junta los trozos. ✘ El **Arduino real no se tuvo**: `pio run -t upload`, polaridad del colgador, disco y umbrales de piezos siguen sin comprobar; `HOOK_UP_LEVEL` y `THR/LOCK/WIN` quedan con los valores por omisión. |
| **Firmware real en simavr (Windows)** | ✔ simavr compilado con MSYS2 (`PAPA_SIMAVR_INCLUDE` / `PAPA_SIMAVR_LIBDIR` apuntan a él): las 29 pruebas de `test_firmware_simavr.py` pasan; total Python 206 correctas y 3 omitidas (socat, que no existe en Windows). Se corrigió el arnés: el `avr_reset()` de simavr reciente pone el contador de ciclos en 0. |
| TouchDesigner 2025.33550 en esta máquina | ✘ **Instalado pero sin activar** (Key Manager: «No key installed»); no deja usarlo y la prueba automática no llegó a escribir nada. `touchdesigner/tools/build_network.py`, `td_selftest.py` y `run_td_selftest.ps1` (arman la red y recorren una sesión sin clics) están escritos pero **nunca se ejecutaron con éxito**. |
| Reproductor en Python (`player/`) | ✔ probado en Windows **sin ventana ni sonido**: máquina real + imagen con reloj falso, sesión completa contra el simulador por `tcp_pair.py` (incluye desenchufar y reconectar), capturas revisadas de cada estado, audio decodificado solo en el canal izquierdo, render ≈ 15 ms por fotograma con datamoshing. ✘ Sin probar: la ventana en un monitor real y a pantalla completa, el audio audible y el auricular, una cámara o capturadora real, un Arduino real y el aspecto del datamoshing con los cortos definitivos. |
| Arduino **emulado** en tiempo real (`--arduino-emulado`) | ✔ el `firmware.elf` real en simavr responde a las señales en los pines (arranque, colgador, golpes, disco 1 a 10 pulsos, comandos, desenchufar y reconectar) y el reproductor completa una sesión contra él (`player/tests/test_player_avr.py`). ✘ Es el micro emulado, no la electrónica ni la placa. |
| Guía de TouchDesigner frente a la documentación oficial (12/12/2026) | ✔ nombres y valores de parámetros contrastados con docs.derivative.ca; corregidos `indexunit`, `repeat`, el fallback de audio y los ajustes de Displace. ✔ Corregido un fallo real: `send()` sin terminador añadía un byte nulo y el firmware ignoraba los comandos siguientes (comprobado con el analizador del firmware; la prueba de `papa_io` lo vigila). ⚠ El *Optical Flow TOP* exige Windows y una Nvidia serie 3000 o superior. ✘ Nada de esto se ha ejecutado en TouchDesigner. |
| **Red de nodos de TouchDesigner** | ✘ **nada probado en un TouchDesigner real** (ni el `.toe`, ni los nombres de parámetros, ni el datamoshing, ni el audio) |
| **Hardware real** | ✘ ni piezos, ni colgador, ni disco, ni el audio al auricular, ni la cámara de cinta, ni el televisor |
| `docs/planos.pdf` | ✔ leído y contrastado (pines, disco, piezos, cámara, video, audio). ✘ La polaridad del colgador no aparece en los planos: se comprueba en obra. |
