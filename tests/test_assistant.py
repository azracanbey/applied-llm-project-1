"""Behavioral checks with synthetic data, without the practice question set."""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.application.assistant import Assistant, returned_sources
from src.presentation.batch import cost_estimate
import config
from src.infrastructure import mcp_server
from src.domain.schemas import AnswerRecord


def reply(content='', calls=None, input_tokens=10, output_tokens=2):
    return SimpleNamespace(content=content, tool_calls=calls or [],
                           usage_metadata={'input_tokens': input_tokens, 'output_tokens': output_tokens},
                           invalid_tool_calls=[])


def call(name, id='call-1', **args):
    return {'name': name, 'id': id, 'args': args, 'type': 'tool_call'}


class Model:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.seen = []

    def bind_tools(self, tools):
        self.tools = tools
        return self

    async def ainvoke(self, messages):
        self.seen.append(deepcopy(messages))
        item = next(self.replies)
        if isinstance(item, Exception):
            raise item
        return item


class Tool:
    def __init__(self, name, output):
        self.name, self.output = name, output
        self.calls = []

    async def ainvoke(self, request):
        self.calls.append(request)
        if isinstance(self.output, Exception):
            raise self.output
        return SimpleNamespace(content=self.output)


class AssistantTests(unittest.IsolatedAsyncioTestCase):
    @patch.object(config, 'ADVISING_MODE', 'baseline')  # Verifies the baseline tool loop.
    async def test_runs_all_requested_tools_before_next_model_call(self):
        tools = [Tool('search_regulations', [{'type': 'text', 'text': json.dumps({'passages': [
            {'document': 'synthetic.pdf', 'page': 7},
            {'document': 'synthetic.pdf', 'page': 7},
            {'document': 'synthetic.pdf', 'page': 8}]})}]),
                 Tool('get_student_record', '{"student": {"student_id": "TEST-9"}}')]
        requests = [call('search_regulations', query='synthetic rule'),
                    call('get_student_record', id='call-2', student_id='TEST-9')]
        model = Model([reply(calls=requests), reply('Supported explanation.')])
        progress = []
        assistant = Assistant(model, tools, lambda name, args: progress.append((name, args)))
        result = await assistant.answer('Synthetic combined request for TEST-9')
        self.assertEqual([m['role'] for m in model.seen[1]],
                         ['system', 'user', 'assistant', 'tool', 'tool'])
        self.assertEqual(tools[0].calls, [requests[0]])
        self.assertEqual([s.page for s in result.sources], [7, 8])
        self.assertEqual(result.tools_used, ['search_regulations', 'get_student_record'])
        self.assertEqual(len(progress), 2)
        self.assertEqual((assistant.input_tokens, assistant.output_tokens), (20, 4))
        record = AnswerRecord(question_id='synthetic', **result.model_dump())
        self.assertEqual(json.loads(record.model_dump_json())['sources'][0]['page'], 7)

    async def test_limit_does_not_execute_last_round_tools_and_history_is_closed(self):
        request = call('search_regulations', query='synthetic')
        tool = Tool('search_regulations', '{"passages": []}')
        model = Model([reply(calls=[request]), reply(calls=[{**request, 'id': 'call-2'}]), reply('Next turn')])
        assistant = Assistant(model, [tool])
        history = []
        with patch.object(config, 'MAX_ROUNDS', 2):
            result = await assistant.answer('Synthetic request', history)
        self.assertTrue(result.stopped)
        self.assertIn('without finishing', result.answer)
        self.assertEqual(len(tool.calls), 1)
        self.assertEqual(result.trace[-2]['tool_call_id'], 'call-2')
        self.assertEqual(history[-1]['role'], 'assistant')
        await assistant.answer('Follow-up', history)
        self.assertEqual(sum(m['role'] == 'system' for m in history), 0)
        self.assertEqual(sum(m['role'] == 'system' for m in model.seen[-1]), 1)

    async def test_default_conversations_are_isolated(self):
        model = Model([reply('First'), reply('Second')])
        assistant = Assistant(model, [])
        await assistant.answer('Private context A')
        await assistant.answer('Independent B')
        self.assertEqual([m['content'] for m in model.seen[1] if m['role'] == 'user'], ['Independent B'])

    async def test_explicit_chat_history_retains_earlier_turns(self):
        model = Model([reply('First'), reply('Second')])
        assistant = Assistant(model, [])
        history = []
        await assistant.answer('My id is TEST-9', history)
        await assistant.answer('Follow-up', history)
        self.assertIn({'role': 'user', 'content': 'My id is TEST-9'}, model.seen[1])

    async def test_tool_failure_is_returned_to_model(self):
        tool = Tool('search_regulations', RuntimeError('offline'))
        model = Model([reply(calls=[call(tool.name, query='synthetic')]), reply('Evidence unavailable')])
        result = await Assistant(model, [tool]).answer('Synthetic request')
        self.assertIn('offline', model.seen[1][-1]['content'])
        self.assertEqual(result.sources, [])
        self.assertEqual(result.answer, 'Evidence unavailable')

    async def test_model_failure_produces_explicit_incomplete_record(self):
        result = await Assistant(Model([RuntimeError('unreachable')]), []).answer('Synthetic request')
        self.assertTrue(result.stopped)
        self.assertEqual(result.error, 'unreachable')
        self.assertIn('no conclusion', result.answer)

    async def test_unknown_tool_has_linked_error_and_is_not_executed(self):
        model = Model([reply(calls=[call('not_a_tool')]), reply('No such tool')])
        result = await Assistant(model, []).answer('Synthetic request')
        self.assertEqual(result.tools_used, [])
        self.assertEqual(model.seen[1][-1]['tool_call_id'], 'call-1')
        self.assertIn('Unknown tool', model.seen[1][-1]['content'])


class ToolTests(unittest.TestCase):
    def test_records_are_read_only_and_unknown_ids_are_explicit(self):
        students = {'as_of': 'synthetic', 'students': [{'student_id': 'TEST-9', 'holds': []}]}
        courses = {'as_of': 'synthetic', 'term': 'synthetic', 'courses': [{'code': 'TEST999', 'sections': []}]}
        before = deepcopy((students, courses))
        with patch.object(mcp_server, 'students', students), patch.object(mcp_server, 'courses', courses):
            self.assertEqual(json.loads(mcp_server.get_student_record(' test-9 '))['student']['holds'], [])
            self.assertEqual(json.loads(mcp_server.get_course_sections('test 999'))['course']['sections'], [])
            self.assertIn('error', json.loads(mcp_server.get_student_record('unknown')))
            self.assertIn('error', json.loads(mcp_server.get_course_sections('unknown')))
        self.assertEqual((students, courses), before)

    def test_retrieval_provenance_comes_from_store(self):
        class Store:
            def similarity_search(self, query, k):
                self.request = (query, k)
                return [SimpleNamespace(page_content='Synthetic evidence',
                                        metadata={'document': 'test.pdf', 'page': 12})]
        store = Store()
        with patch.object(mcp_server, 'vector_store', store), patch.object(config, 'RETRIEVAL_ALGORITHM', 'similarity'):
            output = mcp_server.search_regulations('  synthetic query  ')
        self.assertEqual(store.request, ('synthetic query', config.RETRIEVAL_K))
        self.assertEqual(returned_sources(output)[0].page, 12)

    def test_cost_uses_repository_price_table(self):
        data = json.loads(config.PRICES_FILE.read_text())
        name, amount = cost_estimate(1_000_000, 2_000_000)
        prices = data['models'][name]
        self.assertEqual(amount, prices['input'] + 2 * prices['output'])


if __name__ == '__main__':
    unittest.main()
