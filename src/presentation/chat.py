"""Interactive conversation: uv run python chat.py. Replies stream as they are written."""
import asyncio
import json
import sys
from typing import Callable
from uuid import uuid4
import config
from src.application.assistant import open_assistant
from src.domain.tool_context import message_text


def progress_detail(name: str, arguments: dict) -> str:
    if name == 'search_regulations':
        return f"searching the regulations: {arguments.get('query', '')}"
    if name == 'get_student_record':
        return f"reading the record of {arguments.get('student_id', '')}"
    return f"reading sections of {arguments.get('course_code', '')}"


class StreamPrinter:
    """Print streamed text, progress lines and whatever the stored answer adds after the stream."""

    def __init__(self, write: Callable[[str], None] | None = None):
        self.write = write or (lambda text: print(text, end='', flush=True))
        self.mid_line = False
        self.streamed = ''

    def text(self, chunk: str) -> None:
        if not self.mid_line:
            self.write('\nAssistant: ')
            self.mid_line = True
        self.write(chunk)
        self.streamed += chunk

    def progress(self, name: str, arguments: dict) -> None:
        if self.mid_line:
            self.write('\n')
            self.mid_line = False
        self.write(f'… {progress_detail(name, arguments)}\n')

    def finish(self, result) -> None:
        """The stored answer may extend the streamed reply (citation formatting); print the rest."""
        replies = [m for m in result.trace if m['role'] == 'assistant']
        raw = message_text(replies[-1]['content']).strip() if replies else ''
        if raw and self.streamed.strip().endswith(raw) and result.answer.startswith(raw):
            self.write(result.answer[len(raw):] + '\n')
        else:
            self.write(('\n' if self.mid_line else '') + f'\nAssistant: {result.answer}\n')
        self.mid_line = False
        self.streamed = ''


async def run() -> None:
    printer = StreamPrinter()
    async with open_assistant(printer.progress, printer.text) as assistant:
        history: list[dict] = []
        session_id = uuid4().hex
        print('Harbor registration assistant. Type quit to exit.')
        try:
            while True:
                try:
                    question = await asyncio.to_thread(input, '\nYou: ')
                except EOFError:
                    break
                if question.strip().lower() == 'quit':
                    break
                if not question.strip():
                    continue
                result = await assistant.answer(question, history)
                printer.finish(result)
                # Full evidence stays available for debugging, without sending
                # old tool transcripts back to the model on later turns.
                try:
                    config.CHAT_TRACE_FILE.parent.mkdir(parents=True, exist_ok=True)
                    with config.CHAT_TRACE_FILE.open('a', encoding='utf-8') as log:
                        log.write(json.dumps({'session_id': session_id, 'question': question,
                                              **result.model_dump()}, ensure_ascii=False) + '\n')
                except OSError as exc:
                    print(f'Trace could not be saved: {exc}', file=sys.stderr)
                if result.error:
                    print(f'Diagnostic: {result.error}', file=sys.stderr)
        finally:
            print(f'Input tokens: {assistant.input_tokens}; output tokens: {assistant.output_tokens}')


def main() -> int:
    try:
        asyncio.run(run())
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f'Chat failed: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
