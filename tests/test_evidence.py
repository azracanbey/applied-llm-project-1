"""Rules are derived from synthetic sources, never from a question answer key."""
from copy import deepcopy
import json
import unittest
from src.domain.evidence import extract_course_requirements, extract_grade_policy, compare_record, build_comparisons, render_record_blockers
from src.application.assistant import Assistant
from test_assistant import Model, Tool, reply, call


def passage(text, code='ZZZ901', page=9):
    return {'document':'synthetic.pdf','page':page,'headings':['Synthetic department',code+' Example'], 'text':text}


def rule(text='Prerequisite: AAA100, with a grade of B or better.\nRestriction: advanced standing (67 or more earned credits).'):
    return extract_course_requirements([passage(text)])[0]


POLICY = {'grade_points':{'A':4.0,'B':3.0,'C':2.0},'accepted_alternative_grades':[],
          'sources':[{'document':'grades.pdf','page':2}],'conflicting_grades':[]}


class EvidenceTests(unittest.TestCase):
    def test_cutoffs_and_identifiers_are_extracted_not_fixed(self):
        parsed=rule()
        self.assertEqual(parsed['minimum_earned_credits'],67)
        self.assertEqual(parsed['minimum_grade'],'B')
        self.assertEqual(parsed['prerequisites'],['AAA100'])
        self.assertEqual(parsed['source'],{'document':'synthetic.pdf','page':9})
        self.assertEqual(rule('Prerequisites: none.\nRestriction: advanced standing (82 or more earned credits).')['minimum_earned_credits'],82)

    def test_unknown_wording_is_not_silently_satisfied(self):
        parsed=rule('Prerequisite: permission of department.\nRestriction: consent of instructor.')
        checks=compare_record({'student_id':'TEST-9','completed_courses':[]},parsed,POLICY)['checks']
        self.assertTrue(all(c['status']=='unknown' for c in checks))

    def test_current_enrollment_does_not_become_completed(self):
        student={'student_id':'TEST-9','completed_courses':[],
                 'current_enrollment':[{'course':'AAA100'}],'earned_credits':41}
        before=deepcopy(student)
        result=compare_record(student,rule(),POLICY)
        self.assertEqual([c['status'] for c in result['checks']],['not_met','not_met'])
        self.assertTrue(result['checks'][0]['details'][0]['currently_enrolled'])
        self.assertEqual(student,before)

    def test_grades_are_compared_using_source_scale(self):
        student={'student_id':'TEST-9','completed_courses':[{'course':'AAA100','grade':'C'}],'earned_credits':80}
        result=compare_record(student,rule(),POLICY)
        self.assertEqual(result['checks'][0]['status'],'not_met')
        student['completed_courses'][0]['grade']='A'
        self.assertEqual(compare_record(student,rule(),POLICY)['checks'][0]['status'],'met')

    def test_unknown_grade_scale_stays_unknown(self):
        policy={**POLICY,'grade_points':{}}
        student={'completed_courses':[{'course':'AAA100','grade':'A'}],'earned_credits':80}
        self.assertEqual(compare_record(student,rule(),policy)['checks'][0]['status'],'unknown')

    def test_repeat_attempt_conflict_is_not_resolved_by_guessing(self):
        student={'completed_courses':[{'course':'AAA100','grade':'A'},{'course':'AAA100','grade':'C'}]}
        self.assertEqual(compare_record(student,rule(),POLICY)['checks'][0]['status'],'unknown')

    def test_any_prerequisite_does_not_require_every_alternative(self):
        parsed=rule('Prerequisites: AAA100 or BBB200, with a grade of B or better.')
        student={'completed_courses':[{'course':'AAA100','grade':'B'}]}
        result=compare_record(student,parsed,POLICY)
        self.assertEqual(result['checks'][0]['status'],'met')
        self.assertIsNone(render_record_blockers([result]))

    def test_mixed_boolean_prerequisite_is_left_unparsed(self):
        parsed=rule('Prerequisites: AAA100 or BBB200 and CCC300, with a grade of B or better.')
        self.assertIsNone(parsed['prerequisites'])
        self.assertTrue(parsed['unparsed'])

    def test_missing_credits_and_program_are_not_failures(self):
        for text in ['Prerequisites: none.\nRestriction: advanced standing (67 or more earned credits).',
                     'Prerequisites: none.\nRestriction: Example Science majors only.']:
            result=compare_record({'completed_courses':[]},rule(text),POLICY)
            self.assertEqual(result['checks'][-1]['status'],'unknown')
            self.assertIn('unresolved',render_record_blockers([result]))

    def test_program_restriction_uses_literal_source_program(self):
        parsed=rule('Prerequisites: none.\nRestriction: Example Science majors only.')
        result=compare_record({'completed_courses':[],'program':'Other Science'},parsed,POLICY)
        self.assertEqual(result['checks'][-1]['status'],'not_met')

    def test_grade_table_and_explicit_alternative_are_source_derived(self):
        policy=extract_grade_policy([passage('| Grade | Grade points | Meaning |\n| B | 3.0 | Good |\nA grade of R under the special option satisfies a prerequisite.')])
        self.assertEqual(policy['grade_points'],{'B':3.0})
        self.assertEqual(policy['accepted_alternative_grades'],['R'])
        student={'completed_courses':[{'course':'AAA100','grade':'R'}]}
        self.assertEqual(compare_record(student,rule(),policy)['checks'][0]['status'],'met')

    def test_negated_grade_statement_is_not_an_alternative(self):
        policy=extract_grade_policy([passage('A grade of D earns credit but does not satisfy a prerequisite.')])
        self.assertEqual(policy['accepted_alternative_grades'],[])
        policy=extract_grade_policy([passage('A grade of D never satisfies a prerequisite.')])
        self.assertEqual(policy['accepted_alternative_grades'],[])

    def test_passing_checks_is_not_full_eligibility(self):
        result=compare_record({'completed_courses':[]},rule('Prerequisites: none.'),POLICY)
        self.assertFalse(result['full_eligibility_established'])
        self.assertIsNone(render_record_blockers([result]))

    def test_missing_course_entry_is_unknown_not_an_empty_success(self):
        payloads=[{'student':{'student_id':'TEST-9','earned_credits':70}}, {'course':{'code':'ZZZ901'}}]
        comparisons=build_comparisons(payloads,[])
        self.assertEqual(comparisons[0]['checks'][0]['criterion'],'course_requirements_not_retrieved')
        self.assertIn('unresolved',render_record_blockers(comparisons,payloads))

    def test_conflicting_source_conditions_do_not_pick_a_winner(self):
        sources=[passage('Prerequisites: none.\nRestriction: advanced standing (67 or more earned credits).'),
                 passage('Prerequisites: none.\nRestriction: advanced standing (82 or more earned credits).',page=10)]
        payloads=[{'student':{'student_id':'TEST-9','earned_credits':70}}, {'course':{'code':'ZZZ901'}}]
        results=build_comparisons(payloads,sources)
        self.assertEqual(results[0]['checks'][0]['status'],'unknown')
        self.assertIn('unresolved',render_record_blockers(results))
        self.assertNotIn('does not satisfy',render_record_blockers(results))


class AssistantEvidenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_record_blocker_is_visible_before_the_model_answers(self):
        # Full MCP-shaped fixtures (program, load, GPA, citation) so every advising mode can render them.
        student={'student_id':'TEST-9','program':'Synthetic Studies','completed_courses':[],'current_term':'Spring 2027',
                 'current_enrollment':[{'course':'AAA100','section':'A','credits':3,'meeting':'TR 13:00-14:15'}],
                 'current_credits':3,'earned_credits':41,'cumulative_gpa':3.0,'holds':[]}
        course={'code':'ZZZ901','credits':3,'sections':[{'section':'X','days':'M','start':'09:00','end':'10:00',
                                          'free_seats':7,'waitlisted':0,'waitlist_capacity':5}]}
        rules=passage('Prerequisite: AAA100, with a grade of B or better.\nRestriction: advanced standing (67 or more earned credits).')
        rules['citation']='[synthetic.pdf, p. 9]'
        tools=[Tool('get_student_record',json.dumps({'student':student})),
               Tool('get_course_sections',json.dumps({'course':course})),
               Tool('search_regulations',json.dumps({'passages':[rules]}))]
        requests=[call('get_student_record',student_id='TEST-9'),
                  call('get_course_sections',id='2',course_code='ZZZ901'),
                  call('search_regulations',id='3',query='synthetic requirements')]
        model=Model([reply(calls=requests),reply('You are eligible; all requirements are met.')])
        result=await Assistant(model,tools).answer('My id is TEST-9. Check ZZZ901.')
        context = str(model.seen[-1][-1]['content'])
        self.assertIn('recorded earned credits = 41', context)
        self.assertIn('required >= 67', context)
        self.assertIn('free seats: 7', context)
        self.assertEqual(result.model_calls, 2)
        self.assertEqual(result.answer, result.trace[-1]['content'])

    async def test_schedule_scope_is_available_to_the_model(self):
        course = {'code': 'ZZZ901', 'sections': [{'section': 'X', 'free_seats': 7}]}
        tool = Tool('get_course_sections', json.dumps({'course': course}))
        model = Model([reply(calls=[call(tool.name, course_code='ZZZ901')]), reply('Section X has 7 free seats.')])
        result = await Assistant(model, [tool]).answer('What sections does ZZZ901 have?')
        self.assertIn('free seats: 7', str(model.seen[-1][-1]['content']))
        self.assertIn('eligibility has not been established', str(model.seen[-1][-1]['content']))
        self.assertEqual(result.answer, 'Section X has 7 free seats.')

    async def test_missing_retrieved_requirements_are_reported_to_model(self):
        tools = [Tool('get_student_record', json.dumps({'student': {'student_id': 'TEST-9'}})),
                 Tool('get_course_sections', json.dumps({'course': {'code': 'ZZZ901', 'sections': []}})),
                 Tool('search_regulations', json.dumps({'passages': []}))]
        requests = [call('get_student_record', student_id='TEST-9'),
                    call('get_course_sections', id='2', course_code='ZZZ901'),
                    call('search_regulations', id='3', query='requirements')]
        model = Model([reply(calls=requests), reply('The catalogue requirements are missing.')])
        result = await Assistant(model, tools).answer('My id is TEST-9. Check ZZZ901.')
        self.assertIn('course_requirements_not_retrieved', str(model.seen[-1][-1]['content']))
        self.assertEqual(result.answer, 'The catalogue requirements are missing.')

    async def test_comparisons_do_not_leak_into_next_independent_question(self):
        model=Model([reply('First'),reply('Second')])
        assistant=Assistant(model,[])
        await assistant.answer('First independent question')
        result=await assistant.answer('Second independent question')
        self.assertEqual(result.evidence_checks,[])


if __name__=='__main__': unittest.main()
