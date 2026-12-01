"""Historical ownership changes cannot transfer collection kit through Undo."""
import unittest

from decklab.tests import test_activity_accessory_undo_ui as accessories
from decklab.tests.test_workspace_ui import NODE


@unittest.skipUnless(NODE, "Node.js is not installed")
class AccessoryOwnerUndoUiTests(unittest.TestCase):
    def test_legacy_owner_transfer_has_no_confirmation_or_save(self):
        accessories.AccessoryUndoUiTests.run_js(self, r'''
          const p=accPreview();
          p.action='accessory_owner_update';
          p.owner_confirmation_required=true;
          p.current.quantity=p.restored.quantity='2';
          p.restored.owner='shared';
          p.fields.push({field:'owner',before:p.current.owner,after:p.restored.owner});
          const {sheet}=await openAcc(p);
          assert(!save(sheet));assert.equal(sheet.body.querySelector('input[type=checkbox]'),null);
          assert(!sheet.body.textContent.includes('Original fixture box'));
        ''')
