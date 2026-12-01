'use strict';
// Readability of a paired test result on a disposable deck.
const assert = require('node:assert/strict');
const path = require('node:path');
const {run} = require('./common.js');

async function capture(review, page, result, name, target, items) {
  await target.evaluate(node => window.scrollTo(0, scrollY + node.getBoundingClientRect().top - 80));
  const metrics = await items.evaluateAll(nodes => {
    const boxes = nodes.map(node => node.getBoundingClientRect());
    const width = document.documentElement.clientWidth;
    const tabbar = document.querySelector('.tabbar')?.getBoundingClientRect();
    const visibleBottom = tabbar?.height ? Math.min(innerHeight, tabbar.top) : innerHeight;
    const overflow = nodes.flatMap(node => [node, ...node.querySelectorAll('*')])
      .filter(node => node.checkVisibility() && !node.closest('.sr-only') && node.getBoundingClientRect().width)
      .filter(node => node.getBoundingClientRect().left < -1 || node.getBoundingClientRect().right > width + 1)
      .map(node => node.className || node.tagName);
    return {width, documentWidth: document.documentElement.scrollWidth, overflow,
      height: Math.round(boxes[0].height), completeInView: boxes.filter(box => box.top >= 0 && box.bottom <= visibleBottom).length,
      text: nodes[0].innerText, rootFont: getComputedStyle(document.documentElement).fontSize};
  });
  const {width, theme, large} = result.spec;
  metrics.snapshot = await items.first().ariaSnapshot();
  metrics.screenshot = `${name}-${width}-${theme}${large ? '-root200' : ''}.png`;
  await page.screenshot({path: path.join(review.out, metrics.screenshot), animations: 'disabled'});
  result[name] = metrics;
  assert.equal(metrics.width, width);
  assert(metrics.documentWidth <= width + 1, name + ' document overflow');
  assert.deepEqual(metrics.overflow, [], name + ' content outside the viewport');
}

async function navigate(review, page, result, route) {
  await page.goto(review.pageUrl(route, result.spec.theme), {waitUntil: 'domcontentloaded'});
  await page.evaluate(async large => {
    if (large) document.documentElement.style.fontSize = '200%';
    await document.fonts.ready;
  }, result.spec.large);
}

// Composite each ancestor background behind the text; an ink token alone does not establish contrast.
async function textStyle(locator) {
  return locator.first().evaluate(node => {
    const rgb = style => style.match(/[.\d]+/g).map(Number);
    const over = (fg, bg) => bg.map((value, i) => (fg[3] ?? 1) * fg[i] + (1 - (fg[3] ?? 1)) * value);
    const luminance = color => color.reduce((sum, v, i) => sum + [0.2126, 0.7152, 0.0722][i]
      * (v <= 10.31475 ? v / 3294.6 : ((v / 255 + 0.055) / 1.055) ** 2.4), 0);
    const ancestors = [];
    for (let el = node; el; el = el.parentElement) ancestors.unshift(el);
    const surface = ancestors.reduce((bg, el) => over(rgb(getComputedStyle(el).backgroundColor), bg), [255, 255, 255]);
    const style = getComputedStyle(node);
    const background = luminance(surface), foreground = luminance(over(rgb(style.color), surface));
    return {size: parseFloat(style.fontSize),
      contrast: (Math.max(background, foreground) + 0.05) / (Math.min(background, foreground) + 0.05)};
  });
}

async function simulations(review, page, result) {
  await navigate(review, page, result, review.config.ready.routes.home_variant);
  const verdict = page.locator('.vt-verdict');
  await verdict.waitFor();
  await capture(review, page, result, 'paired', verdict, verdict);
  result.paired.verdict = await textStyle(verdict.locator('h2'));
  result.paired.how = await textStyle(verdict.locator('summary'));
  const how = verdict.locator('.vt-how');
  await how.locator('summary').focus();
  await page.keyboard.press('Enter');
  assert.match(await how.innerText(), /200 games a deck/);
}

function verifyHierarchy({paired}) {
  for (const part of [paired.verdict, paired.how]) {
    assert(part.contrast >= 4.5, 'Contrast below 4.5:1: ' + JSON.stringify(part));
  }
  assert.match(paired.text, /against the sampled popular decks/);
  assert.match(paired.text, /\+3\.0 points of win rate \(\+1\.0 to \+5\.0\)/);
}

run('hierarchy-simulation', async review => {
  review.report.results = [];
  const layouts = [{width: 393, height: 852, coarse: true}, {width: 1440, height: 900, coarse: false}];
  if (!review.options.smoke) layouts.push({width: 820, height: 1180, coarse: true}, {width: 320, height: 700, coarse: true, large: true});
  for (const theme of ['light', 'dark']) for (const layout of layouts) {
    const spec = {...layout, theme}, result = {spec, status: 'failed', page_errors: [], http_errors: []};
    review.select('matt');
    const context = await review.context(spec);
    try {
      const page = await context.newPage();
      review.observe(page, result.page_errors, result.http_errors);
      page.setDefaultTimeout(5000);
      await simulations(review, page, result);
      verifyHierarchy(result);
      assert.deepEqual(result.page_errors, []);
      assert(!result.http_errors.some(error => error.category === 'unexpected_http_error'));
      result.status = 'captured';
    } catch (error) {
      result.error = review.safeText(error.message);
      throw error;
    } finally {
      await context.close();
      review.report.results.push(result);
      review.save();
    }
  }
});
