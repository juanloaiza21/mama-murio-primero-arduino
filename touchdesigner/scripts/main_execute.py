"""main_execute — Execute DAT que da el pulso a la máquina de estados.

Text DAT (de tipo Execute DAT):  main_execute
Activa en sus parámetros:  Frame Start = On.   (Start y Create pueden quedar en On.)
La línea de tiempo debe estar en Play.
"""


def onStart():
    return


def onCreate():
    return


def onFrameStart(frame):
    # Una vez por fotograma: temporizadores (HB, tiempo de espera, fin del corto...)
    # y avance de la imagen. La primera llamada crea todo.
    op('papa_io').module.tick()
    return


def onExit():
    op('papa_io').module.stop_audio_on_exit()
    return
