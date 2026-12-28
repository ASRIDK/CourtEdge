import unittest
import tempfile
import json
from unittest.mock import patch
from pathlib import Path
import execution as e


class Execution(unittest.TestCase):
    def test_frozen_experiment_change_blocks_the_schedule(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)
            (path/'state.json').write_text(json.dumps({'passed':False,'active':{'revision':'old'}}))
            self.assertFalse(e.enabled(path))

    def test_schedule_obeys_main_pause_and_stops_after_review(self):
        with tempfile.TemporaryDirectory() as td,patch.object(e.feed,'select',side_effect=AssertionError('network')):
            path=Path(td)
            self.assertFalse(e.enabled(path))
            state=path/'state.json'
            state.write_text(json.dumps({'passed':False}))
            self.assertTrue(e.enabled(path))
            (path/'paused').touch()
            self.assertFalse(e.enabled(path))
            (path/'paused').unlink()
            state.write_text(json.dumps({'passed':True}))
            self.assertFalse(e.enabled(path))

    def test_report_safely_embeds_public_title_and_keeps_model_labels_out_of_script(self):
        model={'predictions':[{'event':'sensitive prediction'}],'models':{},'train':[],'check':[]}
        page=e.page(model,[{'title':'</script><script>window.foo=1</script>'}])
        self.assertNotIn('sensitive prediction',page)
        self.assertNotIn('<script>window.foo',page)
        self.assertIn('Execution risk',page)

    def test_no_live_auth_required_when_no_candidate(self):
        with patch.object(e.feed,'select',return_value=None),patch.object(e.feed,'record') as record:
            self.assertEqual(e.capture(180),'No active public market')
            record.assert_not_called()

