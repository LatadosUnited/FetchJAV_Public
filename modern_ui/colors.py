"""Small hex-color helpers used by the modern UI."""

def _hex_to_rgb(h):
    h = (h or '').lstrip('#')
    if len(h) != 6:
        return (0, 0, 0)
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb):
    return '#%02X%02X%02X' % rgb


def _brighten(hex_color, factor=1.2):
    r, g, b = _hex_to_rgb(hex_color)
    r = min(255, int(r * factor))
    g = min(255, int(g * factor))
    b = min(255, int(b * factor))
    return _rgb_to_hex((r, g, b))


def _dim_color(hex_color, bg_hex, alpha=0.12):
    fr, fg, fb = _hex_to_rgb(hex_color)
    br, bg, bb = _hex_to_rgb(bg_hex)
    r = int(fr * (1 - alpha) + br * alpha)
    g = int(fg * (1 - alpha) + bg * alpha)
    b = int(fb * (1 - alpha) + bb * alpha)
    return _rgb_to_hex((r, g, b))
