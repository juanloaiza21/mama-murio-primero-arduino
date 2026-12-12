# Guía para armar la red de nodos en TouchDesigner

> **Léeme primero.** Esta guía se escribió **sin poder abrir TouchDesigner**: ni el
> `.toe` ni la red de nodos se han probado en un TouchDesigner real. Lo que sí está
> probado (en el PC, con Python) es la máquina de estados, el adaptador y el
> intercambio con el simulador. Los nombres de parámetros y los valores de menú se
> **contrastaron el 12/12/2026 con la documentación oficial** (docs.derivative.ca); entre
> paréntesis va el nombre interno. Eso no prueba que la red funcione: **`selfcheck()`**
> (paso 9) comprueba tu versión, y lo marcado con **⚠ verifica** solo se ve ejecutándola.
>
> **Requisito para el datamoshing:** el *Optical Flow TOP* solo funciona en **Windows con
> una GPU Nvidia de la serie 3000 o superior**. Sin ella, mira la sección 4.3.

## 0. Antes de empezar

| Qué | Detalle |
|-----|---------|
| TouchDesigner | Una versión reciente (serie 2022 o posterior). |
| Dónde guardar el `.toe` | **En la raíz del repositorio**, junto a `media/` y `touchdesigner/`. Así `project.folder` apunta a la raíz y la carpeta `media/shorts/` se encuentra sola. |
| Cortos | `media/shorts/*.mp4`, 640×480. Para pruebas: `tools/make_test_shorts.sh`. |
| Línea de tiempo | En **Play**. |
| Pruebas sin hardware | `simulator/` (ver el README de la raíz). |

Todo lo que sigue va **dentro de un solo Base COMP** llamado `papa` (dentro de `/project1`).
Los scripts buscan los operadores por su **nombre**, así que respétalos tal cual.

## 1. Mapa de la red

**Control** (los scripts mandan, los nodos obedecen):

```
 serial1 (Serial DAT) ──callbacks──► serial_callbacks ──┐
 main_execute (Execute DAT, 1 vez por fotograma) ───────┤
                                                        ▼
        papa_config   papa_machine   papa_media  ──►  papa_io  ──► cambia parámetros de los nodos
        (números)     (la lógica)    (cortos)         (adaptador)   y escribe en `status` y `log`
```

**Bloque de datamoshing** (flechas = entradas; `in0` es la primera, `in1` la segunda):

```
 movie ──► flow ───────────────────────┐ in1
                                       ▼
 cam_in ─► cam_fit ──┬──► feedback ──► disp ──► inject_cross ──► mosh_buf
                     │      in0         in0         in0   ▲          │
                     │        ▲                           │ in1      │
                     └────────┼───────────────────────────┘          │
                              └── feedback → Target TOP = mosh_buf ───┘   (el bucle)
 movie ─────────────────► mosh_cross (in0)        mosh_buf ──► mosh_cross (in1)
```

**Composición y salida:**

```
 mosh_cross ─► show_level ──────────────► over_hint (in1) ─► over_final (in1) ─► over_bg (in0) ─► out ─► Window COMP
                                              ▲ in0              ▲ in0              ▲ in1
 hint_text ──► hint_level ────────────────────┘                  │                  │
 final_text ─► final_level ──────────────────────────────────────┘                bg_black
```

**Audio:** `audio_in` (Audio File In CHOP) ──► `audio_out` (Audio Device Out CHOP) ──► salida de audio del PC ──► auricular.

**Panel:** `status` y `log` (Table DAT).

## 2. Los scripts (Text DATs)

Crea **seis DATs** dentro de `papa` y pega en cada uno el contenido del archivo. Los
nombres deben ser **exactamente** estos:

| Archivo de `touchdesigner/scripts/` | Nombre del DAT | Tipo de DAT | Para qué sirve |
|---|---|---|---|
| `papa_config.py` | `papa_config` | Text DAT | **Todos los números** y textos. Edítalo en marcha. |
| `papa_machine.py` | `papa_machine` | Text DAT | La máquina de estados (Python puro). |
| `papa_media.py` | `papa_media` | Text DAT | Lista los cortos y lee su duración. |
| `papa_io.py` | `papa_io` | Text DAT | Traduce la máquina a parámetros de nodos. |
| `serial_callbacks.py` | `serial_callbacks` | Text DAT | Callbacks del Serial DAT. |
| `main_execute.py` | `main_execute` | **Execute DAT** | Da el pulso, una vez por fotograma. |

Cómo: clic derecho en el fondo de la red → *Add Operator → DAT → Text* (o *Execute*);
renómbralo (doble clic en el nombre); doble clic en el DAT para abrir el editor y pega el
código. *Alternativa que evita copiar y pegar:* en cada Text DAT pon el parámetro **File**
(`file`) con la ruta del `.py` y activa **Sync to File** (`syncfile`); así editas el archivo
en el repositorio y el DAT se actualiza.

**`main_execute`** (Execute DAT): activa **Frame Start** (`framestart`) y **Exit** (`exit`,
corta el audio al cerrar TouchDesigner). Start y Create pueden quedar activos.

## 3. Entrada serial: `serial1`

*Add Operator → DAT → Serial*, nómbralo `serial1`.

| Parámetro | Valor |
|---|---|
| Active (`active`) | On |
| Port (`port`) | El del Arduino (`COM3`, `/dev/tty.usbmodem…`) o el del simulador (`/tmp/ttyPAPA_TD` con socat; `COM10` con com0com). *Atajo:* pon el puerto en `papa_config` → `SERIAL_PORT` y se aplica solo. |
| Baud Rate (`baudrate`) | 115200 |
| Data Bits / Parity / Stop Bits | 8 / None / 1 (`databits`, `parity`, `stopbits`) |
| Row/Callback Format (`format`) | **One Per Line** (`perline`). Cada línea del protocolo termina en `\n`. |
| DTR (`dtr`) | **Enable**: al abrir el puerto el Uno se reinicia y manda `READY` ⚠ verifica con la placa. |
| Callbacks DAT (`callbacks`) | `serial_callbacks` |

> **Si envías algo a mano** con `op('serial1').send(…)`, pon siempre `terminator='\n'`. Sin él,
> TouchDesigner añade un byte nulo y el firmware **ignora en silencio todos los comandos
> siguientes**. `papa_io` ya lo hace.

Si en tu versión los mensajes llegan partidos en trozos, pon `SERIAL_MESSAGES_ARE_LINES = False`
en `papa_config`: el script junta los trozos hasta ver el salto de línea.

**Prueba rápida** (aún sin lo demás): con el simulador corriendo, el Serial DAT debe ir
llenando filas con `READY`, `HB`, etc. Si no llega nada, mira «Problemas comunes» al final.

## 4. Video

### 4.1 Corto: `movie` (Movie File In TOP)

| Parámetro | Valor |
|---|---|
| Play Mode (`playmode`) | **Specify Index** (`specify`) |
| Index Unit (`indexunit`) | **Seconds** (`seconds`) |
| Index (`index`) | lo maneja el script; déjalo en 0 |
| File (`file`) | lo maneja el script; puedes poner un corto de prueba para ver imagen |
| Play (`play`) | Off (el script avanza el tiempo con `index`) |

El script pone `file` e `index` en cada corto, así controla exactamente cuándo empieza y cuándo
termina, y al terminar la imagen **se queda en el último fotograma** (justo lo pedido).

> Para un `Index` por segundos fluido, los cortos van mejor con todos los fotogramas intra
> (`ffmpeg … -g 1`) o en códec HAP. `tools/make_test_shorts.sh` ya usa `-g 1`.

### 4.2 Cámara: `cam_in` → `cam_fit`

* `cam_in` (**Video Device In TOP**): *Device* = tu webcam (en la instalación, la capturadora
  USB U3, a la que llega la cámara de cinta por RCA: E01, W10/W11). *Active* (`active`) lo maneja el script (se enciende solo al entrar la
  cámara; ponlo en Off).
* `cam_fit` (**Fit TOP**), entrada: `cam_in`. *Output Resolution* = Custom, **640 × 480**;
  *Fit* (`fit`) = Fill (`fill`).

### 4.3 Datamoshing (aproximación)

TouchDesigner no trae datamoshing. Se aproxima imitando lo que hace un códec cuando le quitas el
fotograma clave: **un cuadro congelado (la cámara) arrastrado por el movimiento de otro video**.

| Operador | Tipo | Entradas / parámetros |
|---|---|---|
| `flow` | **Optical Flow TOP** | in0 = `movie`. Valores por defecto. Calcula el movimiento del corto. |
| `feedback` | **Feedback TOP** | in0 = `cam_fit` (imagen inicial). **Target TOP** (`top`) = `mosh_buf`. |
| `disp` | **Displace TOP** | in0 = `feedback`, in1 = `flow`. Mueve los píxeles viejos según el movimiento del video. |
| `inject_cross` | **Cross TOP** | in0 = `disp`, in1 = `cam_fit`. **Cross** (`cross`) lo maneja el script (0,03 normal; 1,0 un instante al entrar la cámara). |
| `mosh_buf` | **Null TOP** | in0 = `inject_cross`. Es el búfer de feedback. |
| `mosh_cross` | **Cross TOP** | in0 = `movie`, in1 = `mosh_buf`. **Cross** (`cross`) lo maneja el script: 0 = video limpio, hasta `MOSH_AMOUNT` (0,9) = cámara arrastrada. |

**Ajuste de `disp` (Displace TOP)**, lo más delicado. El *Optical Flow* entrega el movimiento
**con signo**, en anchos de pantalla por segundo (rojo: hacia la derecha; verde: hacia arriba;
quieto = 0), y el Displace toma cada píxel del lado hacia el que apunta el valor:
1. Conecta in0 = `feedback`, in1 = `flow`.
2. *Source Midpoint* (`midpointx`, `midpointy`) = **0** y **0**.
3. *Horizontal Source* (`horzsource`) = Red, *Vertical Source* (`vertsource`) = Green.
4. *Displace Weight* (`displaceweightx`, `displaceweighty`) = **-0,02** y **-0,022**: con ese
   signo la imagen se arrastra en el sentido del movimiento, y con esa magnitud lo sigue a
   60 fps. Más negativo, más exagerado. ⚠ verifica a ojo; si se arrastra al revés, cambia el signo.
5. Si el arrastre tiembla o no aparece, prueba *Quality* y *Gain* (`quality`, `gain`) en `flow`.
   ⚠ Con cortos de 25 fps en un proyecto de 60 fps hay fotogramas repetidos sin movimiento;
   si molesta, baja los fps del proyecto o mira *Manual Timing* en `flow`.

**Sin una Nvidia serie 3000 o superior** el *Optical Flow TOP* no funciona. La *Palette* trae un
componente `opticalFlow` (Tools) que podría sustituirlo ⚠ sin comprobar; o usa el reproductor de
Python (`player/`), que calcula el flujo en el procesador.

**Cómo se ve:** al entrar la cámara, su imagen se «carga» en el búfer y desde entonces cada
corto nuevo la arrastra y la deforma con su propio movimiento. `INJECT_AMOUNT` (en `papa_config`)
controla cuánto se «refresca» con la cámara real: más alto = más reconocible, más bajo = más
derretida. No es un datamoshing de códec real, es una aproximación visual.

## 5. Letreros

* `hint_text` (**Text TOP**): *Text* lo escribe el script desde `HINT_TEXT`. Resolución
  Custom 640 × 480, fuente grande, color blanco, **fondo transparente** (*Background Alpha*,
  `bgalpha` = 0), alineación centrada (`alignx`, `aligny`).
* `final_text` (**Text TOP**): igual, con `FINAL_TEXT`. Activa **Word Wrap** (`wordwrap`),
  porque la frase es larga, y deja un margen.
* `hint_level` (**Level TOP**, in0 = `hint_text`) y `final_level` (**Level TOP**, in0 =
  `final_text`): **Opacity** (`opacity`) lo maneja el script (fundidos). Déjalas en 0.

## 6. Composición final

Cuatro TOPs encadenados. En un **Over TOP** la primera entrada va **encima** de la segunda;
si ves el orden invertido, intercambia las entradas.

| Operador | Tipo | Entradas |
|---|---|---|
| `show_level` | **Level TOP** | in0 = `mosh_cross`. **Opacity** (`opacity`) lo maneja el script: 0 = negro, 1 = imagen. |
| `bg_black` | **Constant TOP** | Color (`colorr`, `colorg`, `colorb`) 0, 0, 0 y *Alpha* (`alpha`) 1; resolución Custom **640 × 480**. |
| `over_hint` | **Over TOP** | in0 = `hint_level`, in1 = `show_level` |
| `over_final` | **Over TOP** | in0 = `final_level`, in1 = `over_hint` |
| `over_bg` | **Over TOP** | in0 = `over_final`, in1 = `bg_black` |
| `out` | **Null TOP** | in0 = `over_bg`. **Debe ser 640 × 480** (4:3). |

Salida al televisor: un **Window COMP** con **Window Operator** (`winop`) apuntando a `out`,
*Opening Size* (`size`) = Custom, ancho y alto (`winw`, `winh`) 640 × 480, sin bordes
(`borders` Off), en la salida HDMI que va al conversor U4 (HDMI a AV) y de ahí, por RCA, a la entrada AV
del televisor de tubo (planos E01/E06: W12 y W14, 640 × 480, NTSC). Ajusta el overscan del tubo con un *Transform TOP* si recorta los bordes.

## 7. Audio

El audio de cada corto sale por la **salida de audio del PC**, que va al auricular del teléfono.

| Operador | Tipo | Parámetros |
|---|---|---|
| `audio_in` | **Audio File In CHOP** | *File* (`file`) y *Play* (`play`) los maneja el script. *Play Mode* (`playmode`) = **Sequential**, *Repeat* (`repeat`) = **Off**. El script pulsa *Cue Pulse* (`cuepulse`) para reiniciar desde el principio. |
| `audio_out` | **Audio Device Out CHOP** | in0 = `audio_in`. *Device* = la salida que va al auricular. |

* Según la documentación, Audio File In reproduce el audio de un `.mp4`. **Si tu versión no lo
  hace**, extrae el audio con `tools/extract_audio.sh` y pon `AUDIO_EXTENSION = '.wav'` en
  `papa_config`. (El *Audio Movie CHOP* no sirve de reemplazo directo: no tiene `file`, toma el
  sonido de un Movie File In TOP.)
* **Mono, y por qué importa:** el auricular es un solo altavoz y **solo recibe el canal
  izquierdo** del minijack (plano E04 nota 4: «el canal derecho no se usa»). Un corto con el
  sonido repartido entre los dos canales perdería lo que vaya a la derecha. Lo más fiable es
  activar «audio mono» en el sistema (Windows: *Accesibilidad → Audio → Audio mono*; macOS:
  *Accesibilidad → Audio → Reproducir audio estéreo como mono*). `make_test_shorts.sh` ya
  genera audio mono.

## 8. Panel del operador y registro

Dos **Table DAT** vacíos, `status` y `log`. El script los llena:
* `status`: estado actual (`state`, `hits`, `camera`, `arduino`, `short`, `seconds_left`, `raw`).
* `log`: hora y mensaje de cada cosa que pasa (golpes, DIAL, conexión, errores). Guarda las
  últimas `LOG_ROWS` líneas; también sale por el Textport.

Para verlos en vivo, sin abrir la red: pon `status` y `log` en un **Container COMP** con
*Viewer Active*, o abre sus ventanas.

## 9. Verificar, por partes

Abre el **Textport** (*Dialogs → Textport and DATs*, o Alt+T). Todo cuelga de
`op('papa_io').module`.

**9.1 Autodiagnóstico** — lo primero de todo:

```python
op('papa_io').module.selfcheck()
```

Imprime ✔ o ✘ por cada operador y parámetro que el software necesita, comprueba que `out`
mida 640×480 y lista los cortos con su duración. Un ✘ te dice **qué nombre no coincide en tu
versión**: corrígelo en la red o, si prefieres, en `REQUIRED` y en los `_set(...)` de `papa_io`.

**9.2 Probar la imagen y el audio sin Arduino ni simulador:**

```python
m = op('papa_io').module
m.fake_hb(True)          # finge un latido por segundo para que no “se desconecte”
m.sim('READY', 'UP')     # descuelga: debe empezar un corto, con audio
m.sim('HIT,2,500')       # golpe 1: otro corto
m.sim('HIT,3,500')       # golpe 2: debe entrar la cámara con datamoshing
m.sim('HIT,1,500')       # golpe 3
m.sim('HIT,4,500')       # golpe 4: inscripción final
m.status()               # estado actual
m.sim('DOWN')            # cuelga: a negro
```

Qué comprobar, en orden: (1) el corto se ve y se oye; (2) al terminar, la imagen queda
quieta y aparece **GOLPEA LA TV**; (3) cada golpe cambia de corto y de audio; (4) en el golpe 2
entra la cámara arrastrada por el video; (5) en el golpe 4 aparece la pregunta y el audio se
corta; (6) colgar apaga todo; (7) tras 10 s con la pregunta o 10 s esperando un golpe, vuelve
a negro.

**9.3 Con el simulador** (el protocolo de verdad, por el puerto virtual):

```
terminal 1:  simulator/virtual_ports.sh                    # Linux / macOS
terminal 2:  python3 simulator/papa_sim.py                 # teclas: u, 1-4, h, c, m5…
             python3 simulator/papa_sim.py --auto          # una sesión completa, en bucle
```

Pon en `papa_config` → `SERIAL_PORT = '/tmp/ttyPAPA_TD'` (o `COM10`) y reinicia con
`op('papa_io').module.restart()`. Con el simulador, apaga el atajo anterior (`fake_hb(False)`).
Prueba también la desconexión: en el simulador pulsa **x**: a los 3 s TouchDesigner marca el
Arduino como desconectado, vuelve a negro y reintenta abrir el puerto cada 2 s; al pulsar **x**
otra vez (el «Arduino» se reinicia y manda `READY`) reconecta.

**9.4 Con el Arduino de verdad:** cambia el puerto al del Arduino. Mientras ajustas el umbral
de golpe: `op('papa_io').module.send('RAW,1')` hace que el Arduino mande las lecturas
`RAW,a,b,c,d` (se guardan en `status` → `raw`); luego `send('THR,80')`, `send('SAVE')`,
`send('RAW,0')`.

## 10. Qué cambiar y dónde

| Quiero… | Cambio |
|---|---|
| En qué golpe entra la cámara | `papa_config` → `HITS_TO_CAMERA` |
| Cuántos golpes después sale la inscripción | `HITS_TO_FINAL` |
| Segundos sin golpes antes de reiniciar | `IDLE_TIMEOUT_S` |
| Segundos que se mantiene la inscripción | `FINAL_HOLD_S` |
| Que el audio siga sonando en la inscripción | `FINAL_MUTE_AUDIO = False` |
| Los textos | `HINT_TEXT`, `FINAL_TEXT` |
| Cuánto se derrite la imagen | `MOSH_AMOUNT`, `INJECT_AMOUNT`, y *Displace Weight* en `disp` |
| **El efecto del disco** | Escribe en `on_dial(digit)` de `papa_machine` (hoy está vacío a propósito) |

Los valores de `papa_config` se leen en cada uso: se pueden cambiar con la instalación en marcha.

## 11. Problemas comunes

| Síntoma | Qué mirar |
|---|---|
| No llega nada por el Serial DAT | Puerto equivocado; otro programa (Arduino IDE, monitor serial) tiene el puerto abierto; *Active* en Off; baudios ≠ 115200. En macOS/Linux, ¿corre `virtual_ports.sh`? Si TouchDesigner no acepta el enlace `/tmp/ttyPAPA_TD`, usa la ruta real que muestra `socat` (`/dev/pts/N` o `/dev/ttys00N`). |
| Llegan filas pero no pasa nada | Falta o no se llama `serial_callbacks` (parámetro *Callbacks DAT*), o `main_execute` no tiene *Frame Start* activo, o la línea de tiempo está en pausa. Mira el Textport: los errores salen como `[papa] ERROR …`. |
| «Arduino DESCONECTADO» enseguida | No llega `HB` (el Arduino lo manda cada segundo). Con el simulador, ¿corre? Con `fake_hb(True)` se silencia a propósito. |
| La imagen no se mueve | `movie` no está en *Specify Index* o en unidad *Seconds* (paso 4.1). |
| El corto no empieza desde el principio / se oye cortado | El audio: ver paso 7 (`cuepulse`, *Play Mode*, o usa `.wav`). |
| La cámara no se ve | `cam_in` sin dispositivo; el script solo la activa en el golpe `HITS_TO_CAMERA`. Pruébala a mano con `Active` en On. |
| El datamosh no arrastra nada | Con el video quieto no hay flujo óptico: es normal. Revisa el *Source Midpoint* y sube *Displace Weight* (paso 4.3). |
| Aparecen avisos `[papa] AVISO: no pude poner X.par = …` | Ese parámetro no existe en tu versión: corrige el nombre en `papa_io` (están todos en `REQUIRED` y en `_set(...)`). |

## 12. Límites de esta entrega

* El `.toe` **no** existe: hay que armar la red siguiendo esta guía.
* Los nombres de parámetros se contrastaron con la documentación oficial (12/12/2026), pero
  **ninguno se ha probado en un TouchDesigner real**; `selfcheck()` los verifica en el tuyo.
* El datamoshing es una **aproximación** (feedback + displace guiado por flujo óptico), no el
  efecto de códec real. Su aspecto depende mucho del material y requiere ajuste a ojo.
* La salida al televisor de tubo (conversor, overscan) y la cámara de cinta real no se han
  probado; en las pruebas la cámara es una webcam.
