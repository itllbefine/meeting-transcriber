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

    def test_word_bounds_pause_split_and_source_overlap(self):
        words = [Obj(start=3, end=3.4, word=" Hello,"),
                 Obj(start=3.5, end=4, word=" world."),
                 Obj(start=60, end=61, word=" Again!")]
        segment = Obj(start=2.99, end=63.16, text=" Hello, world. Again!", words=words)
        for turns in (None, [{"start":0,"end":70,"speaker":"Speaker 1"}]):
            result = attribute([segment], turns, "mic", "Mic")
            self.assertEqual([(s['start'],s['end']) for s in result], [(3,4),(60,61)])
            self.assertEqual([s['text'] for s in result], ['Hello, world.', 'Again!'])
            self.assertEqual(sum(len(s['words']) for s in result), 3)
            self.assertTrue(all(s['timing']=='words' for s in result))
        from transcribe import merge
        mic = attribute([segment], None, 'mic','Mic')
        system = attribute([Obj(start=3.2,end=3.8,text='Yes',words=None)], None,'system','System')
        merged = merge([mic, system])
        self.assertGreater(merged[0]['end'], merged[1]['start'])

    def test_fallback_invalid_missing_or_mismatched_words(self):
        cases = [None, [Obj(start=float('nan'),end=4,word=' Hello')],
                 [Obj(start=5,end=4,word=' Hello')],
                 [Obj(start=3,end=4,word=' Different')]]
        for words in cases:
            result = attribute([Obj(start=2,end=63,text=' Hello',words=words)], None,'mic','Mic')[0]
            self.assertEqual((result['start'], result['end'], result['text']), (2,63,'Hello'))
            self.assertEqual(result['timing'],'segment_fallback')
            self.assertEqual(result['words'], [])
        # A genuinely broad word is retained for diagnosis, never shortened arbitrarily.
        result = attribute([Obj(start=2,end=63,text=' Hello',words=[Obj(start=3,end=61,word=' Hello')])],None,'mic','Mic')
        self.assertEqual(result[0]['end'],61)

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
