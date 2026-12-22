"""emu_shot - the one place that turns py-desmume's display buffer into an image.

`emu.display_buffer_as_rgbx()` is BGRX, not RGBA (the name lies): reading it as RGBA swaps red and blue - Rocket turns orange, cliffs blue, the rockbomb red.
Every measuring script must use these helpers instead of calling Image.frombytes on the buffer.

    from emu_shot import screen, lower, upper, save
    screen(emu)            # PIL RGB 256x384, both screens (upper on top)
    lower(emu) / upper(emu)  # PIL RGB 256x192
    save(emu, "x.png", which="lower")
    from_bgrx(raw_bytes, (256, 192))   # for buffers stored earlier (pass1 pickles keep the lower screen as raw BGRX bytes)
"""
from PIL import Image


def from_bgrx(buf, size):
    return Image.frombytes("RGB", size, bytes(buf), "raw", "BGRX")


def screen(emu):
    return from_bgrx(emu.display_buffer_as_rgbx(), (256, 384))


def lower(emu):
    return screen(emu).crop((0, 192, 256, 384))


def upper(emu):
    return screen(emu).crop((0, 0, 256, 192))


def save(emu, path, which="both"):
    {"both": screen, "lower": lower, "upper": upper}[which](emu).save(path)
