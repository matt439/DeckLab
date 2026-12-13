/* Pick two views of one physical card using the legibility of its name and collector panel. */
"use strict";

const COL_LIVE_SIDE = 1800;             // cap live bursts to cut upload bytes while keeping collector glyphs crisp
const COL_LIVE_QUALITY = 0.80;          // JPEG quality for live bursts (manual photo uploads keep COL_SCAN_QUALITY)
const COL_LIVE_BLUR_MIN = 8;            // minimum title/collector detail (rejects defocused frames like q=15.5)
const COL_LIVE_SCORE_MIN = 26;          // minimum combined title+footer score for edition captures

function colLiveKeepStill(canvas, video, crop, maxSide = COL_SCAN_SIDE) {
  const scale = Math.min(1, maxSide / Math.max(crop.width, crop.height));
  const width = Math.max(1, Math.round((crop.sideways ? crop.height : crop.width) * scale));
  const height = Math.max(1, Math.round((crop.sideways ? crop.width : crop.height) * scale));
  if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
  colLiveDrawCard(canvas.getContext("2d"), video, crop, width, height);
}

/** toBlob snapshots both canvases before the next presentation may reuse them. */
function encodePresentation(session, includeAlternate, quality = COL_LIVE_QUALITY) {
  const best = colScanEncodeCanvas(session.still, quality, {binary: true}).catch(() => null);
  const alternate = includeAlternate && session.second
    ? colScanEncodeCanvas(session.alternateStill, quality, {binary: true}).catch(() => null) : null;
  session.best = session.second = null;
  return {best, alternate};
}

/** Measure the current manual exposure independently of the last automatic capture's outline. */
function colLiveShutterCrop(canvas, video, guide) {
  let outline = null;
  if (canvas) {
    try { outline = colOutlineFrame(canvas, video, guide); }
    catch (_) { /* A still can be captured without the optional outline. */ }
  }
  return {crop: colOutlineStillCrop(video, guide, outline), outline};
}

// In upright card coordinates. The collector number and set are on the left,
// and a conventional expansion symbol sits at the right of the type line.
const COL_LIVE_GLARE_FIELDS = {
  title: [.060, .75, .049, .101],
  collector: [.045, .39, .926, .973],
  symbol: [.84, .945, .565, .609],
};

/** Find a connected clipped patch that crosses a printed field. Sample the native
 * exposure so a thin dark stroke on white stock still breaks up the bright patch. */
function colLiveGlareRegion(field, bounds, point, outline, rgba, x0, y0, width, height) {
  const [left, right, top, bottom] = bounds;
  const [start, end, upper, lower] = COL_LIVE_GLARE_FIELDS[field];
  const cols = Math.ceil((right - left) / .018), rows = Math.ceil((bottom - top) / .010);
  const du = (right - left) / cols, dv = (bottom - top) / rows;
  const bright = new Uint8Array(cols * rows), dim = new Uint8Array(cols * rows);
  // Check several pixels per tile. A bright letter, a mana pip, or a few
  // specular pixels do not hide a row of lettering.
  for (let row = 0; row < rows; row++) {
    for (let col = 0; col < cols; col++) {
      let clipped = 0, shadow = 0, darkInk = false;
      for (let sy = 0; sy < 4; sy++) {
        const v = top + (row + (sy + .5) / 4) * dv;
        const a = point(left + (col + .125) * du, v), b = point(left + (col + .875) * du, v);
        for (let sx = 0; sx < 4; sx++) {
          const x = Math.floor(a[0] + (b[0] - a[0]) * sx / 3) - x0;
          const y = Math.floor(a[1] + (b[1] - a[1]) * sx / 3) - y0;
          if (x < 1 || x >= width - 1 || y < 1 || y >= height - 1) continue;
          const i = 4 * (y * width + x), channel = Math.min(rgba[i], rgba[i+1], rgba[i+2]);
          if (channel >= 236) clipped++;
          if (Math.max(rgba[i], rgba[i+1], rgba[i+2]) < 218) shadow++;
          if (channel < 180 || rgba[i-4] < 150 || rgba[i+4] < 150) darkInk = true;
        }
      }
      bright[row * cols + col] = clipped >= 15 && !darkInk;
      dim[row * cols + col] = shadow >= 10;
    }
  }
  let best = null, bestArea = 0;
  for (let index = 0; index < bright.length; index++) {
    if (!bright[index]) continue;
    const pending = [index], shoulderRows = new Set();
    bright[index] = 0;
    let minCol = cols, maxCol = -1, minRow = rows, maxRow = -1;
    let topRow = rows, bottomRow = -1, area = 0;
    while (pending.length) {
      const cell = pending.pop(), col = cell % cols, row = Math.floor(cell / cols);
      const u = left + (col + .5) * du, v = top + (row + .5) * dv;
      topRow = Math.min(topRow, row);
      bottomRow = Math.max(bottomRow, row);
      if (v >= upper && v <= lower) {
        if (u >= start && u <= end) {
          area++;
          minCol = Math.min(minCol, col);
          maxCol = Math.max(maxCol, col);
          minRow = Math.min(minRow, row);
          maxRow = Math.max(maxRow, row);
        }
        // Follow the connected bright patch to darker stock on the same row.
        // The unprinted end of a pale title bar usually has no such falloff.
        if (field === "symbol" || (u >= start && u <= end)) {
          for (let x = Math.max(0, col - 4); x <= Math.min(cols - 1, col + 4); x++) {
            if (dim[row * cols + x]) {
              shoulderRows.add(row);
              break;
            }
          }
        }
      }
      for (const next of [col > 0 ? cell - 1 : -1, col + 1 < cols ? cell + 1 : -1, cell - cols, cell + cols]) {
        if (bright[next]) {
          bright[next] = 0;
          pending.push(next);
        }
      }
    }
    const coversCharacters = area >= 5 && maxCol > minCol && maxRow > minRow;
    const crossesField = topRow < minRow || bottomRow > maxRow;
    if (!coversCharacters || !crossesField || shoulderRows.size < 2 || area <= bestArea) continue;
    bestArea = area;
    best = [Math.max(start, left + minCol * du), Math.min(end, left + (maxCol + 1) * du),
      Math.max(upper, top + minRow * dv), Math.min(lower, top + (maxRow + 1) * dv)];
  }
  return best && colLiveGlarePolygon(field, best, outline);
}

function colLiveGlarePolygon(field, [left, right, top, bottom], outline) {
  const corners = [[left, top], [right, top], [right, bottom], [left, bottom]].map(([u, v]) =>
    [0, 1].map(i => (1-v) * ((1-u)*outline[0][i] + u*outline[1][i]) +
      v * ((1-u)*outline[3][i] + u*outline[2][i])));
  return {field, corners};
}

function colLiveTextQuality(canvas, video, crop, motion, outline, nameOnly = false) {
  const sourceWidth = crop.sideways ? crop.height : crop.width;
  const sourceHeight = crop.sideways ? crop.width : crop.height;
  const cardWidth = outline ? Math.hypot((outline[1][0]-outline[0][0])*video.videoWidth,
    (outline[1][1]-outline[0][1])*video.videoHeight) : sourceWidth;
  const rawWidth = Math.max(1, Math.min(sourceWidth, 1024, Math.round(640*sourceWidth/Math.max(1,cardWidth))));
  const snapped = sourceWidth > 640 ? Math.min(sourceWidth, 1024, Math.max(64, Math.round(rawWidth / 64) * 64)) : rawWidth;
  const width = sourceWidth > 640 && canvas.width >= 64 && canvas.width <= sourceWidth &&
    Math.abs(canvas.width - rawWidth) <= Math.max(48, rawWidth * .10) ? canvas.width : snapped;
  const height = Math.max(1, Math.round(width * sourceHeight / sourceWidth));
  if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
  const context = canvas.getContext("2d", {willReadFrequently: true});
  const corners = outline?.map(([x, y]) => {
    const u = (x * video.videoWidth - crop.x) / crop.width, v = (y * video.videoHeight - crop.y) / crop.height;
    return [(crop.sideways ? 1 - v : u) * width, (crop.sideways ? u : v) * height];
  }) || [[0, 0], [width, 0], [width, height], [0, height]];
  function point(u, v) {
    return [0, 1].map(i => (1-v) * ((1-u)*corners[0][i] + u*corners[1][i]) +
      v * ((1-u)*corners[3][i] + u*corners[2][i]));
  }
  let hash = 2166136261;
  for (const pixel of motion) hash = Math.imul(hash ^ pixel, 16777619);
  const glareRegions = [];
  function panel(left, right, top, bottom, field, hashPixels = true) {
    const [tl, tr, br, bl] = [point(left, top), point(right, top), point(right, bottom), point(left, bottom)];
    const xs = [tl[0], tr[0], br[0], bl[0]], ys = [tl[1], tr[1], br[1], bl[1]];
    const x0 = Math.max(0, Math.floor(Math.min(...xs))-1), y0 = Math.max(0, Math.floor(Math.min(...ys))-1);
    const w = Math.min(width, Math.ceil(Math.max(...xs))+1) - x0;
    const h = Math.min(height, Math.ceil(Math.max(...ys))+1) - y0;
    if (w < 3 || h < 3) return {detail: 0, white: 0, ink: 0, lit: 0};
    colLiveDrawCardRegion(context, video, crop, width, height, x0, y0, w, h);
    const rgba = context.getImageData(x0, y0, w, h).data;
    if (field && outline) {
      const region = colLiveGlareRegion(field, [left, right, top, bottom], point, outline, rgba, x0, y0, w, h);
      if (region) glareRegions.push(region);
    }
    if (field === "symbol") return;
    const gray = new Uint8Array(w*h);
    for (let i = 0; i < gray.length; i++)
      gray[i] = (77 * rgba[4*i] + 150 * rgba[4*i+1] + 29 * rgba[4*i+2]) >> 8;
    // Measure title and collector sharpness strictly inside their text strips so
    // outer frame borders or artist text outside them cannot inflate blur scores.
    const inner = field === "title" || field === "collector";
    const [ml, mr, mt, mb] = inner ? COL_LIVE_GLARE_FIELDS[field] : [left, right, top, bottom];
    const [mtl, mtr, mbr, mbl] = inner ? [point(ml, mt), point(mr, mt), point(mr, mb), point(ml, mb)] : [tl, tr, br, bl];
    // Follow the printed panel inside a tilted outline. Measure edges in the native
    // pixels, so rotation and rounding do not create sharpness through resampling.
    const rows = Math.max(1, Math.round(Math.hypot(mbl[0]-mtl[0], mbl[1]-mtl[1])));
    const cols = Math.max(1, Math.round(Math.hypot(mtr[0]-mtl[0], mtr[1]-mtl[1])));
    let energy = 0, count = 0, white = 0, ink = 0, lit = 0;
    for (let row = 0; row < rows; row++) {
      const v = (row+.5)/rows;
      const ax = mtl[0] + v*(mbl[0]-mtl[0]), ay = mtl[1] + v*(mbl[1]-mtl[1]);
      const dx = (mtr[0] + v*(mbr[0]-mtr[0])-ax)/cols, dy = (mtr[1] + v*(mbr[1]-mtr[1])-ay)/cols;
      for (let col = 0; col < cols; col++) {
        const x = Math.floor(ax+(col+.5)*dx)-x0, y = Math.floor(ay+(col+.5)*dy)-y0;
        if (x < 1 || x >= w-1 || y < 1 || y >= h-1) continue;
        const i = y*w+x, light = gray[i];
        if (hashPixels) hash = Math.imul(hash ^ light, 16777619);
        const laplacian = Math.abs(gray[i-1] + gray[i+1] + gray[i-w] + gray[i+w] - 4*light);
        // A hard specular boundary or a few noisy pixels should not outweigh a whole line of text.
        const edge = laplacian / (1 + laplacian / 192);
        energy += edge*edge;
        if (light >= 246) white++;
        if (light < 115) ink++;
        if (light > 48) lit++;
        count++;
      }
    }
    count = Math.max(1, count);
    return {detail: Math.sqrt(energy/count), white: white/count, ink: ink/count, lit: lit/count};
  }
  const name = panel(.05, .81, .028, .137, "title"), collector = panel(.032, .68, .90, .987, "collector");
  const title = name.detail, footer = collector.detail;
  const score = title + footer + Math.min(title, footer);
  // Give autofocus or a small adjustment time to help only when the signal is especially poor.
  let issue = "";
  const washed = p => p.white > .78 && p.ink < .02 && p.detail < 7;
  // Older white-bordered cards can have an empty white footer. Look for the
  // reflection extending onto the card face before asking the user to tilt.
  const washedName = washed(name);
  // Preserve the prior quality hash: sample the additional strip only when
  // the title has not already established the broad glare condition.
  const washedFooter = !washedName && washed(collector) && washed(panel(.1, .57, .83, .88));
  const blankWhiteFooter = !nameOnly && washed(collector) && !washedFooter;
  const outside = ([x, y]) => x < .015 || x > .985 || y < .015 || y > .985;
  const clipped = Boolean(outline && outline.some(outside));
  if (washedName || (!nameOnly && washedFooter)) issue = "glare";
  else if (clipped) issue = "clipped";
  else if (name.lit < .006 || (!nameOnly && collector.lit < .006)) issue = "dark";
  else if (name.detail < COL_LIVE_BLUR_MIN ||
      (!nameOnly && !blankWhiteFooter && (collector.detail < COL_LIVE_BLUR_MIN || score < COL_LIVE_SCORE_MIN)))
    issue = "blur";
  if (outline) {
    // An older white-bordered printing can be blank across the bottom. A broad
    // collector reflection should cross the edge of that strip onto the face.
    const coveredFooter = washedFooter || (washed(collector) && washed(panel(.06, .52, .886, .900, null, false)));
    for (const [field, covered] of [["title", washedName], ["collector", coveredFooter]]) {
      if (covered && !glareRegions.some(region => region.field === field))
        glareRegions.push(colLiveGlarePolygon(field, COL_LIVE_GLARE_FIELDS[field], outline));
    }
    panel(.68, .982, .535, .645, "symbol");
  }
  return {score, hash, title, footer, issue, glareRegions};
}

/** Only glare over a field this capture needs should ask the collector to wait or tilt. */
function colLiveRequiredGlare(quality, nameOnly) {
  const regions = quality.glareRegions || [];
  return nameOnly ? regions.filter(region => region.field === "title") : regions;
}

/** Two full-resolution canvases cover this one uninterrupted presentation. Give the
 * alternate credit for text that glare or focus obscured in the best overall frame. */
function colLiveConsiderFrame(session, video, guide, motion, outline, maxSide = COL_LIVE_SIDE) {
  const crop = colOutlineStillCrop(video, guide, outline);
  session.qualityCanvas ||= document.createElement("canvas");
  const quality = colLiveTextQuality(session.qualityCanvas, video, crop, motion, outline, session.nameOnly);
  quality.crop = crop;
  quality.outline = outline;
  if (session.detector.samples === 1) session.best = session.second = null;
  // The exposure hash samples the title, footer and coarse motion image. A
  // cleared set symbol can fall between those samples.
  const fields = sample => sample.glareRegions || [];
  const obscures = (sample, field) => fields(sample).some(region => region.field === field);
  function sameExposure(previous) {
    return previous && quality.hash === previous.hash &&
      fields(quality).length === fields(previous).length && fields(quality).every(({field}) => obscures(previous, field));
  }
  if (sameExposure(session.best) || sameExposure(session.second)) return quality;
  function complement(primary, other) {
    return .25 * other.score + Math.max(0, other.title - primary.title) + Math.max(0, other.footer - primary.footer);
  }
  function compareAlternates(primary, a, b) {
    const revealed = sample => sample.issue ? 0 : fields(primary).filter(({field}) => !obscures(sample, field)).length;
    const extraFields = revealed(a) - revealed(b);
    if (extraFields) return extraFields;
    if (session.nameOnly && obscures(a, "title") !== obscures(b, "title")) return obscures(a, "title") ? -1 : 1;
    return complement(primary, a) - complement(primary, b);
  }
  const clarity = sample => sample.issue ? -Infinity : -colLiveRequiredGlare(sample, session.nameOnly).length;
  // Deck boxes count names. When the names are equally sharp keep the better whole
  // card for optional printing details. The alternate still covers complementary fields.
  function preferPrimary(previous) {
    const currentClarity = clarity(quality), priorClarity = clarity(previous);
    if (currentClarity !== priorClarity) return currentClarity > priorClarity;
    if (session.nameOnly) {
      if (quality.title !== previous.title) return quality.title > previous.title;
      if (fields(quality).length !== fields(previous).length) return fields(quality).length < fields(previous).length;
    }
    return quality.score >= previous.score;
  }
  // Avoid synchronous high-resolution canvas copies during sustained blur or negligible score jitter.
  if (quality.issue === "blur" && session.best) {
    if (!session.best.issue || quality.score < session.best.score * 1.05) return quality;
  }
  if (!session.best || preferPrimary(session.best)) {
    const sameClear = session.best && !quality.issue && !session.best.issue &&
      clarity(quality) === clarity(session.best) && fields(quality).length === fields(session.best).length &&
      fields(quality).every(({field}) => obscures(session.best, field));
    if (sameClear && session.second && quality.score < session.best.score * 1.03) {
      const secondStrong = !session.second.issue && session.second.score >= session.best.score * .90 &&
        fields(session.best).every(({field}) => !obscures(session.second, field) || obscures(quality, field));
      if (!secondStrong && compareAlternates(session.best, quality, session.second) > 0) {
        session.alternateStill ||= document.createElement("canvas");
        colLiveKeepStill(session.alternateStill, video, crop, maxSide);
        session.second = quality;
      }
      return quality;
    }
    if (session.best && (!session.second || compareAlternates(quality, session.best, session.second) >= 0)) {
      session.alternateStill ||= document.createElement("canvas");
      [session.still, session.alternateStill] = [session.alternateStill, session.still];
      session.second = session.best;
    }
    colLiveKeepStill(session.still, video, crop, maxSide);
    session.best = quality;
  } else if (quality.issue !== "blur" && (!session.second || compareAlternates(session.best, quality, session.second) > 0)) {
    session.alternateStill ||= document.createElement("canvas");
    colLiveKeepStill(session.alternateStill, video, crop, maxSide);
    session.second = quality;
  }
  return quality;
}

/** Evaluate a settled frame, holding through persistent blur or active autofocus sharpening. */
function colLiveObserveSteadyFrame(session, video, crop, frame, quad) {
  const prevScore = session.detector.samples === 1 ? 0 : (session.lastQualityScore || 0);
  const quality = colLiveConsiderFrame(session, video, crop, frame, quad, COL_LIVE_SIDE);
  session.lastQualityScore = quality.score;
  const glareRegions = colLiveRequiredGlare(quality, session.nameOnly);
  const frameIssue = quality.issue || (glareRegions.length ? "glare" : "");
  let textIssue = session.best.issue || (colLiveRequiredGlare(session.best, session.nameOnly).length ? "glare" : "");
  // One lucky borderline frame must not mask ongoing blur or fire mid-AF convergence.
  if (!textIssue && frameIssue === "blur" && session.best.score < 32) textIssue = "blur";
  if (!textIssue && prevScore > 0 && quality.score >= 1.22 * prevScore) textIssue = "focus";
  session.textIssue = textIssue;
  return {quality, glareRegions, frameIssue, textIssue};
}
