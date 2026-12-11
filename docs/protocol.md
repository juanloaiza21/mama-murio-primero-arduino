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

1. **Línea base** por canal: media móvil exponencial lenta (≈ 256 muestras) que
   solo se actualiza mientras el canal está en reposo.
2. **Señal** = `lectura − línea base` (nunca negativa).
3. Cuando **algún** canal supera `THR` se abre una ventana de `WIN` ms. En ella
   se guarda el pico de cada canal.
4. Al cerrar la ventana se emite **un solo** `HIT` con el canal de mayor pico y
   esa fuerza (el pico, 0 a 1023).
5. **Tiempo muerto**: `LOCK` ms contados desde que se emite el `HIT`. Durante
   ese tiempo se ignora todo y la línea base no se toca (el piezo sigue
   «sonando»).
6. Después se reinicia la línea base y el detector se rearma solo cuando todos
   los canales vuelven a quedar bajo el umbral.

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

## 7. Qué se asumió porque no pude leer `docs/planos.pdf`

El archivo `docs/planos.pdf` **no estaba disponible** cuando se escribió este
software. Todo lo de hardware salió del texto del pedido. Antes de instalar,
contrasta con los planos:

- [ ] **E01 / E03**: pines A0 a A3, D2, D3, D13 y que S1 y S2 van a GND (por eso `INPUT_PULLUP`).
- [ ] **E03, nota 3**: polaridad del colgador → `HOOK_UP_LEVEL` en `config.h`.
- [ ] **E03**: que el contacto de pulsos del disco está cerrado en reposo (si no, `DIAL_OPEN_LEVEL`).
- [ ] **E05 / E06**: cómo llega el audio al auricular (el software asume «salida de audio del PC») y cómo se conecta la cámara de cinta (el software asume una cámara que TouchDesigner ve como Video Device In).
- [ ] Cualquier otra nota de E01, E03, E05 o E06 que cambie un valor de `config.h`.

## 8. Ejemplo de sesión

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
