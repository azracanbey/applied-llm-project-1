"""V14 premise checks over a synthetic record."""
from unittest import TestCase

from src.domain.premise_checks import premise_checks

STUDENT = {'student_id': 'S-9001', 'cumulative_gpa': 2.6, 'earned_credits': 40, 'current_credits': 12, 'holds': [],
           'completed_courses': [{'course': 'ZZZ200', 'title': 'Fixture Methods', 'grade': 'B', 'term': 'Fall 2026'}],
           'current_enrollment': [{'course': 'ZZZ300'}]}
RULE = [{'document': 'fixture.pdf', 'page': 3, 'citation': '[fixture.pdf, p. 3]',
         'text': 'A student whose cumulative GPA falls below 2.00 is placed on academic probation.'}]


class PremiseTests(TestCase):
    def test_probation_claim_is_checked_against_gpa_and_rule(self):
        lines = premise_checks("Since I'm on probation, can I add a course?", STUDENT, RULE)
        self.assertIn('not on probation', lines[0])
        self.assertIn('[fixture.pdf, p. 3]', lines[0])

    def test_course_claims_against_completed_and_current_courses(self):
        self.assertIn('ZZZ200 completed with B', premise_checks('I still need to take Fixture Methods. Which section?', STUDENT, [])[0])
        self.assertIn('current enrollment', premise_checks("I've completed ZZZ300, can I move on?", STUDENT, [])[0])

    def test_credit_gpa_and_hold_claims(self):
        self.assertIn('40 earned credits', premise_checks("I've earned 60 credits, am I a junior?", STUDENT, [])[0])
        self.assertIn('GPA 2.6', premise_checks('My GPA is 3.40, can I overload?', STUDENT, [])[0])
        held = dict(STUDENT, holds=[{'type': 'financial'}])
        self.assertIn('financial hold', premise_checks("I don't have any holds, right?", held, [])[0])

    def test_no_claim_or_no_record_gives_nothing(self):
        self.assertEqual(premise_checks('Can I add ZZZ810?', STUDENT, RULE), [])
        self.assertEqual(premise_checks("I'm on probation, right?", None, RULE), [])


class ContradictionTests(TestCase):
    def test_only_contradicted_claims_become_no_lines(self):
        from src.domain.premise_checks import premise_contradictions
        lines = premise_contradictions("Since I'm on probation, can I add a course?", STUDENT, RULE)
        self.assertTrue(lines[0].startswith('No. The question assumes probation'))
        on_probation = dict(STUDENT, cumulative_gpa=1.5)
        self.assertEqual(premise_contradictions("Since I'm on probation, can I add a course?", on_probation, RULE), [])
