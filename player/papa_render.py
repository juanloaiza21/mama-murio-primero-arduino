"""papa_render — la imagen del reproductor: datamoshing, letreros y composición.

No abre ventanas ni archivos: recibe cuadros (BGR, uint8) y devuelve cuadros.
"""
import cv2
import numpy as np
import pygame

WIDTH, HEIGHT = 640, 480          # el televisor de tubo es 4:3
REFERENCE_FPS = 60.0              # INJECT_AMOUNT está pensado «por fotograma» a 60 fps


def black(width=WIDTH, height=HEIGHT):
    return np.zeros((height, width, 3), np.uint8)


def fit_fill(image, width=WIDTH, height=HEIGHT):
    """Escala hasta llenar width x height y recorta lo que sobra (como «Fill» en TD)."""
    h, w = image.shape[:2]
    if (w, h) == (width, height):
        return image
    scale = max(width / float(w), height / float(h))
    size = (max(width, int(round(w * scale))), max(height, int(round(h * scale))))
    resized = cv2.resize(image, size, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    y = (resized.shape[0] - height) // 2
    x = (resized.shape[1] - width) // 2
    return resized[y:y + height, x:x + width]


class Datamosh:
    """Aproximación de datamoshing, la misma idea que la guía de TouchDesigner: un búfer con
    la imagen de la cámara que se arrastra con el movimiento (flujo óptico) del corto y se
    refresca un poco con la cámara en cada fotograma."""

    def __init__(self, width=WIDTH, height=HEIGHT):
        self.width, self.height = width, height
        self._gx, self._gy = np.meshgrid(np.arange(width, dtype=np.float32),
                                         np.arange(height, dtype=np.float32))
        self.reset()

    def reset(self):
        self.buffer = None
        self._previous = None
        self._pulse = 0

    def pulse(self, frames):
        """Los próximos `frames` fotogramas CON imagen de cámara la copian entera (el «I-frame»).
        Se cuentan solo cuando la cámara ya entrega imagen: tarda en arrancar."""
        self._pulse = int(frames)

    def _flow(self, movie):
        small = cv2.resize(movie, (self.width // 2, self.height // 2), interpolation=cv2.INTER_AREA)
        small = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        previous, self._previous = self._previous, small
        if previous is None or np.array_equal(previous, small):
            return None
        flow = cv2.calcOpticalFlowFarneback(previous, small, None, 0.5, 3, 15, 3, 5, 1.2, 0)
        return cv2.resize(flow, (self.width, self.height)) * 2.0

    def step(self, movie, camera, inject, gain, fps):
        """Avanza un fotograma. Devuelve el búfer (uint8) o None si aún no hay cámara."""
        flow = self._flow(movie)
        if self.buffer is None:
            if camera is None:
                return None
            self.buffer = camera.astype(np.float32)
        elif flow is not None:
            self.buffer = cv2.remap(self.buffer, self._gx - flow[..., 0] * gain,
                                    self._gy - flow[..., 1] * gain, cv2.INTER_LINEAR,
                                    borderMode=cv2.BORDER_REPLICATE)
        if camera is not None:
            if self._pulse > 0:
                self._pulse -= 1
                amount = 1.0
            else:
                amount = 1.0 - (1.0 - float(inject)) ** (REFERENCE_FPS / float(fps))
            self.buffer = cv2.addWeighted(camera.astype(np.float32), amount,
                                          self.buffer, 1.0 - amount, 0.0)
        return np.clip(self.buffer, 0, 255).astype(np.uint8)


def _wrap(font, text, max_width):
    lines, current = [], ''
    for word in text.split():
        candidate = (current + ' ' + word).strip()
        if current and font.size(candidate)[0] > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def _balanced(font, text, max_width):
    """El mismo número de líneas que el ajuste normal, pero de anchos parecidos (para que no
    quede una palabra sola al final)."""
    lines = _wrap(font, text, max_width)
    width = max_width
    while len(lines) > 1 and width > 10:
        narrower = _wrap(font, text, width - 10)
        if len(narrower) != len(lines):
            break
        width -= 10
        lines = narrower
    return lines


class TextOverlay:
    """Texto blanco centrado, con ajuste de línea y una sombra negra para que se lea sobre
    el video. Usa las fuentes de pygame porque cv2 no sabe escribir «¿», «é» ni «ñ»."""

    def __init__(self, text, size, width=WIDTH, height=HEIGHT, margin=40):
        self.text = text
        pygame.font.init()
        font = pygame.font.SysFont('arial', size, bold=True)
        lines = _balanced(font, text, width - 2 * margin)
        line_height = font.get_linesize()
        layer = pygame.Surface((width, height), pygame.SRCALPHA)
        top = (height - line_height * len(lines)) // 2
        for i, line in enumerate(lines):
            rendered = font.render(line, True, (255, 255, 255))
            layer.blit(rendered, ((width - rendered.get_width()) // 2, top + i * line_height))
        mask = pygame.surfarray.array_alpha(layer).T.astype(np.float32) / 255.0
        self.lines = lines
        self.mask = mask
        shadow = np.zeros_like(mask)
        shadow[3:, 3:] = mask[:-3, :-3]
        self.shadow = cv2.GaussianBlur(shadow, (5, 5), 0)

    def apply(self, frame, opacity):
        if opacity <= 0.0:
            return frame
        out = frame.astype(np.float32)
        out *= 1.0 - (self.shadow * (0.8 * opacity))[..., None]
        alpha = (self.mask * opacity)[..., None]
        out = out * (1.0 - alpha) + 255.0 * alpha
        return np.clip(out, 0, 255).astype(np.uint8)


def compose(movie, mosh, mosh_mix, show, overlays):
    """movie: cuadro del corto; mosh: búfer de datamoshing o None; mosh_mix: 0 a 1;
    show: 0 = negro, 1 = imagen; overlays: [(TextOverlay, opacidad), ...] de abajo arriba."""
    frame = movie
    if mosh is not None and mosh_mix > 0.0:
        frame = cv2.addWeighted(movie, 1.0 - mosh_mix, mosh, mosh_mix, 0.0)
    if show <= 0.0:
        frame = black(movie.shape[1], movie.shape[0])
    elif show < 1.0:
        frame = cv2.convertScaleAbs(frame, alpha=show)
    for overlay, opacity in overlays:
        frame = overlay.apply(frame, opacity)
    return frame
