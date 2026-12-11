"""serial_callbacks — callbacks del Serial DAT `serial1`.

Text DAT:  serial_callbacks   (es el DAT que el parámetro «Callbacks DAT» de serial1 señala)
"""


def onReceive(dat, rowIndex, message, byteData):
    # Con «One Per Line», `message` es la línea (o líneas) de texto recibida.
    # Si llegara vacío (formato binario), se usan los bytes.
    op('papa_io').module.on_serial(message if message else byteData)
    return
