"""Deterministic citation formatting and number provenance over synthetic evidence."""
import json
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

import config
from src.application.assistant import Assistant
from src.application.evidence_citations import (attach_by_content, attach_evidence_citations, evidence_units, finalize_citations,
                                normalize_prose_citations, unsupported_numbers)
from test_assistant import Model, Tool, call, reply
from src.domain.tool_context import evidence_text, section_label


def passage(page, body, headings=('§9 Fixture rules',)):
    return {'document': 'fixture.pdf', 'page': page, 'citation': f'[fixture.pdf, p. {page}]',
            'headings': list(headings), 'text': f'Document: fixture.pdf\nSection: x\n\n{body}'}


RULES = [passage(3, 'A student may take at most 17 credits.'), passage(4, 'A load of 17 credits or more needs approval.')]
COMPUTED = [{'role': 'tool', 'content': 'Proposed load: 14 + 3 = 17 credits.\n'
                                         '17 credits is within the limit of 17 credits. [fixture.pdf, p. 3]'}]


class CitationFormattingTests(TestCase):
    def test_prose_citation_is_bracketed_only_for_returned_pages(self):
        available = {('fixture.pdf', 3)}
        self.assertEqual(normalize_prose_citations('See fixture.pdf, p. 3.', available), 'See [fixture.pdf, p. 3].')
        self.assertEqual(normalize_prose_citations('See page 3 of fixture.pdf.', available), 'See [fixture.pdf, p. 3].')
        self.assertEqual(normalize_prose_citations('See fixture.pdf (page 3).', available), 'See [fixture.pdf, p. 3].')
        self.assertEqual(normalize_prose_citations('See fixture.pdf, p. 30.', available), 'See fixture.pdf, p. 30.')

    def test_computed_finding_citation_is_preferred_over_an_equal_passage(self):
        answer, attached = attach_evidence_citations('Yes: 17 credits is within the limit.',
                                                     evidence_units(COMPUTED, RULES))
        self.assertTrue(answer.endswith('Sources: [fixture.pdf, p. 3]'))
        self.assertEqual([a['citation'] for a in attached], ['[fixture.pdf, p. 3]'])

    def test_greedy_cover_adds_a_second_page_only_for_an_uncovered_token(self):
        rules = [passage(3, 'The limit is 17 credits.'), passage(5, 'A GPA of 3.25 or higher is required.')]
        answer, attached = attach_evidence_citations('17 credits needs GPA 3.25.', evidence_units([], rules))
        self.assertEqual([a['citation'] for a in attached], ['[fixture.pdf, p. 3]', '[fixture.pdf, p. 5]'])
        self.assertIn('Sources: [fixture.pdf, p. 3]; [fixture.pdf, p. 5]', answer)

    def test_no_citation_for_not_found_answers_years_or_page_numbers(self):
        units = evidence_units([], [passage(2, 'Spring 2027 schedules are online.')])
        for text in ('The documents do not contain this fee.', 'Nothing is listed for Spring 2027 on page 2.'):
            self.assertEqual(attach_evidence_citations(text, units), (text, []))

    def test_not_found_answer_and_student_id_do_not_attract_a_citation(self):
        units = evidence_units([], [passage(4, 'Classes end on 30 April. Record S-1003 is a fixture.')])
        text = 'The release date is not specified; classes end on 30 April.'
        self.assertEqual(attach_evidence_citations(text, units), (text, []))
        self.assertEqual(attach_evidence_citations('S-1003 cannot register.', units), ('S-1003 cannot register.', []))
        rate = evidence_units([], [passage(5, 'A refund of 50% applies.')])
        self.assertEqual(attach_evidence_citations('Section A meets MWF 10:00-10:50.', rate),
                         ('Section A meets MWF 10:00-10:50.', []))

    def test_list_markers_and_spaced_course_codes_are_not_unsupported_numbers(self):
        messages = [{'role': 'tool', 'content': 'code: "ZZZ210"\nmeeting: TR 16:00-17:15'}]
        self.assertEqual(unsupported_numbers('1. ZZZ 210 meets TR 16:00-17:15.', messages), [])

    def test_existing_citation_is_left_unchanged(self):
        text = '17 credits [fixture.pdf, p. 4].'
        self.assertEqual(attach_evidence_citations(text, evidence_units(COMPUTED, RULES)), (text, []))

    def test_section_number_is_labelled_and_never_counts_as_evidence(self):
        self.assertEqual(section_label(['6. Credit load', '6.1 Status']), '§6 Credit load > §6.1 Status')
        view = [{'role': 'tool', 'content': evidence_text({'passages': [
            {'document': 'fixture.pdf', 'page': 7, 'headings': ['6. Credit load', '6.1 Status'],
             'text': 'A student with 12 or more credits is full-time.'}]})}]
        self.assertIn('[fixture.pdf, p. 7] §6 Credit load > §6.1 Status', view[0]['content'])
        self.assertEqual(unsupported_numbers('Full-time from 12 credits; threshold 6.1.', view), ['6.1'])

    def test_numbers_from_the_question_records_and_computations_are_supported(self):
        messages = [{'role': 'user', 'content': 'Can I add a 3-credit course?'}, *COMPUTED]
        self.assertEqual(unsupported_numbers('14 + 3 = 17 credits [fixture.pdf, p. 3].', messages), [])

    def test_finalize_reports_changes_and_diagnostics(self):
        answer, changes, notes = finalize_citations('17 credits, maybe 99.', COMPUTED, RULES)
        self.assertIn('Sources: [fixture.pdf, p. 3]', answer)
        self.assertEqual(changes[0]['method'], 'shared_specific_tokens')
        self.assertEqual(notes, ['Answer numbers absent from evidence bodies: 99'])


class AssistantCitationTests(IsolatedAsyncioTestCase):
    async def run_once(self):
        tools = [Tool('search_regulations', json.dumps({'passages': RULES}))]
        model = Model([reply(calls=[call(tools[0].name, query='fixture limit')]), reply('The limit is 17 credits.')])
        return await Assistant(model, tools).answer('What is the fixture credit limit?')

    @patch.object(config, 'ADVISING_MODE', 'transition')
    async def test_transition_answer_gets_citations_and_trace_keeps_raw_reply(self):
        result = await self.run_once()
        self.assertEqual(result.answer, 'The limit is 17 credits.\n\nSources: [fixture.pdf, p. 3]')
        self.assertEqual(result.trace[-1]['content'], 'The limit is 17 credits.')
        self.assertEqual(result.citation_resolutions[0]['matched_tokens'], ['17'])

    @patch.object(config, 'ADVISING_MODE', 'baseline')  # Verifies the baseline reply is not rewritten.
    async def test_baseline_answer_is_unchanged(self):
        result = await self.run_once()
        self.assertEqual(result.answer, 'The limit is 17 credits.')
        self.assertEqual(result.citation_resolutions, [])


class ContentFallbackTests(TestCase):
    RULES = [passage(4, 'A course may be repeated only if the most recent grade is below C.', ('§9 Repeating courses',)),
             passage(6, 'A student must complete prerequisite courses with a grade of C or better.', ('§8 Prerequisites',)),
             passage(8, 'Audited courses earn no credit and receive no grade.', ('§4 Audit',))]

    def test_wordy_answer_without_numbers_cites_the_sharing_passage(self):
        answer, attached = attach_by_content('You may repeat a course only when your most recent grade is below C.', self.RULES)
        self.assertTrue(answer.endswith('Sources: [fixture.pdf, p. 4]'))
        self.assertEqual(attached[0]['method'], 'shared_content_words')

    def test_each_sentence_can_add_its_own_passage(self):
        text = 'Prerequisite courses need a grade of C or better. Audited courses earn no credit and no grade.'
        _, attached = attach_by_content(text, self.RULES)
        self.assertEqual([a['citation'] for a in attached], ['[fixture.pdf, p. 6]', '[fixture.pdf, p. 8]'])

    def test_heading_match_breaks_a_tie(self):
        rules = [passage(2, 'Grades are final after review.', ('§1 General',)),
                 passage(3, 'Grades are final after review.', ('§5 Grades',))]
        _, attached = attach_by_content('Grades are final after the review period ends.', rules)
        self.assertEqual(attached[0]['citation'], '[fixture.pdf, p. 3]')

    def test_not_found_cited_or_unrelated_answers_get_nothing(self):
        for text in ('The documents do not contain the parking fee.', 'Repeat below C [fixture.pdf, p. 4].',
                     'Please share your student id so I can help.'):
            self.assertEqual(attach_by_content(text, self.RULES), (text, []))
