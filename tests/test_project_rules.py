"""Static guardrails supplement (but do not prove) behavioral compliance."""
import ast
from pathlib import Path
import re
import unittest
from src.application.assistant import SYSTEM_PROMPT
from src.application.synthesis_views import BRIEF_PROMPT
from src.domain.answer_validation import user_supplied_identifier

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = [p.relative_to(ROOT) for p in (ROOT / 'src').rglob('*.py')]


class ProjectRulesTests(unittest.TestCase):
    def test_runtime_does_not_name_or_access_official_question_answer_files(self):
        for name in RUNTIME:
            source = (ROOT / name).read_text()
            self.assertNotIn('expected.csv', source, name)
            self.assertNotIn('questions.csv', source, name)
            self.assertNotIn('EXPECTED_FILE', source, name)
            self.assertNotIn('QUESTIONS_FILE', source, name)

    def test_no_ready_made_agent_or_legacy_prompt_classes(self):
        forbidden = {'create_agent', 'create_react_agent', 'LLMChain', 'RetrievalQA',
                     'PromptTemplate', 'ChatPromptTemplate'}
        for name in RUNTIME:
            tree = ast.parse((ROOT / name).read_text())
            identifiers = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
            identifiers |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
            identifiers |= {alias.name.split('.')[-1] for node in ast.walk(tree)
                            if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names}
            self.assertFalse(identifiers & forbidden, (name, identifiers & forbidden))

    def test_system_prompt_has_no_specific_student_or_course_id(self):
        for prompt in (SYSTEM_PROMPT, BRIEF_PROMPT):
            self.assertIsNone(re.search(r'\bS-\d+\b|\b[A-Z]{2,5}\d{3}\b', prompt))

    def test_only_user_messages_supply_record_identifiers(self):
        messages = [{'role': 'assistant', 'content': 'Possible id TEST-9'},
                    {'role': 'tool', 'content': 'TEST-9'}]
        self.assertFalse(user_supplied_identifier('TEST-9', messages))
        messages.append({'role': 'user', 'content': 'My id is test-9.'})
        self.assertTrue(user_supplied_identifier('TEST-9', messages))
        self.assertFalse(user_supplied_identifier('TEST-99', messages))
        self.assertFalse(user_supplied_identifier('', messages))


if __name__ == '__main__':
    unittest.main()
