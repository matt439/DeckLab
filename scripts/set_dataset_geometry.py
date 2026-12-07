"""Residual rectification error after locating a card, applied to a synthetic cue patch."""
import math
import zlib

from PIL import Image


# Cycle independently within each of the generator's eight camera conditions.
# Two distinct edge-crop directions retain the central evidence on positive examples.
_POSES = (("centered", "none"), ("roll", "mild"), ("shift", "mild"),
          ("scale", "moderate"), ("shear", "moderate"), ("keystone", "moderate"),
          ("compound", "strong"), ("clip-x", "strong"), ("clip-y", "strong"))
_ABSENT = (("centered", "none"), ("roll", "mild"), ("shift", "mild"), ("scale", "mild"),
           ("shear", "mild"), ("keystone", "mild"))
_UNREADABLE = _POSES + (("missed", "unrecoverable"), ("wrong-corner", "unrecoverable"))


def _matrix(width, height, dx, dy, scale, roll, hx, hy, px, py):
    """Forward homography in pixel-edge coordinates, with the patch center as origin."""
    cx, cy = width/2, height/2
    theta = math.radians(roll)
    cosine, sine = scale * math.cos(theta), scale * math.sin(theta)
    a, b = cosine - sine*hy, cosine*hx - sine
    d, e = sine + cosine*hy, sine*hx + cosine
    g, h, i = px/cx, py/cy, 1-px-py
    tx, ty = cx + dx, cy + dy
    return (a+tx*g, b+tx*h, tx*i-a*cx-b*cy,
            d+ty*g, e+ty*h, ty*i-d*cx-e*cy, g, h, i)


def _project(matrix, x, y):
    a, b, c, d, e, f, g, h, i = matrix
    divisor = g*x + h*y + i
    return [round((a*x+b*y+c)/divisor, 4), round((d*x+e*y+f)/divisor, 4)]


def _inverse_coefficients(matrix):
    """Pillow samples output pixels back into the source using the inverse homography."""
    a, b, c, d, e, f, g, h, i = matrix
    scale = a*e-b*d
    return tuple(v/scale for v in (e*i-f*h, c*h-b*i, b*f-c*e,
                                    f*g-d*i, a*i-c*g, c*d-a*f, d*h-e*g, b*g-a*h))


def rectification(image, task, split, label, index, rng):
    """Return the warped RGB patch and the exact source-to-output corner projections."""
    width, height = image.size
    poses = _ABSENT if label == "_absent" else _UNREADABLE if label == "_unreadable" else _POSES
    phase = zlib.crc32(f"{task}/{split}/{label}".encode("utf-8"))
    block, condition = divmod(index, 8)
    family, severity = poses[(block + condition + phase) % len(poses)]
    sign = 1 if (block//len(poses) + condition + phase) % 2 else -1
    other = rng.choice((-1, 1))
    dx = dy = roll = hx = hy = px = py = 0.
    scale = 1.
    if family == "roll":
        roll = sign*rng.uniform(1.2, 4.5)
    elif family == "shift":
        dx, dy = sign*width*rng.uniform(.02, .07), other*height*rng.uniform(.025, .075)
    elif family == "scale":
        scale += sign*(rng.uniform(.02, .07) if severity == "mild" else rng.uniform(.09, .20))
    elif family == "shear":
        amount = .045 if severity == "mild" else .14
        hx, hy = sign*rng.uniform(.02, amount), other*rng.uniform(.015, amount*.65)
    elif family == "keystone":
        amount = .035 if severity == "mild" else .13
        px, py = sign*rng.uniform(.012, amount), other*rng.uniform(.012, amount)
    elif family == "compound":
        roll, scale = sign*rng.uniform(5, 10), rng.uniform(.90, 1.10)
        dx, dy = other*width*rng.uniform(.035, .07), sign*height*rng.uniform(.045, .09)
        hx, px, py = other*rng.uniform(.025, .085), sign*rng.uniform(.06, .12), other*rng.uniform(.05, .12)
    elif family in ("clip-x", "clip-y"):
        scale, roll = rng.uniform(1.07, 1.17), other*rng.uniform(1., 3.2)
        dx = sign*width*(rng.uniform(.23, .28) if family == "clip-x" else rng.uniform(.015, .055))
        dy = other*height*(rng.uniform(.21, .27) if family == "clip-y" else rng.uniform(.015, .055))
    elif family == "missed":
        dx, dy = sign*width*rng.uniform(1., 1.15), other*height*rng.uniform(.18, .45)
    elif family == "wrong-corner":
        scale = rng.uniform(4., 6.)
        # Magnify a corner of the patch where an incorrect location finds paper or a frame.
        dx, dy = sign*width*scale*.42, other*height*scale*.42

    matrix = _matrix(width, height, dx, dy, scale, roll, hx, hy, px, py)
    corners = [[0, 0], [width, 0], [width, height], [0, height]]
    metadata = dict(geometry=family, geometry_severity=severity, geometry_params={
        "source_corners": corners, "projected_corners": [_project(matrix, x, y) for x, y in corners],
        "shift_px": [round(dx, 4), round(dy, 4)], "roll_deg": round(roll, 4),
        "scale": round(scale, 6), "shear": [round(hx, 6), round(hy, 6)],
        "keystone": [round(px, 6), round(py, 6)]})
    rgb = image if image.mode == "RGB" else image.convert("RGB")
    if family == "centered":
        return rgb, metadata
    fill = rgb.getpixel((0, 0))
    warped = rgb.transform(rgb.size, Image.Transform.PERSPECTIVE, _inverse_coefficients(matrix),
                           resample=Image.Resampling.BICUBIC, fillcolor=fill)
    return warped, metadata
