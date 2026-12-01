"""Recover the original owner's notes without giving a collector or public reader another profile's copy."""
from unittest import mock

from decklab.lib import access
from decklab.lib.api import accessories, guard
from decklab.tests import test_roster_privacy as roster


class OriginalKitNotesTests(roster.RosterTestCase):
    def test_each_original_home_profile_gets_only_their_own_notes(self):
        self.store._original_kit_notes = {
            "user1": [{"id": "kit-1", "name": "Sleeves", "notes": "private notes\non two lines"}],
            "matt": [{"id": "kit-2", "name": "Box", "notes": "a different note"}],
        }
        for context in (roster.home, roster.tunnel):
            for who, other in (("user1", "matt"), ("matt", "user1")):
                with context(who):
                    self.assertEqual(accessories.original_notes(who), {"version": 1, "profile": who,
                                                                       "notes": self.store._original_kit_notes[who]})
                    self.assertApiError(403, lambda: accessories.original_notes(other))

    def test_public_kit_personal_profiles_and_scripts_cannot_read_old_home_notes(self):
        with mock.patch.object(guard, "public_owners", return_value={"home"}), \
                mock.patch.object(self.store, "original_kit_notes", side_effect=AssertionError("forbidden read")):
            for context in (roster.home(), roster.tunnel("user2"), access.using(None)):
                with context:
                    for who in (None, "user1", "user2"):
                        self.assertApiError(403, lambda: accessories.original_notes(who))
