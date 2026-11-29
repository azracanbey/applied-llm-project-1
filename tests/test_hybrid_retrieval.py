"""Synthetic regressions for lexical retrieval and rank fusion."""
import unittest
from langchain_core.documents import Document
from src.persistence.retrieval import BM25, reciprocal_rank_fusion, preserve_exact_course_entries


def doc(id, text):
    return Document(id=id, page_content=text, metadata={'document':'synthetic.pdf','page':1})


class HybridTests(unittest.TestCase):
    def test_rare_identifier_and_spacing_find_exact_course(self):
        corpus=[doc('a','Course ZZZ901: prerequisite AAA100.'), doc('b','Course BBB200: unrelated schedule.')]
        bm25=BM25(corpus)
        self.assertEqual(bm25.search('ZZZ 901 prerequisite',2)[0][0].id,'a')

    def test_unknown_terms_do_not_force_lexical_matches(self):
        self.assertEqual(BM25([doc('a','only known terms')]).search('unseenword',5),[])

    def test_rrf_rewards_agreement_across_rankers(self):
        a,b,c=doc('a','one'),doc('b','two'),doc('c','three')
        ranked=reciprocal_rank_fusion([[a,b],[c,b]],[1,1],3)
        self.assertEqual(ranked[0].id,'b')
        self.assertEqual(len({d.id for d in ranked}),3)

    def test_duplicate_within_ranker_does_not_double_vote(self):
        a,b=doc('a','one'),doc('b','two')
        ranked=reciprocal_rank_fusion([[a,a],[b]],[1,1],2)
        self.assertEqual([d.id for d in ranked],['a','b'])

    def test_zero_weight_and_empty_rankings(self):
        a,b=doc('a','one'),doc('b','two')
        self.assertEqual(reciprocal_rank_fusion([[a],[b]],[0,1],5)[0].id,'b')
        self.assertEqual(reciprocal_rank_fusion([[],[]],[1,1],5),[])

    def test_explicit_course_entry_survives_broad_query_distractors(self):
        target=doc('target','Prerequisite: AAA100.')
        target.metadata['headings']=['Department','ZZZ901 Example']
        distractor=doc('other','Spring registration restrictions ZZZ901 index')
        distractor.metadata['headings']=['Index of courses']
        selected=preserve_exact_course_entries('Spring ZZZ901 enrollment restrictions',[distractor],[distractor,target],1)
        self.assertEqual([d.id for d in selected],['target'])

    def test_course_spacing_is_normalized_but_unknown_code_is_not_corrected(self):
        target=doc('target','text');target.metadata['headings']=['ZZZ901 Example']
        other=doc('other','text')
        self.assertEqual(preserve_exact_course_entries('zzz 901',[other],[target,other],1)[0].id,'target')
        self.assertEqual(preserve_exact_course_entries('ZZZ902',[other],[target,other],1)[0].id,'other')

    def test_multiple_identifiers_respect_k_and_do_not_duplicate_entries(self):
        a,b=doc('a','text'),doc('b','text')
        a.metadata['headings']=['AAA100 First'];b.metadata['headings']=['BBB200 Second']
        selected=preserve_exact_course_entries('AAA100 and BBB200',[a,b],[a,b],2)
        self.assertEqual([d.id for d in selected],['a','b'])
        self.assertEqual(len(preserve_exact_course_entries('AAA100 and BBB200',[a,b],[a,b],1)),1)

    def test_invalid_parameters_are_rejected(self):
        with self.assertRaises(ValueError): BM25([],k1=0)
        with self.assertRaises(ValueError): BM25([],b=2)
        with self.assertRaises(ValueError): reciprocal_rank_fusion([[]],[0],5)
        with self.assertRaises(ValueError): reciprocal_rank_fusion([[]],[1],5,constant=0)


if __name__=='__main__': unittest.main()
