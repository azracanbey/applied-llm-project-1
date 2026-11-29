"""V18: cross-referenced passages reach the final view only when a student record was read."""
import json
from unittest import TestCase

from src.application.synthesis_views import synthesis_messages, without_cross_references

DIRECT = {'document': 'fixture.pdf', 'page': 7, 'citation': '[fixture.pdf, p. 7]', 'headings': ['6. Load'],
          'text': 'The normal maximum is 17 credits (Section 11).'}
CROSS = {'document': 'fixture.pdf', 'page': 12, 'citation': '[fixture.pdf, p. 12]', 'headings': ['11. Probation'],
         'text': 'On probation, no more than 14 credits.', 'via': 'cross_reference'}
SEARCH = {'passages': [DIRECT, CROSS]}


def conversation(*payloads):
    messages = [{'role': 'system', 'content': 'S'}, {'role': 'user', 'content': 'Q'}]
    messages += [{'role': 'tool', 'tool_call_id': str(i), 'content': json.dumps(p)} for i, p in enumerate(payloads)]
    return messages


class CrossReferenceViewTests(TestCase):
    def test_rule_question_without_record_drops_cross_referenced_passages(self):
        view = synthesis_messages(conversation(SEARCH), 1, 'What is the maximum load?', [SEARCH],
                                  [DIRECT, CROSS], [])
        text = json.dumps(view)
        self.assertIn('normal maximum is 17', text)
        self.assertNotIn('no more than 14', text)

    def test_personal_question_with_a_record_keeps_them(self):
        record = {'student': {'student_id': 'S-9001', 'program': 'F', 'earned_credits': 30, 'current_credits': 12,
                              'cumulative_gpa': 1.5, 'completed_courses': [], 'current_enrollment': [], 'holds': []}}
        view = synthesis_messages(conversation(record, SEARCH), 1, 'S-9001: can I add a 3-credit course?',
                                  [record, SEARCH], [DIRECT, CROSS], [])
        self.assertIn('no more than 14', json.dumps(view))

    def test_stored_messages_are_not_changed(self):
        messages = conversation(SEARCH)
        without_cross_references(messages, 1)
        self.assertIn('no more than 14', messages[-1]['content'])
