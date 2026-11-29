"""Exercise actual required vector store with synthetic vectors, without Ollama."""
import json
import unittest
from unittest.mock import patch
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.vectorstores import InMemoryVectorStore
import config
from src.infrastructure import mcp_server


class SyntheticEmbeddings(Embeddings):
    vectors = {'near-A': [1.0, 0.0], 'near-B': [0.999, 0.01], 'different': [0.6, 0.8]}

    def embed_documents(self, texts):
        return [self.vectors[text] for text in texts]

    def embed_query(self, text):
        return [1.0, 0.0]


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.store = InMemoryVectorStore(SyntheticEmbeddings())
        self.store.add_documents([
            Document(id=text, page_content=text,
                     metadata={'document': 'synthetic.pdf', 'page': i, 'headings': ['Synthetic']})
            for i, text in enumerate(SyntheticEmbeddings.vectors, 1)
        ])
        self.patches = [patch.object(mcp_server, 'vector_store', self.store),
                        patch.object(config, 'RETRIEVAL_K', 2),
                        patch.object(config, 'RETRIEVAL_FETCH_K', 3),
                        patch.object(config, 'RETRIEVAL_LAMBDA_MULT', 0.2)]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)

    def test_regulation_search_keeps_course_code_and_omits_personal_id(self):
        with patch.object(mcp_server, 'retrieve_documents', return_value=[]) as search:
            mcp_server.search_regulations('Eligibility for s-9042   in ZZZ810')
        search.assert_called_once_with('Eligibility for in ZZZ810')

    def test_similarity_selects_two_closest_vectors(self):
        with patch.object(config, 'RETRIEVAL_ALGORITHM', 'similarity'):
            selected = mcp_server.retrieve_documents('synthetic')
        self.assertEqual([d.id for d in selected], ['near-A', 'near-B'])

    def test_mmr_can_choose_distinct_evidence_from_candidate_pool(self):
        with patch.object(config, 'RETRIEVAL_ALGORITHM', 'mmr'):
            result = json.loads(mcp_server.search_regulations('synthetic'))
        self.assertEqual([p['text'] for p in result['passages']], ['near-A', 'different'])
        self.assertEqual(result['passages'][1]['page'], 3)
        self.assertEqual(result['passages'][1]['citation'], '[synthetic.pdf, p. 3]')
        self.assertEqual(result['retrieval']['algorithm'], 'mmr')

    def test_lambda_one_preserves_relevance_ranking(self):
        with patch.object(config, 'RETRIEVAL_ALGORITHM', 'mmr'), \
             patch.object(config, 'RETRIEVAL_LAMBDA_MULT', 1.0):
            selected = mcp_server.retrieve_documents('synthetic')
        self.assertEqual([d.id for d in selected], ['near-A', 'near-B'])

    def test_hybrid_uses_lexical_signal_with_the_real_required_store(self):
        with patch.object(config, 'RETRIEVAL_ALGORITHM', 'hybrid'):
            selected = mcp_server.retrieve_documents('different')
        self.assertEqual(selected[0].id, 'different')
        self.assertEqual(len(selected), 2)
        self.assertEqual(len({d.id for d in selected}), 2)

    def test_rejects_invalid_configurations(self):
        cases = [('RETRIEVAL_K', 0), ('RETRIEVAL_FETCH_K', 1),
                 ('RETRIEVAL_LAMBDA_MULT', 1.5), ('RETRIEVAL_ALGORITHM', 'unknown')]
        with patch.object(config, 'RETRIEVAL_ALGORITHM', 'mmr'):
            for name, value in cases:
                with self.subTest(name=name), patch.object(config, name, value):
                    with self.assertRaises(ValueError):
                        mcp_server.retrieve_documents('synthetic')

    def test_returns_available_documents_when_k_exceeds_corpus(self):
        with patch.object(config, 'RETRIEVAL_ALGORITHM', 'mmr'), \
             patch.object(config, 'RETRIEVAL_K', 8), patch.object(config, 'RETRIEVAL_FETCH_K', 10):
            selected = mcp_server.retrieve_documents('synthetic')
        self.assertEqual(len(selected), 3)


if __name__ == '__main__':
    unittest.main()
