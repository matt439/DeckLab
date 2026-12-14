"""Existing saved accessory #crop= URLs stay readable and preserved while editing omits the retired cropper."""
import unittest

from decklab.tests import test_accessory_upload_ui as upload_ui
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js isn't installed")
class AccessoryActiveCropTests(unittest.TestCase):
    run_js = upload_ui.AccessoryUploadInteractionTests.run_js

    def test_existing_saved_crop_renders_read_only_and_is_preserved_when_editing_fields(self):
        self.run_js(r"""
          const cropped = {...existing, image_url: '/accessory-img/old.png?v=old#crop=0.1,0.1,0.8,0.8'};
          const thumb = accessoryThumb(cropped, 72);
          assert(thumb.querySelector('.acc-crop'), 'Saved #crop= URLs keep read-only crop framing');
          const {sheet, ctx} = opened({row: existing});
          assert.equal(button(ctx.picture, /Crop|Change crop/), undefined);
          assert.equal(button(sheet.body, 'Find picture'), undefined);
          ctx.inputs.notes.value = 'Updated note';
          button(sheet.foot, 'Save').click(); await flush();
          const body = posts().at(-1).body;
          assert.equal(body.image, 'keep');
          assert.equal(body.row.crop, existing.crop);
          assert.equal(body.row.image_source, existing.image_source);
          assert.equal(body.row.notes, 'Updated note');
          assert(sheet.closed);
        """)

    def test_failed_replacement_upload_preserves_prior_picture_and_saved_crop(self):
        self.run_js(r"""
          const {sheet, ctx} = opened({row: existing});
          choose(ctx); readers.at(-1).fail(); await flush();
          assert.equal(ctx.pic.mode, 'keep');
          assert.equal(ctx.pic.crop, existing.crop);
          button(sheet.foot, 'Save').click(); await flush();
          const body = posts().at(-1).body;
          assert.equal(body.image, 'keep');
          assert.equal(body.row.crop, existing.crop);
          assert(sheet.closed);
        """)

    def test_removing_or_replacing_photo_clears_retired_crop_string(self):
        self.run_js(r"""
          const {sheet, ctx} = opened({row: existing});
          button(ctx.picture, 'Remove picture').click();
          button(sheet.foot, 'Save').click(); await flush();
          assert.equal(posts().at(-1).body.image, null);
          assert.equal(posts().at(-1).body.row.crop, '');
          const next = opened({row: existing});
          choose(next.ctx); readers.at(-1).finish(); await flush();
          button(next.sheet.foot, 'Save').click(); await flush();
          same(posts().at(-1).body.image, {upload: 'AQID'});
          assert.equal(posts().at(-1).body.row.crop, '');
        """)


if __name__ == "__main__":
    unittest.main()
