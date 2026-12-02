"""Focus and image navigation in the shared large-card viewer."""
import json
import subprocess
import unittest

from decklab.tests.test_workspace_ui import NODE, RUNNER, WEB


SETUP = r"""
  state.profile = {id:'matt', space:'home'};
  state.may = {see_inventory:['home']};
  api = async () => ({basic:true, checked:true, rulings:[]});
  reducedMotion = () => true;
  const front = {...alpha, img:'/img/fdn/227/normal', oracle_text:'First card text'};
  const back = {...beta, img:'/img/fdn/228/normal', oracle_text:'Second card text'};
  const transforming = {...front, name:'Alpha // Beta', faces:[front, back]};
  function show(items = [front, back], index = 0) {
    openCardViewer(items, index);
    viewerDom.dialog.open = true;
    return viewerDom;
  }
  function key(target, value) {
    return viewerDom.dialog.fire('keydown', {target, key:value});
  }
"""


@unittest.skipUnless(NODE, "Node.js isn't installed")
class CardViewerNavigationUiTests(unittest.TestCase):
    def run_js(self, code):
        result = subprocess.run([NODE, str(RUNNER)], input=json.dumps([str(WEB), SETUP + code, True]),
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_navigation_hands_focus_to_the_newly_enabled_control_at_each_end(self):
        self.run_js(r"""
          const d = show();
          d.next.focus();
          d.next.click();
          assert.equal(viewerState.index, 1);
          assert(document.activeElement === d.prev, 'focus should move to Previous at the end');
          d.prev.click();
          assert.equal(viewerState.index, 0);
          assert(document.activeElement === d.next, 'focus should move to Next at the start');
        """)

    def test_reading_regions_keep_home_and_end_and_survive_card_navigation(self):
        self.run_js(r"""
          const d = show([transforming, back]);
          d.textBtn.click();
          const summary = d.text.querySelector('.viewer-link-fold').querySelector('summary');
          summary.focus();
          assert(!key(summary, 'End').defaultPrevented, 'End should scroll Rules');
          assert.equal(viewerState.index, 0);
          assert(key(summary, 'ArrowRight').defaultPrevented);
          assert.equal(viewerState.index, 1);
          assert(document.activeElement === d.text);
          assert.equal(d.use.getAttribute('tabindex'), '0');
          d.use.focus();
          assert(!key(d.use, 'Home').defaultPrevented, 'Home should scroll the deck-use line');
          d.close.focus();
          assert(key(d.close, 'Home').defaultPrevented);
          assert.equal(viewerState.index, 0);
          d.flip.focus();
          key(d.flip, 'ArrowRight');
          assert(d.flip.hidden);
          assert(document.activeElement === d.close);
          show([back]);
          assert(!key(d.close, 'End').defaultPrevented);
        """)

    def test_flip_keeps_open_details_scroll_and_current_focus(self):
        self.run_js(r"""
          const d = show([transforming]);
          const details = d.text.querySelector('.viewer-link-fold');
          details.open = true;
          d.text.scrollTop = 175;
          d.flip.focus();
          d.flip.click();
          assert.equal(viewerState.face, 1);
          assert(details.isConnected);
          assert(details.open);
          assert.equal(d.text.scrollTop, 175);
          assert(document.activeElement === d.flip);
          assert(d.text.querySelector('.is-shown').textContent.includes(back.name));
          assert.equal(d.slides[1].querySelector('img').src, back.img);
        """)

    def test_failed_prefetch_has_no_retry_control_and_current_retry_keeps_focus(self):
        self.run_js(r"""
          const d = show();
          d.slides[2].querySelector('img').onerror();
          assert(!d.slides[2].querySelector('button'), 'a failed neighboring image must not add a hidden tab stop');
          const slide = d.slides[1], img = slide.querySelector('img'), retry = slide.querySelector('button');
          img.onerror();
          retry.focus();
          retry.onclick();
          assert(!retry.hidden && retry.getAttribute('aria-disabled') === 'true');
          assert(document.activeElement === retry);
          const inProgress = img.viewerRequest;
          retry.onclick();
          assert(img.viewerRequest === inProgress);
          img.onerror();
          assert(retry.getAttribute('aria-disabled') !== 'true');
          retry.onclick();
          img.onload();
          assert(retry.hidden);
          assert(document.activeElement === d.close);
        """)

    def test_expired_transition_does_not_reset_the_reopened_viewer_track(self):
        self.run_js(r"""
          const callbacks = [];
          setTimeout = fn => callbacks.push(fn);
          reducedMotion = () => false;
          const d = show();
          stepViewer(1);
          d.dialog.open = false;
          d.dialog.removeAttribute('open');
          viewerClosed();
          show();
          stepViewer(1);
          assert(d.track.classList.contains('is-settling'));
          callbacks.shift()();
          assert(d.track.classList.contains('is-settling'));
          assert.equal(d.track.style.transform, 'translateX(-100%)');
          callbacks.shift()();
          assert.equal(viewerState.index, 1);
        """)
