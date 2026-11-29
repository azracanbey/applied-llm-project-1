"""Regressions for non-blocking checks and clean conversational memory."""
import json
import unittest
from src.domain.answer_validation import citation_issues, resolve_section_citations
from src.application.assistant import Assistant
from src.domain.schemas import Source
from test_assistant import Model, Tool, reply, call


class CitationTests(unittest.TestCase):
    def test_missing_and_invented_provenance_are_flagged(self):
        sources = [Source(document='fictional-policy.pdf', page=3)]
        self.assertTrue(citation_issues('A regulation applies.', sources, True))
        self.assertTrue(citation_issues('[fictional-policy.pdf, p. 30]', sources, True))
        self.assertEqual(citation_issues('[fictional-policy.pdf, p. 3]', sources, True), [])

    def test_natural_language_page_and_filename_are_valid_citations(self):
        sources = [Source(document='synthetic.pdf', page=9)]
        for text in ['page 9 of the synthetic.pdf', 'synthetic.pdf (page 9)', 'synthetic.pdf, p. 9']:
            self.assertEqual(citation_issues(text, sources, True), [], text)

    def test_wrong_page_in_natural_language_is_still_flagged(self):
        sources = [Source(document='synthetic.pdf', page=9)]
        self.assertTrue(citation_issues('page 99 of synthetic.pdf', sources, True))

    def test_uncertainty_does_not_force_irrelevant_citations(self):
        self.assertEqual(citation_issues('No relevant evidence found.', [], False), [])


class CitationResolutionTests(unittest.TestCase):
    def test_exact_section_title_resolves_from_returned_metadata(self):
        passages = [{'document': 'synthetic.pdf', 'page': 9, 'headings': ['12. A fictional policy']}]
        answer, changes = resolve_section_citations('A claim (Section 12. A fictional policy).', passages)
        self.assertIn('[synthetic.pdf, p. 9]', answer)
        self.assertEqual(len(changes), 1)

    def test_ambiguous_section_cannot_be_resolved(self):
        passages = [{'document': 'synthetic.pdf', 'page': page, 'headings': ['12. Policy']} for page in (8, 9)]
        raw = 'A claim (Section 12. Policy)'
        self.assertEqual(resolve_section_citations(raw, passages), (raw, []))

    def test_bare_or_invented_section_does_not_add_a_citation(self):
        passages = [{'document': 'synthetic.pdf', 'page': 9, 'headings': ['12. Policy']}]
        for raw in ['A claim (Section 12)', 'A claim (Section 12. Invented)']:
            self.assertEqual(resolve_section_citations(raw, passages), (raw, []))

    def test_duplicate_results_have_one_location(self):
        passage = {'document': 'synthetic.pdf', 'page': 9, 'headings': ['12. Policy']}
        answer, changes = resolve_section_citations('A claim (Section 12. Policy)', [passage, passage])
        self.assertEqual(len(changes), 1)
        self.assertEqual(answer.count('[synthetic.pdf, p. 9]'), 1)

    def test_existing_citation_is_preserved_for_diagnostics(self):
        passages = [{'document': 'synthetic.pdf', 'page': 9, 'headings': ['12. Policy']}]
        original = '(Section 12. Policy) [invented.pdf, p. 4]'
        self.assertEqual(resolve_section_citations(original, passages), (original, []))


class DialogueTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_citation_does_not_restart_search_loop(self):
        tool = Tool('search_regulations', json.dumps({'passages': [
            {'document': 'fictional.pdf', 'page': 3, 'text': 'Synthetic evidence'}]}))
        model = Model([reply(calls=[call(tool.name, query='topic A')]), reply('A factual draft')])
        result = await Assistant(model, [tool]).answer('A synthetic question')
        self.assertFalse(result.stopped)
        self.assertEqual(result.answer, 'A factual draft')
        self.assertEqual(result.model_calls, 2)
        self.assertEqual(len(tool.calls), 1)
        self.assertTrue(result.diagnostics)

    async def test_old_tools_and_drafts_do_not_contaminate_next_turn(self):
        tool = Tool('search_regulations', '{"passages":[]}')
        model = Model([reply('Internal planning', calls=[call(tool.name, query='topic A')]),
                       reply('Final A'), reply('Final B')])
        assistant = Assistant(model, [tool])
        history = []
        first = await assistant.answer('Question A', history)
        await assistant.answer('Question B', history)
        second_context = model.seen[-1]
        self.assertEqual([m['role'] for m in second_context], ['system', 'user', 'assistant', 'user'])
        self.assertEqual(second_context[-1]['content'], 'Question B')
        self.assertNotIn('Internal planning', str(second_context))
        self.assertNotIn('topic A', str(second_context))
        self.assertIn('Final A', str(second_context))
        self.assertIn('topic A', str(first.trace))

    async def test_blank_argument_is_blocked_before_mcp_invocation(self):
        tool = Tool('get_course_sections', '{}')
        model = Model([reply(calls=[call(tool.name, course_code='  ')]), reply('Which course?')])
        progress = []
        result = await Assistant(model, [tool], lambda *args: progress.append(args)).answer('Synthetic ambiguous follow-up')
        self.assertFalse(result.stopped)
        self.assertEqual(tool.calls, [])
        self.assertEqual(progress, [])
        self.assertEqual(result.tools_used, [])
        self.assertIn('Blank tool arguments', model.seen[1][-1]['content'])
        self.assertTrue(result.diagnostics)

    async def test_missing_citation_is_diagnosed_without_rewriting_the_reply(self):
        tool = Tool('search_regulations', json.dumps({'passages': [
            {'document': 'synthetic.pdf', 'page': 9, 'headings': ['12. Policy'], 'text': 'Synthetic text'}]}))
        raw = 'A claim (Section 12. Policy).'
        model = Model([reply(calls=[call(tool.name, query='synthetic policy')]), reply(raw)])
        history = []
        result = await Assistant(model, [tool]).answer('Synthetic question', history)
        self.assertEqual(result.model_calls, 2)
        self.assertEqual(result.answer, raw)
        self.assertEqual(result.trace[-1]['content'], raw)
        self.assertEqual(history[-1]['content'], raw)
        self.assertTrue(result.diagnostics)

    async def test_null_and_missing_course_are_clarified_before_mcp(self):
        for args in ({'course_code': None}, {}):
            with self.subTest(args=args):
                tool = Tool('get_course_sections', '{}')
                model = Model([reply(calls=[call(tool.name, **args)]), reply('Which course?')])
                result = await Assistant(model, [tool]).answer('What about its sections?')
                self.assertEqual(tool.calls, [])
                self.assertFalse(result.stopped)
                self.assertEqual(result.answer, 'Which course?')

    async def test_guessed_identity_is_blocked_before_record_lookup(self):
        tool = Tool('get_student_record', '{}')
        model = Model([reply(calls=[call(tool.name, student_id='TEST-9')]), reply('What is your student id?')])
        result = await Assistant(model, [tool]).answer('Can I register?')
        self.assertFalse(result.stopped)
        self.assertEqual(tool.calls, [])
        self.assertEqual(result.tools_used, [])
        self.assertIn('has not supplied', model.seen[1][-1]['content'])

    async def test_user_identity_in_previous_turn_is_still_available(self):
        tool = Tool('get_student_record', '{"student": {"student_id":"TEST-9"}}')
        model = Model([reply(calls=[call(tool.name, student_id='TEST-9')]), reply('Record inspected')])
        history = [{'role': 'user', 'content': 'My id is TEST-9.'},
                   {'role': 'assistant', 'content': 'What would you like to check?'}]
        result = await Assistant(model, [tool]).answer('Can you check my record?', history)
        self.assertFalse(result.stopped)
        self.assertEqual(len(tool.calls), 1)

    async def test_simple_clarification_finishes_in_one_call(self):
        model = Model([reply('Which student id and course should I check?')])
        result = await Assistant(model, []).answer('Synthetic ambiguous request')
        self.assertFalse(result.stopped)
        self.assertEqual(result.model_calls, 1)
        self.assertEqual(result.tools_used, [])


if __name__ == '__main__':
    unittest.main()
