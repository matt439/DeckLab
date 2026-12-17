"""Deterministic errors in reported card corners, independent of the photographed pose."""
import math
import random


def corner_error(quad, estimate, shape):
    """Mean Euclidean corner error in pixels divided by the mean true card diagonal."""
    if estimate is None:
        return None
    w, h = shape
    points = [(x * w, y * h) for x, y in quad]
    diagonal = (math.dist(points[0], points[2]) + math.dist(points[1], points[3])) / 2
    if diagonal == 0:
        raise ValueError("The card diagonal must be positive")
    distance = sum(math.dist(p, (x * w, y * h)) for p, (x, y) in zip(points, estimate))
    return distance / (4 * diagonal)


def estimated_corners(quad, mode, seed, shape):
    """Perturb a TL, TR, BR, BL normalized quad. Shape is (image width, image height)."""
    if mode == "missing":
        return None
    if mode == "exact":
        return [[float(x), float(y)] for x, y in quad]
    if mode not in {"mild", "severe"}:
        raise ValueError(f"Unknown corner-error mode {mode}")
    w, h = shape
    points = [(x * w, y * h) for x, y in quad]
    cx = sum(x for x, _ in points) / 4
    cy = sum(y for _, y in points) / 4
    # Work in the card's projected left/right and top/bottom directions. A
    # sideways card gets the same relative errors as an upright one.
    tl, tr, br, bl = points
    across = [(tr[i] - tl[i] + br[i] - bl[i]) / 2 for i in (0, 1)]
    down = [(bl[i] - tl[i] + br[i] - tr[i]) / 2 for i in (0, 1)]
    rng = random.Random(seed)

    def signed():
        return rng.uniform(.55, 1) * rng.choice((-1, 1))

    magnitude = 1 if mode == "mild" else 5
    angle = math.radians(1.25 * magnitude * signed())
    scale = 1 + .014 * magnitude * signed()
    dx, dy = .014 * magnitude * signed(), .012 * magnitude * signed()
    taper = .013 * magnitude * signed()
    estimated = []
    for (x, y), perspective in zip(points, (1, -1, 1, -1)):
        x, y = (x - cx) * scale, (y - cy) * scale
        px = cx + math.cos(angle) * x - math.sin(angle) * y
        py = cy + math.sin(angle) * x + math.cos(angle) * y
        px += (dx + perspective * taper) * across[0] + dy * down[0]
        py += (dx + perspective * taper) * across[1] + dy * down[1]
        estimated.append([px / w, py / h])
    return estimated
