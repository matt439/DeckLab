"""Find a visible older credit panel below the rules box without a modern set-code line."""


def patch(cv, np, source, matrix):
    # In a conventional older frame the card's colored paper runs under the
    # artist credit to an almost straight, dark or white printed bottom border.
    left, top, width, height = 32, 1240, 750, 136
    rect = np.float32([[(left, top), (left+width, top), (left+width, top+height), (left, top+height)]])
    native = cv.perspectiveTransform(rect, cv.invert(matrix)[1])[0]
    if (not np.isfinite(native).all() or np.any(native < 1)
            or np.any(native >= np.float32(source.shape[1::-1])-1)
            or cv.contourArea(native) < width * height * .18):
        return None
    offset = np.float64(((1, 0, -left), (0, 1, -top), (0, 0, 1)))
    panel = cv.warpPerspective(source, offset @ matrix, (width, height), flags=cv.INTER_LINEAR)
    border = np.median(panel[-5:, :310], axis=(0, 1))
    if border.max()-border.min() > 32 or 72 < border.mean() < 178:
        return None
    delta = np.max(np.abs(panel.astype(np.float32) - border), axis=2)
    bottom, strengths = [], []
    for x in (12, 95, 180, 290):
        band = np.median(delta[:, x:x+38], axis=1)
        smoothed = np.convolve(band, np.ones(5)/5, mode="same")
        transitions = smoothed[72:124] - smoothed[80:132]
        at = int(np.argmax(transitions))
        if transitions[at] >= 15 and smoothed[min(at+88, height-3)] <= 31:
            bottom.append(at+76)
            strengths.append(transitions[at])
    if len(bottom) < 3 or max(bottom)-min(bottom) > 8 or np.median(strengths) < 20:
        return None
    edge = int(np.median(bottom))
    grey = cv.cvtColor(panel, cv.COLOR_RGB2GRAY).astype(np.float32)
    # Resolve multiple printed letter-sized components on the adjacent credit
    # line. A uniform dark bottom strip or a masked-off modern footer cannot
    # establish absence. Excess texture/contrast inside the code slot is also
    # ambiguous, including glare and a modern line with one lost letter.
    credit = grey[max(0, edge-85):edge-15, 115:720]
    detail = np.abs(credit-cv.GaussianBlur(credit, (9, 9), 2))
    _, _, stats, _ = cv.connectedComponentsWithStats((detail > 22).astype(np.uint8))
    if sum(2 <= w <= 31 and 5 <= h <= 27 and area >= 9 for _, _, w, h, area in stats[1:]) < 5:
        return None
    slot = grey[edge-22:edge-5, 18:117]
    # Printed halftone dots persist in the dark and white vintage scans. Smooth
    # sub-letter texture before looking for the sharper strokes of a footer word.
    visible = cv.GaussianBlur(slot, (5, 5), 1.)
    if np.percentile(np.abs(visible-cv.GaussianBlur(visible, (9, 9), 2.)), 91) > 19:
        return None
    if np.percentile(slot, 90) - np.percentile(slot, 10) < 3 or np.median(slot) > 237:
        return None
    return cv.resize(panel[edge-45:edge+7, 8:162], (128, 48), interpolation=cv.INTER_AREA)
