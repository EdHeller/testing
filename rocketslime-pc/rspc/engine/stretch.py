"""Directional stretch ("elastic") transform for Rocket's charge.

The sprite is not swapped for a pre-drawn tube: the walking frame is run through an affine
transform that elongates it along the held direction (and thins it a little across it), with the
trailing end pinned so the body grows *toward* the direction.  Pure math + PIL, no pygame, so it
can be unit-tested.
"""
import math
from PIL import Image

# 8 facings, 0 = up, clockwise (same order as the sprite banks)
DIR_VEC = [(0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1)]


def unit(dir_index):
    dx, dy = DIR_VEC[dir_index % 8]
    n = math.hypot(dx, dy)
    return dx / n, dy / n


def stretch_matrix(dir_index, s_par, s_perp):
    """2x2 matrix scaling by s_par along the direction and s_perp across it."""
    dx, dy = unit(dir_index)
    a = s_perp + (s_par - s_perp) * dx * dx
    b = (s_par - s_perp) * dx * dy
    d = s_perp + (s_par - s_perp) * dy * dy
    return a, b, b, d


def scales_for(charge, max_stretch=1.8, volume_keep=0.5):
    """charge 0..1 -> (s_par, s_perp). Length grows smoothly; width shrinks by s^-volume_keep."""
    c = max(0.0, min(1.0, charge))
    ease = c * c * (3 - 2 * c)                      # slow start, slow finish
    s_par = 1.0 + max_stretch * ease
    return s_par, s_par ** -volume_keep


def stretch_image(img: Image.Image, origin, dir_index, s_par, s_perp, anchor_back=10):
    """Transform `img` (RGBA, its top-left sits at `origin` relative to the sprite centre).

    The point `anchor_back` px behind the centre (against the direction) stays fixed.
    Returns (new_img, new_origin)."""
    a, b, c, d = stretch_matrix(dir_index, s_par, s_perp)
    ux, uy = unit(dir_index)
    ax, ay = -ux * anchor_back, -uy * anchor_back
    w, h = img.size
    ox, oy = origin
    # forward map of the four corners -> output bbox (all in sprite-centre coordinates)
    pts = []
    for cx, cy in ((ox, oy), (ox + w, oy), (ox, oy + h), (ox + w, oy + h)):
        px, py = cx - ax, cy - ay
        pts.append((ax + a * px + b * py, ay + c * px + d * py))
    x0, x1 = math.floor(min(p[0] for p in pts)), math.ceil(max(p[0] for p in pts))
    y0, y1 = math.floor(min(p[1] for p in pts)), math.ceil(max(p[1] for p in pts))
    det = a * d - b * c
    ia, ib, ic, id_ = d / det, -b / det, -c / det, a / det
    ow, oh = max(1, x1 - x0), max(1, y1 - y0)
    # PIL wants, for each OUTPUT pixel (u, v), the INPUT pixel. Work in centre coordinates:
    #   out_centre = (x0 + u + .5, y0 + v + .5);  in_centre = A^-1 (out - anchor) + anchor
    #   in_pixel   = in_centre - origin - .5
    def lin(i0, i1, off):
        return i0, i1, off
    # in_x = ia*(x0+u+.5-ax) + ib*(y0+v+.5-ay) + ax - ox - .5
    cx = ia * (x0 + .5 - ax) + ib * (y0 + .5 - ay) + ax - ox - .5
    cy = ic * (x0 + .5 - ax) + id_ * (y0 + .5 - ay) + ay - oy - .5
    out = img.transform((ow, oh), Image.AFFINE, (ia, ib, cx, ic, id_, cy), resample=Image.NEAREST)
    return out, (x0, y0)
