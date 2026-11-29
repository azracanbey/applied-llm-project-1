import csv
import json
from pathlib import Path
import tempfile
import unittest
from review_smoke import summarize, FIELDS


class ReviewTests(unittest.TestCase):
    def write(self,path,answer,review):
        (path/'answers.jsonl').write_text(json.dumps(answer)+'\n')
        with (path/'review.csv').open('w',newline='') as handle:
            writer=csv.DictWriter(handle,fieldnames=['case_id',*FIELDS]);writer.writeheader();writer.writerow(review)

    def test_missing_labels_cannot_be_reported_as_accuracy(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp);self.write(path,{'case_id':'x'},{'case_id':'x'})
            self.assertIsNone(summarize(path)['accuracy'])

    def test_runtime_error_cannot_count_as_a_correct_abstention(self):
        review={'case_id':'x','answer_supported':'yes','complete':'yes',
                'source_citations_correct':'not_applicable','false_premise_corrected':'not_applicable',
                'unnecessary_abstention':'no'}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp);self.write(path,{'case_id':'x','error':'offline'},review)
            self.assertEqual(summarize(path)['accuracy'],0)

    def test_reviewed_correct_case_still_does_not_prove_generalization(self):
        review={'case_id':'x','answer_supported':'yes','complete':'yes',
                'source_citations_correct':'yes','false_premise_corrected':'not_applicable',
                'unnecessary_abstention':'no'}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp);self.write(path,{'case_id':'x'},review)
            result=summarize(path)
            self.assertEqual(result['accuracy'],1);self.assertFalse(result['generalization_proven'])
            self.assertLess(result['wilson_95_interval'][0],0.9)


if __name__=='__main__': unittest.main()
