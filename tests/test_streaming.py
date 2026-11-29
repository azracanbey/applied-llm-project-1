"""Chat-mode streaming with a fake model that yields message chunks (no Ollama)."""
import json
from copy import deepcopy
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from langchain_core.messages import AIMessageChunk

import config
from src.application.assistant import Assistant
from src.presentation.chat import StreamPrinter
from test_assistant import Tool


def text(content, input_tokens=0, output_tokens=0):
    usage = {'input_tokens': input_tokens, 'output_tokens': output_tokens,
             'total_tokens': input_tokens + output_tokens}
    return AIMessageChunk(content=content, usage_metadata=usage)


def tool_call(name, args, call_id, index=0, input_tokens=0, output_tokens=0):
    chunks = [{'name': name, 'args': json.dumps(args), 'id': call_id, 'index': index, 'type': 'tool_call_chunk'}]
    return AIMessageChunk(content='', tool_call_chunks=chunks, usage_metadata=text('', input_tokens, output_tokens).usage_metadata)


class StreamingModel:
    """Each model call streams one list of chunks; ainvoke must not be used in chat mode."""

    def __init__(self, calls):
        self.calls = iter(calls)
        self.seen = []

    def bind_tools(self, tools):
        return self

    async def astream(self, messages):
        self.seen.append(deepcopy(messages))
        for chunk in next(self.calls):
            yield chunk

    async def ainvoke(self, messages):
        raise AssertionError('chat mode must stream')


PASSAGE = {'document': 'fixture.pdf', 'page': 3, 'citation': '[fixture.pdf, p. 3]', 'headings': ['§9 Fixture'],
           'text': 'A student may take at most 17 credits.'}


class StreamingTests(IsolatedAsyncioTestCase):
    async def run_chat(self, mode, final_text):
        tool = Tool('search_regulations', json.dumps({'passages': [PASSAGE]}))
        model = StreamingModel([
            [text('Let me check. ', 5, 0), tool_call('search_regulations', {'query': 'credit limit'}, 'c1', 0, 0, 3)],
            [text(part) for part in final_text[:-1]] + [text(final_text[-1], 20, 7)],
        ])
        printed = []
        printer = StreamPrinter(printed.append)
        with patch.object(config, 'ADVISING_MODE', mode):
            result = await Assistant(model, [tool], printer.progress, printer.text).answer('What is the limit?')
        printer.finish(result)
        return result, ''.join(printed), tool

    async def test_chunks_join_into_the_answer_and_tool_calls_stay_whole(self):
        result, printed, tool = await self.run_chat('baseline', ['The limit ', 'is 17 ', 'credits.'])
        self.assertEqual(tool.calls[0]['args'], {'query': 'credit limit'})
        self.assertEqual(tool.calls[0]['id'], 'c1')
        self.assertEqual(result.answer, 'The limit is 17 credits.')
        self.assertEqual((result.input_tokens, result.output_tokens), (25, 10))
        self.assertIn('… searching the regulations: credit limit\n', printed)
        self.assertTrue(printed.rstrip().endswith('The limit is 17 credits.'))
        self.assertEqual(printed.count('The limit is 17 credits.'), 1)

    async def test_printed_text_equals_the_stored_answer_after_citation_formatting(self):
        result, printed, _ = await self.run_chat('transition', ['The limit ', 'is 17 ', 'credits.'])
        self.assertEqual(result.answer, 'The limit is 17 credits.\n\nSources: [fixture.pdf, p. 3]')
        final = printed[printed.rindex('Assistant: ') + len('Assistant: '):]
        self.assertEqual(final.strip(), result.answer)

    async def test_unstreamed_failure_message_is_printed_in_full(self):
        model = StreamingModel([[AIMessageChunk(content='')]])
        printed = []
        printer = StreamPrinter(printed.append)
        result = await Assistant(model, [], printer.progress, printer.text).answer('Hello?')
        printer.finish(result)
        self.assertTrue(result.stopped)
        self.assertIn(f'Assistant: {result.answer}', ''.join(printed))
