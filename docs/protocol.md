# Protocolo serial — «Mi papá murió primero»

Contrato entre el firmware del Arduino Uno (`firmware/`), el simulador
(`simulator/`) y TouchDesigner (`touchdesigner/`). Los tres lo cumplen al pie
de la letra; si cambias algo aquí, cámbialo en los tres.

## 1. Transporte

| Parámetro      | Valor                                                              |
|----------------|--------------------------------------------------------------------|
| Enlace         | USB serial (CDC del ATmega16U2 del Uno) o puerto virtual           |
| Velocidad      | 115200 baud, 8N1, sin control de flujo                             |
| Texto          | ASCII, **una línea por mensaje**                                   |
| Terminador     | Arduino → TD: `\n`. TD → Arduino: `\n` (se tolera `\r\n` y `\r`)   |
| Campos         | Separados por coma, sin espacios. Números enteros en decimal.      |
| Mayúsculas     | Arduino → TD siempre mayúsculas. El Arduino acepta comandos en mayúsculas o minúsculas. |
| Longitud       | Máx. 31 caracteres por comando hacia el Arduino. Más largo = `ERR,SYNTAX`. |

Quien lee debe **ignorar las líneas que no conoce** (registrándolas) para poder
añadir mensajes sin romper versiones anteriores.

## 2. Arduino → TouchDesigner

| Mensaje          | Cuándo                                                    | Detalle |
|------------------|-----------------------------------------------------------|---------|
| `READY`          | Una vez, al arrancar (o reiniciarse) el Arduino.          | |
| `HB`             | Cada 1 s, siempre.                                        | Latido. TD lo usa para saber si el Arduino sigue vivo. |
| `UP`             | El teléfono pasó a descolgado.                            | Con antirrebote de 50 ms. |
| `DOWN`           | El teléfono pasó a colgado.                               | Con antirrebote de 50 ms. |
| `HIT,<s>,<f>`    | Se detectó un golpe.                                      | `s` = sensor 1 a 4 (PZ1 a PZ4); `f` = fuerza 0 a 1023. |
| `DIAL,<d>`       | Se terminó de marcar un dígito.                           | `d` = 0 a 9. Solo se emite con el teléfono descolgado. |
| `RAW,a,b,c,d`    | Solo en modo crudo, a ≈ 50 Hz (cada 20 ms).               | Lecturas ADC de A0 a A3 (0 a 1023). Ver §5. |

### Mensajes añadidos (decisión mía, no estaban en el pedido)

El pedido define `GET` pero no dice qué contesta, ni cómo se confirma un `SAVE`.
Lo más estándar es que cada comando tenga respuesta, así que se añadieron:

| Mensaje              | Cuándo |
|----------------------|--------|
| `CFG,<thr>,<lock>,<win>` | Respuesta a `GET`, y también tras aceptar `THR`, `LOCK` o `WIN` (con el valor efectivo ya aplicado). |
| `OK,SAVE`            | Tras guardar en EEPROM. |
| `OK,RAW,<0\|1>`      | Tras aceptar `RAW`. |
| `ERR,SYNTAX`         | Comando desconocido, mal formado o demasiado largo. |
| `ERR,RANGE`          | Comando bien formado pero con valor fuera de rango. |

### Secuencia de arranque

```
READY
UP            ← o DOWN: ≈ 50 ms después, cuando el antirrebote fija el estado
HB            ← 1 s después del arranque, y luego cada 1 s
```

El estado del colgador **siempre** se informa una vez al arrancar, aunque no
haya cambiado nada. Así TouchDesigner no necesita preguntar.

## 3. TouchDesigner → Arduino

| Comando        | Efecto                                                       | Rango | Respuesta |
|----------------|--------------------------------------------------------------|-------|-----------|
| `THR,<n>`      | Umbral de golpe, en cuentas ADC **por encima de la línea base**. | 1 a 1023 | `CFG,…` |
| `LOCK,<ms>`    | Tiempo muerto tras cada golpe.                               | 0 a 5000 | `CFG,…` |
| `WIN,<ms>`     | Ventana en la que varios piezos cuentan como un solo golpe.  | 1 a 200  | `CFG,…` |
| `SAVE`         | Guarda umbral, tiempo muerto y ventana en EEPROM.            | —     | `OK,SAVE` |
| `RAW,<0\|1>`   | Apaga o enciende el flujo `RAW,a,b,c,d`.                     | 0 o 1 | `OK,RAW,<n>` |
| `GET`          | Pide la configuración actual.                                | —     | `CFG,…` |

* `THR`, `LOCK` y `WIN` se aplican de inmediato pero **no** se guardan hasta
  que llegue `SAVE`. Al reiniciar el Arduino vuelven a lo último guardado.
* El modo crudo **no** se guarda: siempre arranca apagado.
* Valores por defecto (sin EEPROM válida): `THR=60`, `LOCK=250`, `WIN=20`.
  El umbral por defecto es un punto de partida: ajústalo en la instalación con
  el modo crudo.

## 4. Latido y desconexión

* El Arduino envía `HB` cada 1000 ms.
* TouchDesigner marca el Arduino como **desconectado** si pasan 3 s sin recibir
  `HB` (cuenta `READY` también, porque llega antes que el primer `HB`).
* Al desconectar, TD reinicia la experiencia a IDLE y reintenta abrir el puerto
  cada 2 s hasta que vuelva a llegar `READY` o `HB`.
* Un Uno se reinicia cuando se abre el puerto (línea DTR), así que cada
  reconexión empieza con `READY`.

## 5. Cómo funciona cada señal

### 5.1 Golpes (PZ1 a PZ4, A0 a A3)

Cada vuelta del `loop()` lee los cuatro canales (con una lectura de descarte
antes de cada uno, porque la fuente de 1 MΩ es de impedancia muy alta para el
ADC del Uno; ver `ADC_DUMMY_READ` en `firmware/include/config.h`).

1. **Línea base** por canal: media móvil exponencial lenta (≈ 256 vueltas del `loop()`).
   Se actualiza mientras el detector está en reposo y ningún canal supera el umbral;
   se congela durante la ventana y el tiempo muerto, para que un golpe no la arrastre,
   pero una deriva lenta sí la sigue.
2. **Señal** = `lectura − línea base` (nunca negativa).
3. Cuando **algún** canal supera `THR` se abre una ventana de `WIN` ms. En ella
   se guarda el pico de cada canal.
4. Al cerrar la ventana se emite **un solo** `HIT` con el canal de mayor pico y
   esa fuerza (el pico, 0 a 1023).
5. **Tiempo muerto**: `LOCK` ms contados desde que se emite el `HIT`. Durante
   ese tiempo se ignora todo y la línea base no se toca (el piezo sigue
   «sonando»).
6. Pasado el tiempo muerto, la línea base vuelve a seguir la señal (así un desfase
   permanente se absorbe y el detector no se queda bloqueado) y el detector se
   rearma solo cuando todos los canales quedan bajo el umbral.

### 5.2 Modo crudo

Con `RAW,1` el Arduino envía cada 20 ms `RAW,a,b,c,d`. Cada valor es el **máximo
de las lecturas ADC de ese canal desde el mensaje anterior** (retención de
pico). Se hace así porque un golpe dura ≈ 1 a 5 ms y una lectura instantánea
cada 20 ms casi siempre se lo perdería. Si prefieres el valor instantáneo,
pon `RAW_PEAK_HOLD 0` en `config.h`.

### 5.3 Colgador (S1, D2, `INPUT_PULLUP`)

* Antirrebote de 50 ms: el estado nuevo debe mantenerse 50 ms.
* La polaridad es la constante `HOOK_UP_LEVEL` de `config.h`.
  **Valor por omisión: `LOW`** (contacto cerrado a GND = descolgado, que es lo
  habitual en un teléfono antiguo). **Verifícalo contra la nota 3 de E03.**

### 5.4 Disco (S2, D3, `INPUT_PULLUP`)

* En reposo el contacto está **cerrado** (D3 = LOW). Cada pulso lo **abre**
  (D3 = HIGH). Se cuenta un pulso por cada apertura.
* Dígito N = N pulsos; **el 0 son 10 pulsos**.
* Los contactos N1/N2 no están cableados, así que el fin de dígito se detecta
  por tiempo: **300 ms con el contacto cerrado** desde el último pulso.
* Antirrebote del contacto de pulsos: 5 ms.
* Protecciones: más de 10 pulsos se descartan; un contacto que se quede abierto
  más de 200 ms (cable suelto, disco atascado) descarta el dígito en curso.
* `DIAL` solo se emite con el teléfono descolgado. Colgar descarta cualquier
  dígito a medias.

### 5.5 LED integrado (D13)

Se enciende 40 ms en cada golpe. No bloquea nada (se apaga con `millis()`).

## 6. EEPROM

Dirección 0, 10 bytes, little-endian:

| Bytes | Campo     | Valor |
|-------|-----------|-------|
| 0–1   | `magic`   | `0x504D` (`'M'`,`'P'`) |
| 2     | `version` | `1` |
| 3–4   | `thr`     | umbral |
| 5–6   | `lock`    | tiempo muerto (ms) |
| 7–8   | `win`     | ventana (ms) |
| 9     | `check`   | XOR de los bytes 0 a 8, además XOR `0xA5` |

Si el número mágico, la versión, el checksum o algún rango no coinciden se usan
los valores por defecto (y **no** se escribe nada hasta recibir `SAVE`). Si
algún día cambia el formato, sube `version`: los datos viejos se descartan.
Solo se escriben los bytes que cambian (`EEPROM.update`), y la escritura de
`SAVE` bloquea el `loop()` unos 30 ms: es lo único que no es instantáneo.

## 7. Contraste con los planos (`docs/planos.pdf`, rev. A, 10/12/2026)

El software se escribió primero a partir del texto del pedido, sin los planos. Después se
leyeron las ocho láminas (P01, E00 a E06) y se contrastó cada supuesto:

| Supuesto | Lámina | Resultado |
|---|---|---|
| Piezos PZ1 a PZ4 en A0 a A3 | E03, E06 (asignación de pines) | ✔ coincide. PZ1 = pared superior, PZ2 = derecha, PZ3 = inferior, PZ4 = izquierda (E05). |
| S1 colgador en D2 y S2 disco en D3, `INPUT_PULLUP`, el otro borne a GND | E03, E06 | ✔ coincide. No llevan resistencia externa. |
| LED en D13, serie a 115200 por USB (W08) | E03, E06, E01 | ✔ coincide. |
| El contacto de pulsos del disco está **cerrado en reposo** y el 0 son 10 pulsos | E03 (S2 dibujado normalmente cerrado), E05 nota 4 | ✔ coincide: «P1 P2 cerrados en reposo, se abren diez veces al marcar el 0». |
| Los contactos N1/N2 del disco no se usan | E05 detalle 4 | ✔ quedan «libres» → el fin de dígito se detecta por tiempo (300 ms). |
| Los piezos entran por una fuente de alta impedancia | E03 (R1 a R4 de 1 MΩ y zener de 5,1 V a GND) | ✔ por eso la lectura de descarte del ADC (`ADC_DUMMY_READ`). Es inferencia mía que el zener recorta los picos negativos (≈ −0,7 V) y solo se ven los positivos: confírmalo con la lectura cruda (`RAW,1`). |
| La cámara de cinta llega a TouchDesigner como un dispositivo de video | E01, E06 | ✔ CAM1 (salida AV, W10) → capturadora U3 (compuesto a USB, W11) → PC1: es un *Video Device In*. |
| Salida de 640 × 480 (4:3) al televisor | E01, E06 (W12 «video 640 × 480», W14 «NTSC») | ✔ PC1 → HDMI → conversor U4 (HDMI a AV) → RCA al televisor. La guía de TouchDesigner decía «compuesto/VGA»: corregido. |
| El audio sale por la salida de audio del PC | E04, E06 (W07, minijack TRS 3,5 mm) | ✔, **con una consecuencia nueva**: el auricular solo recibe el **canal izquierdo** (E04 nota 4: «el canal derecho no se usa»; en la opción A va T y S directo, en la B el amplificador solo usa L). Si un corto tiene el sonido repartido entre canales, parte no se oirá: ver `touchdesigner/GUIA_RED_NODOS.md` §7. |
| Polaridad del colgador (`HOOK_UP_LEVEL = LOW`: contacto cerrado a GND = descolgado) | E03 nota 3, E05 nota 4 | ✘ **los planos no la fijan.** La nota 3 de E03 dice «si el colgador lee al revés, se cambia en el programa», y E05 solo dice que H1 y H2 «cambian al levantar y colgar». E03 dibuja S1 con el símbolo de contacto abierto; si ese es el dibujo con el teléfono colgado, `LOW` = descolgado es lo correcto, pero el plano no lo dice. **Se resuelve en obra** (abajo). |

**Por comprobar en obra (nada de esto se puede saber desde el papel):**

1. **Polaridad del colgador.** Con el Arduino conectado y un monitor serial: tras `READY` llega `UP` o `DOWN`
   según cómo esté el teléfono. Si con el auricular **colgado** llega `UP`, cambia `HOOK_UP_LEVEL` a `HIGH`
   en `config.h`. Antes, mide los pares H1 H2 con multímetro (E00 nota 8: los colores internos cambian según
   la marca).
2. **Umbral de golpe** (`THR`) con los piezos pegados al televisor real (E05): usa `RAW,1` y `SAVE`.
3. **Audio:** el volumen y el canal izquierdo (E04 nota 4: empezar con RV1 al mínimo).
4. **Overscan** del tubo con la señal NTSC del conversor.

**Lo que los planos no definen** y yo decidí: el efecto del disco (por eso `on_dial` está vacío), qué
pasa con el audio y el video en el último golpe, y los números `HITS_TO_CAMERA` y `HITS_TO_FINAL`
(P01 dice «en un golpe» y «último golpe» sin contar). Ver §8.

## 8. Decisiones que tomé en el lado de TouchDesigner

El pedido deja varios detalles abiertos. Esto es lo que hace el software; casi todo se cambia
en `touchdesigner/scripts/papa_config.py` o en una función de `papa_machine.py`.

**Recorrido**

- El golpe número `HITS_TO_CAMERA + HITS_TO_FINAL` (el 4.º con 2 y 2) **no arranca otro corto**:
  muestra la inscripción sobre la imagen que ya está. Los golpes anteriores, incluido el que
  activa la cámara, sí cambian de corto.
- Al aparecer la inscripción **el audio del corto se corta** para que la pregunta caiga en
  silencio (`FINAL_MUTE_AUDIO = False` lo deja sonar). El video y la cámara siguen.
  **Confirmado por el autor del proyecto (12/12/2026): se corta.**
- Con la inscripción en pantalla **los golpes se ignoran** y, si el corto termina, **no vuelve
  el letrero GOLPEA LA TV**.
- Cuando un corto termina, la máquina solo congela el **corto** (`freeze_short`); la cámara es
  independiente y, si ya había entrado, sigue activa.
- Tras un reinicio automático a IDLE (por inactividad o por fin de la inscripción) con el
  teléfono **todavía descolgado**, la pantalla queda en negro hasta que el visitante cuelgue y
  vuelva a descolgar: el Arduino solo manda `UP` cuando el colgador cambia, y IDLE se define
  como «teléfono colgado».
- Un `UP` con una sesión en curso se ignora. Un golpe en IDLE se ignora.
- «El mismo corto dos veces seguidas» se evita también **entre sesiones** (el último corto se
  recuerda aunque se cuelgue). Con un solo corto en la carpeta se repite en vez de fallar.
- Si no hay cortos en la carpeta, se registra un error y la experiencia sigue (sin imagen)
  hasta la inscripción, para que se note qué falta.

**Cortos**

- El fin del corto se decide por su **duración**, leída del propio MP4/MOV (átomo `mvhd`).
  Si no se puede leer, se usan `DEFAULT_SHORT_SECONDS` (20 s) y se avisa en el log.
- La imagen avanza con el reloj (`Movie File In TOP` en *Specify Index*), no con la línea de
  tiempo del proyecto; así «terminar» es exacto y la imagen se queda en el último fotograma.

**Conexión**

- Cuenta como «llegó HB» solo `HB` y `READY` (este último llega antes que el primer `HB`).
- Al conectar, TD manda un `GET` para dejar la configuración del Arduino en el log.
- `READY` en mitad de una sesión (el Arduino se reinició) reinicia a IDLE.
- Reintentar abrir el puerto son dos pasos: cerrar y, 0,2 s después, abrir. **Es una
  suposición mía (sin probar en TD)** de que el Serial DAT necesita ver el cierre antes de la
  apertura. Los reintentos se agendan sobre el calendario (cada `RECONNECT_S`), sin acumular
  retraso.
- Tras una desconexión la máquina queda en IDLE. Si el Arduino se reinicia, manda `READY` y
  unos 50 ms después informa el estado del colgador (`UP` o `DOWN`), así que el teléfono
  descolgado se recupera solo. Si la conexión vuelve **solo con `HB`** (sin `READY`), no hay
  forma de preguntar el estado del colgador: la sesión empieza en el siguiente `UP`.

**Imagen**

- El datamoshing es una **aproximación**: un búfer de *feedback* con la imagen de la cámara,
  arrastrado con *Displace* por el flujo óptico (*Optical Flow*) del corto, y refrescado un
  poco en cada fotograma (`INJECT_AMOUNT`). Al entrar la cámara se inyecta limpia durante
  `INJECT_PULSE_FRAMES` fotogramas (el «fotograma clave») y un fundido de `MOSH_FADE_S`
  revela el resultado. Ver `touchdesigner/GUIA_RED_NODOS.md` §4.3.

## 9. Ejemplo de sesión

```
Arduino → TD   READY
Arduino → TD   DOWN
Arduino → TD   HB
TD → Arduino   GET
Arduino → TD   CFG,60,250,20
Arduino → TD   UP                 (el visitante levanta el teléfono)
Arduino → TD   HIT,2,412          (golpe en la TV, sensor 2)
Arduino → TD   DIAL,7             (marcó un 7)
TD → Arduino   THR,80
Arduino → TD   CFG,80,250,20
TD → Arduino   SAVE
Arduino → TD   OK,SAVE
Arduino → TD   DOWN               (cuelga)
```
