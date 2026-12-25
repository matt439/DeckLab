"""Card perspective warp and table-boundary helpers."""


def panel_transform(corners, image_size, width, height, left, top):
    """Map an enlarged upright panel into the camera quad for Pillow's inverse warp."""
    if len(corners) != 4 or any(len(p) != 2 or not all(-.15 <= c <= 1.15 for c in p) for p in corners):
        return None
    pts = [(x * image_size[0], y * image_size[1]) for x, y in corners]
    area = sum(ax * by - ay * bx for (ax, ay), (bx, by) in zip(corners, corners[1:] + corners[:1])) / 2
    if area < .01:
        return None
    edges = [(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1])]
    if any(dx * ey - dy * ex <= 0 for (dx, dy), (ex, ey) in zip(edges, edges[1:] + edges[:1])):
        return None
    # Perspective transform of the unit square. Offsets then map destination
    # pixel (0, 0) to the upper left of the footer, not the top of the card.
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = pts
    dx, dy = x0-x1+x2-x3, y0-y1+y2-y3
    det = (x1-x2)*(y3-y2) - (x3-x2)*(y1-y2)
    g = (dx*(y3-y2) - (x3-x2)*dy) / det
    h = ((x1-x2)*dy - dx*(y1-y2)) / det
    a, b = (x1*(1+g)-x0) / width, (x3*(1+h)-x0) / height
    d, e = (y1*(1+g)-y0) / width, (y3*(1+h)-y0) / height
    g, h = g / width, h / height
    denom = 1 + g*left + h*top
    return tuple(v / denom for v in (a, b, x0+a*left+b*top, d, e, y0+d*left+e*top, g, h))


def card_bounds(image):
    """Find an upright card when a uniform table surrounds it, otherwise use the whole image."""
    whole = (0, 0, image.width, image.height)
    w, h = 64, 88
    with image.resize((w, h)) as small, small.convert("RGB") as rgb:
        pixels = rgb.tobytes()
        corners = [rgb.getpixel((x, y)) for x in (1, w - 2) for y in (1, h - 2)]
    if any(max(channel) - min(channel) > 24 for channel in zip(*corners)):
        return whole
    back = [sum(channel) // 4 for channel in zip(*corners)]
    rows, columns = [0] * h, [0] * w
    for y in range(h):
        for x in range(w):
            i = (y * w + x) * 3
            if max(abs(pixels[i + c] - back[c]) for c in range(3)) > 25:
                rows[y] += 1
                columns[x] += 1
    xs = [x for x, count in enumerate(columns) if count > h * .35]
    ys = [y for y, count in enumerate(rows) if count > w * .35]
    if not xs or not ys:
        return whole
    # Leave two sample pixels on all sides for a slight rotation or a card border
    # close in colour to the table. Never crop a sleeve or frame filling the image.
    left, right = xs[0] - 2, xs[-1] + 3
    top, bottom = ys[0] - 2, ys[-1] + 3
    if not (0 < left < right < w and 0 < top < bottom < h):
        return whole
    width = (right - left) * image.width / w
    height = (bottom - top) * image.height / h
    if (right - left) * (bottom - top) < w * h * .42 or not .62 <= width / height <= .82:
        return whole
    return (round(left * image.width / w), round(top * image.height / h),
            round(right * image.width / w), round(bottom * image.height / h))


def source_quad(cv, np, corners, image_size):
    """Convert a convex clockwise card boundary from normalized coordinates to image pixels."""
    quad = np.asarray(corners, dtype=np.float32)
    if (quad.shape != (4, 2) or not np.isfinite(quad).all()
            or (quad < -.15).any() or (quad > 1.15).any()
            or not cv.isContourConvex(quad) or cv.contourArea(quad, oriented=True) < .01):
        return None
    return quad * np.float32(image_size)
