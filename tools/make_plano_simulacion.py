#!/usr/bin/env python3
"""Dibuja docs/simulacion.pdf: las láminas de la simulación, con el estilo de docs/planos.pdf.

    pip install pymupdf
    python tools/make_plano_simulacion.py
"""
import os

import pymupdf

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
OUT = os.path.join(ROOT, 'docs', 'simulacion.pdf')
DATE = '12/12/2026'
WIDTH, HEIGHT = 1191, 842                       # A3 apaisado, como los planos


def rgb(value):
    return tuple(int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


BLACK, WHITE = rgb('111111'), rgb('ffffff')
GRAY, LIGHT = rgb('6b6b6b'), rgb('e9ecef')
ORANGE, GREEN, BLUE = rgb('d9480f'), rgb('2b8a3e'), rgb('1c5fc4')
YELLOW, DATA, RED = rgb('c69a06'), rgb('495057'), rgb('c92a2a')


FONTS = {False: pymupdf.Font('helv'), True: pymupdf.Font('hebo')}


def measure(value, size, bold):
    # get_text_length() mide mal las tildes y «¿»; Font.text_length() sí las cuenta
    return FONTS[bold].text_length(value, fontsize=size)


def text(page, x, y, value, size=9, bold=False, color=BLACK, align='left'):
    """Una línea; (x, y) es la línea base. align: left, center o right."""
    font = 'hebo' if bold else 'helv'
    if align != 'left':
        length = measure(value, size, bold)
        x -= length / 2 if align == 'center' else length
    page.insert_text((x, y), value, fontname=font, fontsize=size, color=color)


def paragraph(page, rect, value, size=9, bold=False, color=BLACK, align=0):
    """Texto con ajuste de línea; falla si no cabe, para no publicar texto cortado."""
    left = page.insert_textbox(pymupdf.Rect(rect), value, fontname='hebo' if bold else 'helv',
                               fontsize=size, color=color, align=align)
    if left < 0:
        raise ValueError('no cabe en %s: %s' % (rect, value))


def box(page, rect, dashed=False, color=BLACK, fill=None, width=1.2):
    page.draw_rect(pymupdf.Rect(rect), color=color, fill=fill, width=width,
                   dashes='[5 3] 0' if dashed else None)


def card(page, rect, title, lines, dashed=False, color=BLACK):
    box(page, rect, dashed=dashed, color=color, fill=WHITE)
    x0, y0, x1, y1 = rect
    middle = (x0 + x1) / 2
    top = (y0 + y1) / 2 - (14 + 11 * len(lines)) / 2
    text(page, middle, top + 10, title, 10.5, True, align='center')
    for i, line in enumerate(lines):
        text(page, middle, top + 24 + 11 * i, line, 8.5, color=GRAY, align='center')


def wire(page, points, color, width=1.8, arrow=True, both=False):
    for a, b in zip(points, points[1:]):
        page.draw_line(a, b, color=color, width=width)

    def head(tip, origin):
        dx, dy = tip[0] - origin[0], tip[1] - origin[1]
        length = (dx * dx + dy * dy) ** 0.5 or 1.0
        ux, uy = dx / length, dy / length
        base = (tip[0] - 7 * ux, tip[1] - 7 * uy)
        page.draw_polyline([tip, (base[0] - 3.5 * uy, base[1] + 3.5 * ux),
                            (base[0] + 3.5 * uy, base[1] - 3.5 * ux), tip],
                           color=color, fill=color, width=0.5, closePath=True)

    if arrow:
        head(points[-1], points[-2])
    if both:
        head(points[0], points[1])


def label(page, x, y, value, color):
    length = measure(value, 7.5, True)
    box(page, (x - length / 2 - 4, y - 8, x + length / 2 + 4, y + 3), color=color, fill=WHITE, width=0.8)
    text(page, x, y, value, 7.5, True, color, 'center')


def frame(page, sheet, content, number):
    """Marco con coordenadas y cajetín, igual que en los planos eléctricos."""
    box(page, (28, 28, WIDTH - 28, HEIGHT - 28), width=1.5)
    box(page, (42, 42, WIDTH - 42, HEIGHT - 42), width=0.8)
    column = (WIDTH - 84) / 8.0
    for i in range(8):
        for y0, y1 in ((28, 42), (HEIGHT - 42, HEIGHT - 28)):
            page.draw_line((42 + i * column, y0), (42 + i * column, y1), color=BLACK, width=0.8)
            text(page, 42 + (i + 0.5) * column, y1 - 4, str(i + 1), 7, align='center')
    row = (HEIGHT - 84) / 6.0
    for i, letter in enumerate('ABCDEF'):
        for x0, x1 in ((28, 42), (WIDTH - 42, WIDTH - 28)):
            page.draw_line((x0, 42 + i * row), (x1, 42 + i * row), color=BLACK, width=0.8)
            text(page, (x0 + x1) / 2, 42 + (i + 0.5) * row + 3, letter, 7, align='center')

    left, top, right, bottom = 695, 680, WIDTH - 42, HEIGHT - 42
    box(page, (left, top, right, bottom), fill=WHITE)
    text(page, left + 6, top + 18, 'MI PAPÁ MURIÓ PRIMERO', 12.5, True)
    text(page, right - 6, top + 15, 'SIMULACIÓN', 8, True, align='right')
    text(page, left + 6, top + 32, 'Instalación audiovisual interactiva', 7.5, color=GRAY)
    for y in (top + 40, top + 80):
        page.draw_line((left, y), (right, y), color=BLACK, width=0.8)
    for x in (left + 312, left + 383):
        page.draw_line((x, top + 40), (x, bottom), color=BLACK, width=0.8)
    page.draw_line((left + 156, top + 80), (left + 156, bottom), color=BLACK, width=0.8)

    def cell(x, y, heading, value, size=8.5, bold=False):
        text(page, x + 4, y + 10, heading, 5.5, color=GRAY)
        text(page, x + 4, y + 29, value, size, bold)

    cell(left, top + 40, 'CONTENIDO', content)
    cell(left + 312, top + 40, 'PLANO', sheet, 12, True)
    cell(left + 383, top + 40, 'REV.', 'A', 12, True)
    cell(left, top + 80, 'BASADO EN', 'P01 y E00 a E06, rev. A')
    cell(left + 156, top + 80, 'FECHA', DATE)
    cell(left + 312, top + 80, 'ESCALA / FORMATO', 'S/E   A3', 8)
    cell(left + 383, top + 80, 'HOJA', '%d de 2' % number)


def heading(page, x, y, value):
    text(page, x, y, value, 10, True)


# ---------------------------------------------------------------------------- S01
def sheet_one(page):
    frame(page, 'S01', 'Interconexión de la simulación', 1)
    text(page, 62, 70, 'SIMULACIÓN EN UN SOLO COMPUTADOR', 16, True)
    text(page, 62, 84, 'El firmware y la lógica son los del proyecto; el hardware se sustituye por software.',
         9, color=GRAY)

    zones = [(56, 'VISITANTE (teclado)', 56, 212), (304, 'ARDUINO EMULADO', 304, 500),
             (600, 'REPRODUCTOR EN PYTHON', 600, 900), (968, 'SALIDAS', 968, 1136)]
    for _, title, x0, x1 in zones:
        box(page, (x0, 98, x1, 552), dashed=True, color=GRAY, width=0.8)
        text(page, x0 + 8, 112, title, 8.5, True, GRAY)

    card(page, (68, 148, 200, 202), 'S1 colgador', ['teclas  u  /  c'], dashed=True)
    card(page, (68, 222, 200, 276), 'S2 disco', ['tecla  m  y un dígito'], dashed=True)
    card(page, (68, 326, 200, 438), 'PZ1 a PZ4 golpes', ['teclas  1  2  3  4', 'arriba, derecha,',
                                                         'abajo, izquierda'], dashed=True)
    card(page, (68, 466, 200, 518), 'Cable USB', ['tecla  x'], dashed=True)

    # micro emulado
    box(page, (368, 132, 488, 536), dashed=True, fill=WHITE)
    text(page, 428, 150, 'U1 ATmega328P', 10.5, True, align='center')
    text(page, 428, 163, 'simavr, 16 MHz', 8.5, color=GRAY, align='center')
    box(page, (380, 272, 476, 324), color=BLACK, fill=LIGHT)
    text(page, 428, 289, 'firmware.elf', 9.5, True, align='center')
    text(page, 428, 302, 'el real, de pio run', 8, color=GRAY, align='center')
    text(page, 428, 314, 'simulator/papa_avr.c', 7, color=GRAY, align='center')
    for name, y in (('D2', 175), ('D3', 249), ('A0', 346), ('A1', 372), ('A2', 398), ('A3', 424),
                    ('USB', 492)):
        text(page, 372, y + 3, name, 8.5, True)
    text(page, 482, 207, 'D13 (LED)', 8.5, True, align='right')

    wire(page, [(200, 175), (368, 175)], GREEN)
    label(page, 276, 172, 'nivel en D2', GREEN)
    wire(page, [(200, 249), (368, 249)], GREEN)
    label(page, 276, 246, 'pulsos 60 / 40 ms', GREEN)
    for i, y in enumerate((346, 372, 398, 424)):
        wire(page, [(200, 344 + i * 26), (368, y)], ORANGE)
    label(page, 276, 388, '0,7 a 4,2 V durante 3 ms', ORANGE)
    wire(page, [(200, 492), (368, 492)], DATA)
    label(page, 276, 489, 'corta o reconecta el enlace', DATA)

    # reproductor
    card(page, (624, 132, 876, 188), 'Enlace serial', ['player/papa_avr.py: mismas líneas',
                                                       'del protocolo, sin puerto USB'], dashed=True)
    card(page, (624, 214, 876, 282), 'Máquina de estados', ['papa_machine, papa_config, papa_media',
                                                            'los mismos archivos que usa TouchDesigner'])
    card(page, (624, 312, 876, 454), 'Imagen y sonido', ['player/papa_player.py',
                                                         'OpenCV, ffmpeg y pygame',
                                                         'cortos, datamoshing, letreros',
                                                         '640 x 480, audio al canal izquierdo'])
    card(page, (624, 484, 744, 540), 'Cortos', ['media/shorts', '(de prueba)'], dashed=True)
    card(page, (756, 484, 876, 540), 'Cámara', ['sintética o webcam', '(CAM1 + U3)'], dashed=True)

    wire(page, [(488, 160), (624, 160)], DATA, both=True)
    label(page, 556, 150, 'READY HB UP DOWN HIT DIAL CFG', DATA)
    label(page, 556, 176, 'GET THR LOCK WIN SAVE RAW', DATA)
    wire(page, [(750, 188), (750, 214)], DATA)
    wire(page, [(750, 282), (750, 312)], DATA)
    wire(page, [(684, 484), (684, 454)], DATA)
    wire(page, [(816, 484), (816, 454)], YELLOW)

    card(page, (980, 132, 1124, 208), 'Monitor serial', ['panel a la derecha', 'de la ventana'], dashed=True)
    card(page, (980, 312, 1124, 372), 'TV1 televisor', ['ventana 640 x 480', 'en el monitor'], dashed=True)
    card(page, (980, 394, 1124, 454), 'LS1 auricular', ['salida de audio', 'del PC'], dashed=True)
    wire(page, [(876, 150), (980, 150)], DATA)
    wire(page, [(876, 342), (980, 342)], YELLOW)
    label(page, 936, 338, 'video', YELLOW)
    wire(page, [(876, 424), (980, 424)], BLUE)
    label(page, 936, 420, 'audio L', BLUE)

    heading(page, 62, 580, 'CÓMO LEER LAS CAJAS')
    box(page, (62, 590, 92, 604), fill=WHITE)
    text(page, 100, 600, 'código del proyecto que también se usa en la instalación', 8.5)
    box(page, (62, 610, 92, 624), dashed=True, fill=WHITE)
    text(page, 100, 620, 'sustituto de algo físico, solo para simular', 8.5)

    heading(page, 62, 648, 'NOTAS')
    notes = [
        'Las teclas no mandan mensajes: cambian niveles y tensiones en los pines del micro emulado.',
        'El colgador emulado sigue HOOK_UP_LEVEL de config.h. La polaridad real sigue sin comprobar.',
        'No se emulan el ruido de los piezos, las resistencias, los zener, los rebotes ni los cables.',
        'Otros modos: --teclado (sin micro emulado) y simulator/papa_sim.py con tools/tcp_pair.py.',
        'Este micro emulado no está conectado a TouchDesigner: haría falta un puerto COM virtual.',
        'Para abrirla: powershell -File tools\\simular.ps1',
    ]
    for i, note in enumerate(notes):
        text(page, 62, 664 + 15 * i, '%d.' % (i + 1), 8.5)
        text(page, 76, 664 + 15 * i, note, 8.5)


# ---------------------------------------------------------------------------- S02
def sheet_two(page):
    frame(page, 'S02', 'Correspondencia con los planos', 2)
    text(page, 62, 70, 'QUÉ REEMPLAZA A QUÉ', 16, True)

    columns = [62, 330, 410, 790, 1129]
    rows = [
        ('En la instalación', 'Planos', 'En la simulación', 'Qué queda sin comprobar'),
        ('U1 Arduino Uno', 'E03, E06', 'ATmega328P en simavr con el firmware.elf real', 'La placa y su USB'),
        ('PZ1 a PZ4, R1 a R4, D1 a D4', 'E03, E05', 'Pulso de tensión directo en A0 a A3',
         'Ruido, respuesta real y umbral'),
        ('S1 colgador (H1, H2)', 'E03, E05', 'Teclas u y c: nivel en D2', 'Polaridad y rebotes'),
        ('S2 disco (P1, P2)', 'E03, E05', 'Tecla m y dígito: pulsos en D3', 'La cadencia del disco real'),
        ('LS1 auricular y U2 amplificador', 'E04', 'Salida de audio del PC, solo canal izquierdo',
         'Volumen y zumbido'),
        ('TV1 y U4 conversor (W12, W14)', 'E01, E06', 'Ventana de 640 x 480', 'Overscan y señal NTSC'),
        ('CAM1 y U3 capturadora (W10, W11)', 'E01, E06', 'Imagen sintética, o una webcam',
         'La señal de la cámara de cinta'),
        ('PC1 con TouchDesigner', 'P01, E01', 'Reproductor en Python (player/)',
         'La red de TouchDesigner: no se ha probado'),
        ('Cortos que aluden a la película', 'P01', 'Cortos de prueba con número y tono',
         'El material definitivo'),
        ('Alimentación de 120 V y cables W01 a W19', 'E02, E06', 'No se simula', 'Todo'),
    ]
    top, step = 86, 22
    box(page, (columns[0], top, columns[-1], top + step), fill=LIGHT, width=0.8)
    for i, row in enumerate(rows):
        y = top + i * step
        page.draw_line((columns[0], y + step), (columns[-1], y + step), color=BLACK, width=0.5)
        for j, value in enumerate(row):
            paragraph(page, (columns[j] + 6, y + 5, columns[j + 1] - 4, y + step), value, 8.8, i == 0)
    for x in columns:
        page.draw_line((x, top), (x, top + step * len(rows)), color=BLACK, width=0.5)

    heading(page, 62, 356, 'EL RECORRIDO DE P01, PASO A PASO EN LA SIMULACIÓN')
    steps = [
        ('1', 'Llega', 'Tecla u. Empieza un corto al azar.'),
        ('2', 'Cortos', 'Se ven en la ventana; el audio sale por el PC.'),
        ('3', 'Golpea la TV', 'Al terminar el corto, la imagen se detiene y sale el letrero.'),
        ('4', 'Cada golpe', 'Teclas 1 a 4: otro corto, nunca el mismo dos veces seguidas.'),
        ('5', 'La cámara entra', 'En el 2.º golpe, con datamoshing aproximado.'),
        ('6', 'Último golpe', 'En el 4.º golpe: inscripción final y se corta el audio.'),
    ]
    for i, (number, title, body) in enumerate(steps):
        x = 62 + i * 179.4
        box(page, (x, 368, x + 160, 456), fill=BLACK if number == '6' else WHITE)
        color = WHITE if number == '6' else BLACK
        text(page, x + 10, 386, '%s  %s' % (number, title), 10, True, color)
        paragraph(page, (x + 10, 396, x + 152, 452), body, 8.5,
                  color=WHITE if number == '6' else BLACK)
        if i < 5:
            wire(page, [(x + 160, 412), (x + 179.4, 412)], BLACK, 1.0)

    heading(page, 62, 490, 'DECIDIDO EN EL SOFTWARE (el plano no lo fija)')
    decisions = [
        'La cámara entra en el 2.º golpe y la inscripción en el 4.º (papa_config).',
        'Tras 10 s esperando un golpe, o 10 s de inscripción, vuelve a negro.',
        'El último golpe corta el audio del corto (confirmado).',
        'Marcar en el disco solo se registra: no tiene efecto todavía.',
        'Sin latido (HB) durante 3 s: a negro y reintento cada 2 s.',
    ]
    for i, value in enumerate(decisions):
        text(page, 62, 508 + 15 * i, '-', 9)
        text(page, 72, 508 + 15 * i, value, 9)

    heading(page, 640, 490, 'DIFERENCIA CONOCIDA CON P01')
    paragraph(page, (640, 498, 1100, 546),
              'P01 dibuja la inscripción en blanco sobre fondo negro, en dos líneas. La simulación la '
              'pone sobre la imagen (video y cámara), en tres líneas. Sin decidir.', 9)
    box(page, (640, 556, 884, 640), fill=BLACK)
    text(page, 762, 592, '¿Quién serías ahora', 11, True, WHITE, 'center')
    text(page, 762, 608, 'si hubieras muerto hace 10 años?', 11, True, WHITE, 'center')
    text(page, 762, 654, 'como en P01', 8, color=GRAY, align='center')
    box(page, (892, 556, 1112, 640), fill=rgb('5c6b8a'))
    for i, line in enumerate(('¿Quién serías ahora', 'si hubieras muerto', 'hace 10 años?')):
        text(page, 1002, 582 + 17 * i, line, 11, True, WHITE, 'center')
    text(page, 1002, 654, 'como en la simulación', 8, color=GRAY, align='center')


def main():
    document = pymupdf.open()
    for draw in (sheet_one, sheet_two):
        draw(document.new_page(width=WIDTH, height=HEIGHT))
    document.set_metadata({'title': 'Mi papá murió primero: láminas de la simulación'})
    document.save(OUT, garbage=4, deflate=True, no_new_id=True)
    print('escrito', OUT)


if __name__ == '__main__':
    main()
