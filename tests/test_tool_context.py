"""Evidence rendering used by the transition view, over synthetic records."""
from unittest import TestCase

from src.domain.tool_context import evidence_text


class ToolContextTests(TestCase):
    def test_error_and_missing_capacity_do_not_create_a_decision(self):
        self.assertIn('No record', evidence_text({'error': 'No record'}))
        self.assertNotIn('free_waitlist_places', evidence_text({'course': {'sections': [{'waitlisted': 1}]}}))

    def test_schedule_view_adds_free_waitlist_places(self):
        view = evidence_text({'course': {'code': 'ZZZ901', 'sections': [
            {'section': 'X', 'waitlisted': 4, 'waitlist_capacity': 4},
            {'section': 'Y', 'waitlisted': 1, 'waitlist_capacity': 4}]}})
        self.assertIn('section,waitlisted,waitlist_capacity,free_waitlist_places', view)
        self.assertIn('X,4,4,0\nY,1,4,3', view)
