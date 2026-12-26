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

// In upright card coordinates: title bar and bottom-left collector/set strip.
const COL_LIVE_TEXT_STRIPS = {
  title: [.060, .75, .049, .101],
  collector: [.045, .39, .926, .973],
};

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
  function panel(left, right, top, bottom, field) {
    const [tl, tr, br, bl] = [point(left, top), point(right, top), point(right, bottom), point(left, bottom)];
    const xs = [tl[0], tr[0], br[0], bl[0]], ys = [tl[1], tr[1], br[1], bl[1]];
    const x0 = Math.max(0, Math.floor(Math.min(...xs))-1), y0 = Math.max(0, Math.floor(Math.min(...ys))-1);
    const w = Math.min(width, Math.ceil(Math.max(...xs))+1) - x0;
    const h = Math.min(height, Math.ceil(Math.max(...ys))+1) - y0;
    if (w < 3 || h < 3) return {detail: 0, white: 0, ink: 0, lit: 0};
    colLiveDrawCardRegion(context, video, crop, width, height, x0, y0, w, h);
    const rgba = context.getImageData(x0, y0, w, h).data;
    const gray = new Uint8Array(w*h);
    for (let i = 0; i < gray.length; i++)
      gray[i] = (77 * rgba[4*i] + 150 * rgba[4*i+1] + 29 * rgba[4*i+2]) >> 8;
    // Measure title and collector sharpness strictly inside their text strips so
    // outer frame borders or artist text outside them cannot inflate blur scores.
    const inner = field === "title" || field === "collector";
    const [ml, mr, mt, mb] = inner ? COL_LIVE_TEXT_STRIPS[field] : [left, right, top, bottom];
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
        hash = Math.imul(hash ^ light, 16777619);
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
  // Older white-bordered cards can have an empty white footer; keep them clear unless the face above is also blank.
  const blankWhiteFooter = !nameOnly && !washed(name) && washed(collector) && !washed(panel(.1, .57, .83, .88));
  const outside = ([x, y]) => x < .015 || x > .985 || y < .015 || y > .985;
  const clipped = Boolean(outline && outline.some(outside));
  if (clipped) issue = "clipped";
  else if (name.lit < .006 || (!nameOnly && collector.lit < .006)) issue = "dark";
  else if (name.detail < COL_LIVE_BLUR_MIN ||
      (!nameOnly && !blankWhiteFooter && (collector.detail < COL_LIVE_BLUR_MIN || score < COL_LIVE_SCORE_MIN)))
    issue = "blur";
  return {score, hash, title, footer, issue};
}

/** Two full-resolution canvases cover this one uninterrupted presentation. Give the
 * alternate credit for text that focus obscured in the best overall frame. */
function colLiveConsiderFrame(session, video, guide, motion, outline, maxSide = COL_LIVE_SIDE) {
  const crop = colOutlineStillCrop(video, guide, outline);
  session.qualityCanvas ||= document.createElement("canvas");
  const quality = colLiveTextQuality(session.qualityCanvas, video, crop, motion, outline, session.nameOnly);
  quality.crop = crop;
  quality.outline = outline;
  if (session.detector.samples === 1) session.best = session.second = null;
  if ((session.best && quality.hash === session.best.hash) ||
      (session.second && quality.hash === session.second.hash)) return quality;
  function complement(primary, other) {
    return .25 * other.score + Math.max(0, other.title - primary.title) + Math.max(0, other.footer - primary.footer);
  }
  // Deck boxes count names. When the names are equally sharp keep the better whole
  // card for optional printing details. The alternate still covers complementary fields.
  function preferPrimary(previous) {
    if (Boolean(quality.issue) !== Boolean(previous.issue)) return !quality.issue;
    if (session.nameOnly && quality.title !== previous.title) return quality.title > previous.title;
    return quality.score >= previous.score;
  }
  // Avoid synchronous high-resolution canvas copies during sustained blur or negligible score jitter.
  if (quality.issue === "blur" && session.best) {
    if (!session.best.issue || quality.score < session.best.score * 1.05) return quality;
  }
  if (!session.best || preferPrimary(session.best)) {
    const sameClear = session.best && !quality.issue && !session.best.issue;
    const tinyGain = session.best && (session.nameOnly
      ? quality.title < session.best.title * 1.03 && quality.score < session.best.score * 1.03
      : quality.score < session.best.score * 1.03);
    if (sameClear && session.second && tinyGain) {
      const secondStrong = !session.second.issue && session.second.score >= session.best.score * .90;
      if (!secondStrong && complement(session.best, quality) > complement(session.best, session.second)) {
        session.alternateStill ||= document.createElement("canvas");
        colLiveKeepStill(session.alternateStill, video, crop, maxSide);
        session.second = quality;
      }
      return quality;
    }
    if (session.best && (!session.second || complement(quality, session.best) >= complement(quality, session.second))) {
      session.alternateStill ||= document.createElement("canvas");
      [session.still, session.alternateStill] = [session.alternateStill, session.still];
      session.second = session.best;
    }
    colLiveKeepStill(session.still, video, crop, maxSide);
    session.best = quality;
  } else if (quality.issue !== "blur" && (!session.second || ((!quality.issue || Boolean(session.second.issue)) && complement(session.best, quality) > complement(session.best, session.second)))) {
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
  const frameIssue = quality.issue || "";
  let textIssue = session.best.issue || "";
  // One lucky borderline frame must not mask ongoing blur or fire mid-AF convergence.
  if (!textIssue && frameIssue === "blur" && session.best.score < 32) textIssue = "blur";
  if (!textIssue && prevScore > 0 && quality.score >= 1.22 * prevScore) textIssue = "focus";
  session.textIssue = textIssue;
  return {quality, frameIssue, textIssue};
}
