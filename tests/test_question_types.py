"""Deterministic question-type classifier on synthetic wording (no practice questions)."""
from unittest import TestCase

from src.domain.question_types import CATEGORIES, classify, required_tools


class QuestionTypeTests(TestCase):
    def test_categories_are_exactly_the_five_labels(self):
        self.assertEqual(CATEGORIES, ('rule', 'course', 'student', 'combined', 'not_in_data'))

    def test_surface_features_choose_the_category(self):
        cases = {
            'What is the deadline to withdraw from a class?': ('rule', False),
            'Which ZZZ810 section still has open seats?': ('course', False),
            'S-9001 here. What is my GPA?': ('student', False),
            'S-9001 here. Am I allowed to take ZZZ810?': ('combined', False),
            'How much is the laboratory fee for ZZZ810?': ('not_in_data', False),
            'Do I have any holds on my record?': ('student', True),
            'Can I take ZZZ810 this spring?': ('combined', True),
            'Can I still join the waitlist for ZZZ810?': ('course', False),
        }
        for question, expected in cases.items():
            self.assertEqual(classify(question), expected, question)

    def test_required_tools_follow_the_category_and_a_missing_id_needs_none(self):
        self.assertEqual(required_tools('What is the deadline to withdraw?'), ['search_regulations'])
        self.assertEqual(required_tools('S-9001 here. Am I allowed to take ZZZ810?'),
                         ['get_student_record', 'search_regulations', 'get_course_sections'])
        self.assertEqual(required_tools('Can I take ZZZ810 this spring?'), [])

    def test_possessive_alone_does_not_flag_a_rule_question(self):
        for question in ('What is the last day to drop without a W on my transcript?',
                         'I am thinking of changing my program. When is the deadline?'):
            self.assertFalse(classify(question)[1], question)
        self.assertTrue(classify('Am I on academic probation right now?')[1])
