/* Pick two views of one physical card using the legibility of its name and collector panel. */
"use strict";

function colLiveKeepStill(canvas, video, crop) {
  const scale = Math.min(1, COL_SCAN_SIDE / Math.max(crop.width, crop.height));
  const width = Math.max(1, Math.round((crop.sideways ? crop.height : crop.width) * scale));
  const height = Math.max(1, Math.round((crop.sideways ? crop.width : crop.height) * scale));
  if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
  colLiveDrawCard(canvas.getContext("2d"), video, crop, width, height);
}

/** toBlob snapshots both canvases before the next presentation may reuse them. */
function encodePresentation(session, includeAlternate) {
  const best = colScanEncodeCanvas(session.still).catch(() => null);
  const alternate = includeAlternate && session.second ? colScanEncodeCanvas(session.alternateStill).catch(() => null) : null;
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

function colLiveTextQuality(canvas, video, crop, motion, outline) {
  const sourceWidth = crop.sideways ? crop.height : crop.width;
  const cardWidth = outline ? Math.hypot((outline[1][0]-outline[0][0])*video.videoWidth,
    (outline[1][1]-outline[0][1])*video.videoHeight) : sourceWidth;
  const width = Math.max(1, Math.min(sourceWidth, 1024, Math.round(640*sourceWidth/Math.max(1,cardWidth))));
  const height = Math.max(1, Math.round(width * 88 / 63));
  if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
  const context = canvas.getContext("2d", {willReadFrequently: true});
  colLiveDrawCard(context, video, crop, width, height);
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
  function panel(left, right, top, bottom) {
    const [tl, tr, br, bl] = [point(left, top), point(right, top), point(right, bottom), point(left, bottom)];
    const xs = [tl[0], tr[0], br[0], bl[0]], ys = [tl[1], tr[1], br[1], bl[1]];
    const x0 = Math.max(0, Math.floor(Math.min(...xs))-1), y0 = Math.max(0, Math.floor(Math.min(...ys))-1);
    const w = Math.min(width, Math.ceil(Math.max(...xs))+1) - x0;
    const h = Math.min(height, Math.ceil(Math.max(...ys))+1) - y0;
    if (w < 3 || h < 3) return {detail: 0, white: 0, ink: 0, lit: 0};
    const rgba = context.getImageData(x0, y0, w, h).data, gray = new Uint8Array(w*h);
    for (let i = 0; i < gray.length; i++)
      gray[i] = (77 * rgba[4*i] + 150 * rgba[4*i+1] + 29 * rgba[4*i+2]) >> 8;
    // Follow the printed panel inside a tilted outline. Measure edges in the native
    // pixels, so rotation and rounding do not create sharpness through resampling.
    const rows = Math.max(1, Math.round(Math.hypot(bl[0]-tl[0], bl[1]-tl[1])));
    const cols = Math.max(1, Math.round(Math.hypot(tr[0]-tl[0], tr[1]-tl[1])));
    let energy = 0, count = 0, white = 0, ink = 0, lit = 0;
    for (let row = 0; row < rows; row++) {
      const v = (row+.5)/rows;
      const ax = tl[0] + v*(bl[0]-tl[0]), ay = tl[1] + v*(bl[1]-tl[1]);
      const dx = (tr[0] + v*(br[0]-tr[0])-ax)/cols, dy = (tr[1] + v*(br[1]-tr[1])-ay)/cols;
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
  const name = panel(.05, .81, .028, .137), collector = panel(.032, .68, .90, .987);
  const title = name.detail, footer = collector.detail;
  const score = title + footer + Math.min(title, footer);
  // Give autofocus or a small adjustment time to help only when the signal is especially poor.
  let issue = "";
  const washed = p => p.white > .78 && p.ink < .02 && p.detail < 7;
  // Older white-bordered cards can have an empty white footer. Look for the
  // reflection extending onto the card face before asking the user to tilt.
  if (washed(name) || (washed(collector) && washed(panel(.1, .57, .83, .88)))) issue = "glare";
  else if ([name, collector].every(p => p.lit < .006)) issue = "dark";
  else if (Math.max(title, footer) < 3) issue = "blur";
  return {score, hash, title, footer, issue};
}

/** Two full-resolution canvases cover this one uninterrupted presentation. Give the
 * alternate credit for text that glare or focus obscured in the best overall frame. */
function colLiveConsiderFrame(session, video, guide, motion, outline) {
  const crop = colOutlineStillCrop(video, guide, outline);
  session.qualityCanvas ||= document.createElement("canvas");
  const quality = colLiveTextQuality(session.qualityCanvas, video, crop, motion, outline);
  quality.crop = crop;
  quality.outline = outline;
  if (session.detector.samples === 1) session.best = session.second = null;
  if (quality.hash === session.best?.hash || quality.hash === session.second?.hash) return;
  function complement(primary, other) {
    return .25 * other.score + Math.max(0, other.title - primary.title) + Math.max(0, other.footer - primary.footer);
  }
  const best = session.best;
  const preferQuality = best && (Boolean(quality.issue) === Boolean(best.issue)
    ? quality.score >= best.score : !quality.issue);
  if (!best || preferQuality) {
    if (session.best && (!session.second || complement(quality, session.best) >= complement(quality, session.second))) {
      session.alternateStill ||= document.createElement("canvas");
      [session.still, session.alternateStill] = [session.alternateStill, session.still];
      session.second = session.best;
    }
    colLiveKeepStill(session.still, video, crop);
    session.best = quality;
  } else if (!session.second || complement(session.best, quality) > complement(session.best, session.second)) {
    session.alternateStill ||= document.createElement("canvas");
    colLiveKeepStill(session.alternateStill, video, crop);
    session.second = quality;
  }
}
