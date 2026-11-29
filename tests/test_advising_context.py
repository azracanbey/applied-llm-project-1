import unittest

from src.domain.advising_context import load_comparison, schedule_conflicts


class AdvisingContextTests(unittest.TestCase):
    def test_timetable_compares_both_days_and_intervals(self):
        section = dict(days='TR', start='10:00', end='11:30')
        def meeting(value):
            return {'meeting': value}
        clash = meeting('MWR 10:45-12:00')
        self.assertEqual(schedule_conflicts(section, [
            clash, meeting('MWF 10:00-11:00'), meeting('T 08:30-10:00'),
            meeting('TR 11:30-12:00'), meeting('TBA')]), ([clash], False))
        self.assertEqual(schedule_conflicts(section, []), ([], True))
        self.assertEqual(schedule_conflicts(section, None), ([], False))

    def test_projected_credits_use_returned_limits_only(self):
        record = dict(current_term='Spring 2030', current_credits=13, cumulative_gpa=3.75)
        passage = dict(text='The maximum normal credit load here is 17 credits.', citation='[rules.pdf, p. 2]')
        notes = load_comparison('Can I add another 4-credit class?', record, {}, [passage])
        self.assertIn('17 credits is within the normal limit of 17 credits. [rules.pdf, p. 2]', notes)
        without_rule = load_comparison('May I add a class?', record, {'credits':6}, [])
        self.assertEqual(without_rule, ['Proposed load: 13 + 6 = 19 credits.'])


class CrossReferenceTests(unittest.TestCase):
    def test_section_reference_in_a_returned_passage_adds_that_section(self):
        from langchain_core.documents import Document
        from src.domain.advising_context import referenced_sections
        hit = Document(page_content='Students on probation have a lower maximum (Section 11).',
                       metadata={'document': 'fixture.pdf', 'page': 7, 'headings': ['6. Credit load']})
        target = Document(page_content='Probation maximum is lower.',
                          metadata={'document': 'fixture.pdf', 'page': 12, 'headings': ['11. Academic probation']})
        other = Document(page_content='Unrelated.', metadata={'document': 'other.pdf', 'page': 2, 'headings': ['11. Other']})
        self.assertEqual(referenced_sections([hit], [hit, target, other]), [target])
        self.assertEqual(referenced_sections([target], [hit, target, other]), [])

    def test_section_already_in_the_results_is_not_added_again(self):
        from langchain_core.documents import Document
        from src.domain.advising_context import referenced_sections
        hit = Document(page_content='An overload needs approval (Section 7).',
                       metadata={'document': 'fixture.pdf', 'page': 7, 'headings': ['6. Credit load']})
        present = Document(page_content='Eligibility for overload.', metadata={'document': 'fixture.pdf', 'page': 8,
                                                                               'headings': ['7. Credit overload', '7.1 Eligibility']})
        more = Document(page_content='Procedure.', metadata={'document': 'fixture.pdf', 'page': 8,
                                                              'headings': ['7. Credit overload', '7.2 Procedure']})
        self.assertEqual(referenced_sections([hit, present], [hit, present, more]), [])
