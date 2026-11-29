"""Transition-mode contracts over synthetic, MCP-shaped fixtures; no practice questions or real thresholds.

Not covered here: reuse of a repeated identical tool request. The assistant keeps no tool cache,
so an identical request is a second MCP call.
"""
import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import config
from src.application.assistant import Assistant
from test_assistant import Model, Tool, call, reply

STUDENT_ID = 'S-9001'
COURSE = 'ZZZ810'


def student_record(earned_credits=70, completed=()):
    return {'student_id': STUDENT_ID, 'name': 'Synthetic Person', 'program': 'Synthetic Studies',
            'completed_courses': list(completed), 'current_term': 'Spring 2027',
            'current_enrollment': [{'course': 'ZZZ100', 'section': 'A', 'title': 'Fixture', 'credits': 3,
                                    'meeting': 'TR 13:00-14:15'}],
            'current_credits': 3, 'earned_credits': earned_credits, 'cumulative_gpa': 3.0, 'holds': []}


def course_sections():
    return {'code': COURSE, 'title': 'Fixture course', 'credits': 3, 'sections': [
        {'section': 'A', 'days': 'MWF', 'start': '09:00', 'end': '09:50', 'room': 'R1', 'instructor': 'X',
         'capacity': 20, 'enrolled': 12, 'free_seats': 8, 'waitlisted': 0, 'waitlist_capacity': 5}]}


def rule_passage(text):
    return {'document': 'fixture.pdf', 'page': 4, 'citation': '[fixture.pdf, p. 4]',
            'headings': ['Fixture department', f'{COURSE} Fixture course'], 'text': text}


GRADE_TABLE = {'document': 'fixture-grades.pdf', 'page': 2, 'citation': '[fixture-grades.pdf, p. 2]',
               'headings': ['Fixture grades'],
               'text': '| Grade | Grade points |\n|---|---|\n| A | 4.0 |\n| B | 3.0 |\n| C | 2.0 |\n| D | 1.0 |'}


def mcp_tools(student, rule_text, *extra_passages):
    passages = [rule_passage(rule_text), *extra_passages]
    return [Tool('get_student_record', json.dumps({'student': student})),
            Tool('get_course_sections', json.dumps({'course': course_sections()})),
            Tool('search_regulations', json.dumps({'passages': passages}))]


def final_input(model):
    return json.dumps(model.seen[-1], ensure_ascii=False)


@patch.object(config, 'ADVISING_MODE', 'transition')
class TransitionModeTests(IsolatedAsyncioTestCase):
    async def test_personal_eligibility_collects_record_sections_and_rules_before_answering(self):
        tools = mcp_tools(student_record(), 'Prerequisites: none.')
        student, sections, rules = tools
        model = Model([reply(calls=[call(student.name, student_id=STUDENT_ID)]),
                       reply(calls=[call(sections.name, id='b', course_code=COURSE)]),
                       reply(calls=[call(rules.name, id='c', query=f'{COURSE} prerequisites')]),
                       reply('Final synthetic answer')])
        result = await Assistant(model, tools).answer(f'{STUDENT_ID} here. May I enroll in {COURSE}?')
        cues = [s for s in result.stage_trace if s['stage'] == 'client_tool_continuation']
        self.assertEqual(set(cues[0]['offered_tools']), {sections.name, rules.name})
        self.assertEqual(result.tools_used, [student.name, sections.name, rules.name])
        self.assertEqual([len(t.calls) for t in tools], [1, 1, 1])
        self.assertEqual(result.model_calls, 4)
        self.assertIsNone(result.error)
        self.assertEqual(result.answer, 'Final synthetic answer')
        self.assertIn('[fixture.pdf, p. 4]', final_input(model))

    async def test_failed_prerequisite_grade_reaches_the_final_model_call(self):
        failed = [{'course': 'ZZZ200', 'title': 'Fixture', 'credits': 3, 'term': 'Fall 2026', 'grade': 'D'}]
        tools = mcp_tools(student_record(completed=failed), 'Prerequisite: ZZZ200, with a grade of B or better.',
                          GRADE_TABLE)
        requests = [call('get_student_record', student_id=STUDENT_ID),
                    call('get_course_sections', id='2', course_code=COURSE),
                    call('search_regulations', id='3', query='fixture requirements')]
        model = Model([reply(calls=requests), reply('Synthetic answer')])
        result = await Assistant(model, tools).answer(f'{STUDENT_ID} here. May I enroll in {COURSE}?')
        findings = str(model.seen[-1][-1]['content']).split('Verified findings for the original question:')[-1]
        self.assertIn(f'{COURSE} requires ZZZ200 with B or better; the record shows D in ZZZ200', findings)
        self.assertEqual(result.model_calls, 2)

    async def test_earned_credit_blocker_outranks_seat_findings_without_an_explicit_pair(self):
        tools = mcp_tools(student_record(earned_credits=12),
                          'Prerequisites: none.\nRestriction: advanced standing (30 or more earned credits).')
        requests = [call('get_student_record', student_id=STUDENT_ID),
                    call('get_course_sections', id='2', course_code=COURSE),
                    call('search_regulations', id='3', query='fixture requirements')]
        model = Model([reply(calls=requests), reply('Synthetic answer')])
        # Two student-like tokens make the question an inexplicit pair for the advising notes.
        result = await Assistant(model, tools).answer(f'My id is {STUDENT_ID}, not S-9002. Check {COURSE}.')
        findings = str(model.seen[-1][-1]['content']).split('Verified findings for the original question:')[-1]
        blocker = f'{STUDENT_ID} / {COURSE}: recorded earned credits = 12; required >= 30.'
        self.assertIn(blocker, findings)
        self.assertLess(findings.index(blocker), findings.index('8 free seats'))
        self.assertIn('seat availability alone does not establish eligibility', findings)
        self.assertEqual(result.model_calls, 2)

    async def test_student_id_absent_from_user_messages_is_never_looked_up(self):
        tools = mcp_tools(student_record(), 'Prerequisites: none.')
        student = tools[0]
        history = [{'role': 'user', 'content': f'Can someone take {COURSE}?'},
                   {'role': 'assistant', 'content': f'Is your id {STUDENT_ID}?'}]
        model = Model([reply(calls=[call(student.name, student_id=STUDENT_ID)]),
                       reply('Please share your student id.'), reply('Spare reply'), reply('Spare reply')])
        result = await Assistant(model, tools).answer(f'May I enroll in {COURSE}?', history)
        self.assertEqual(student.calls, [])
        self.assertNotIn(student.name, result.tools_used)
        self.assertIn('Blocked a student id absent from original user messages.', result.diagnostics)
        self.assertNotIn('Synthetic Studies', final_input(model))
