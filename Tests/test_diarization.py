import sys
from pathlib import Path
from types import SimpleNamespace as Obj
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from diarization import attribute

class AttributionTests(unittest.TestCase):
    def test_changes_overlap_unknown_and_text_preservation(self):
        words = [Obj(start=i, end=i+0.5, word=text) for i, text in enumerate([' One', ' two', ' both', ' unknown'])]
        segments = [Obj(start=0, end=4, text=' One two both unknown', words=words)]
        turns = [{'start':0, 'end':0.8, 'speaker':'Speaker 1'},
                 {'start':1, 'end':2.8, 'speaker':'Speaker 2'},
                 {'start':2, 'end':2.8, 'speaker':'Speaker 1'}]
        result = attribute(segments, turns, 'mic', 'Mic')
        self.assertEqual([s['attribution'] for s in result], ['assigned','assigned','ambiguous','unknown'])
        self.assertEqual(' '.join(s['text'] for s in result), 'One two both unknown')
        self.assertEqual(result[2]['words'][0]['speaker_candidates'], ['Speaker 1','Speaker 2'])
        self.assertTrue(all(s['source']=='mic' for s in result))
        self.assertEqual(len(turns), 3)

    def test_no_words_silence_and_source_scope(self):
        segment = Obj(start=1, end=2, text=' hello', words=None)
        self.assertEqual(attribute([], [], 'audio-1','Audio 1'), [])
        result = attribute([segment], [], 'system','System')
        self.assertEqual(result[0]['text'], 'hello')
        self.assertEqual(result[0]['attribution'], 'unknown')
        turns = [{'start':0,'end':3,'speaker':'Speaker 1'}]
        self.assertNotEqual(attribute([segment],turns,'mic','Mic')[0]['speaker'],
                            attribute([segment],turns,'system','System')[0]['speaker'])

if __name__ == '__main__': unittest.main()
