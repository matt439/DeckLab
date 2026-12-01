'use strict';
const assert = require('node:assert/strict');

// Render-only reviews retain their own disposable checklist without sending a write.
async function adaptChecklist(page, onSave = () => {}) {
  let current = {space: 'home', revision: 0, checklist: null};
  await page.route(/\/api\/assembly\/checklist(?:\?|$)/, async route => {
    if (route.request().method() === 'POST') {
      const body = route.request().postDataJSON();
      assert.equal(body.expect, current.revision);
      onSave(body.checklist);
      current = {...current, revision: current.revision + 1, checklist: body.checklist};
    } else assert.equal(route.request().method(), 'GET');
    await route.fulfill({json: current});
  });
}

module.exports = {adaptChecklist};
