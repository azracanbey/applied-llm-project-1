"""V22: course titles resolve to the unique course (synthetic schedule)."""
import json
from unittest import TestCase
from unittest.mock import patch

from src.infrastructure import mcp_server

COURSES = {'as_of': '2027-01-11', 'term': 'Spring 2027', 'courses': [
    {'code': 'ZZZ410', 'title': 'Fixture Systems', 'sections': [{'section': 'A'}]},
    {'code': 'ZZZ420', 'title': 'Fixture Systems Lab', 'sections': [{'section': 'A'}]},
    {'code': 'ZZZ101', 'title': 'Intro Fixtures', 'sections': [{'section': 'A'}, {'section': 'B'}]}]}


class CourseTitleTests(TestCase):
    def setUp(self):
        patcher = patch.object(mcp_server, 'courses', COURSES)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_exact_title_any_case_resolves_to_the_course(self):
        self.assertEqual(json.loads(mcp_server.get_course_sections('fixture systems'))['course']['code'], 'ZZZ410')
        self.assertEqual(json.loads(mcp_server.get_course_sections('Intro Fixtures section B'))['course']['code'], 'ZZZ101')

    def test_codes_still_work_and_partial_titles_only_list_candidates(self):
        self.assertEqual(json.loads(mcp_server.get_course_sections('ZZZ 420'))['course']['code'], 'ZZZ420')
        error = json.loads(mcp_server.get_course_sections('Systems'))['error']
        self.assertIn('ZZZ410, ZZZ420', error)
        self.assertNotIn('course', json.loads(mcp_server.get_course_sections('Systems')))
        self.assertNotIn('Courses with', json.loads(mcp_server.get_course_sections('Unknown Thing'))['error'])
