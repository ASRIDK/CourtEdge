import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import execution as e


class Recovery(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.out = Path(area.name)
        self.state = self.out / 'state.json'
        self.state.write_text(json.dumps({'passed': False, 'active': {'revision': e.loop.revision()}}))
        self.log = self.out / 'history.jsonl'
        self.now = 1800000000
        self.get = self.enterContext(patch.object(e.feed, 'get', return_value={'exchange_active': True}))
        self.run = self.enterContext(patch.object(e.loop, 'run', return_value={'cycle': 10, 'errors': []}))
        self.sleep = self.enterContext(patch('time.sleep'))

    def entry(self, minutes, offline=False, errors=None):
        stamp = e.datetime.fromtimestamp(self.now - 60 * minutes, e.timezone.utc).isoformat()
        with self.log.open('a') as f:
            print(json.dumps(dict(timestamp=stamp, offline=offline, errors=errors or [])), file=f)

    def test_only_overdue_online_review_is_recovered(self):
        self.entry(100)
        self.entry(2, offline=True)
        with self.log.open('a') as f:
            f.write('{"cycle":')
        recovery = e.recover(self.out, self.now)
        self.assertEqual(recovery['cycle'], 10)
        self.run.assert_called_once_with(self.out)
        self.get.assert_called_once_with(e.feed.K+'exchange/status')

    def test_recent_or_future_cycle_avoids_network(self):
        for minutes in (60, 10, -5):
            self.entry(minutes)
            self.assertIsNone(e.recover(self.out, self.now))
        self.get.assert_not_called()
        self.run.assert_not_called()

    def test_revision_pause_and_pass_are_respected(self):
        pause = self.out / 'paused'
        pause.touch()
        e.recover(self.out, self.now)
        pause.unlink()
        for state in ({'passed': True}, {'passed': False, 'active': {'revision': 'changed'}}):
            self.state.write_text(json.dumps(state))
            e.recover(self.out, self.now)
        self.get.assert_not_called()
        self.run.assert_not_called()

    def test_wake_retries_and_no_replay_after_concurrent_review(self):
        def renewed(url):
            self.entry(0)
            return {}
        self.get.side_effect = renewed
        self.assertIsNone(e.recover(self.out, self.now))
        self.run.assert_not_called()

    def test_network_failure_does_not_finalize_a_trial(self):
        self.get.side_effect = subprocess.CalledProcessError(6, ['curl'])
        self.assertEqual(e.recover(self.out, self.now)['status'], 'offline')
        self.assertEqual(self.get.call_count, 2)
        self.sleep.assert_called_once()
        self.run.assert_not_called()

    def test_transient_outage_does_not_lose_the_tick(self):
        self.get.side_effect = [subprocess.CalledProcessError(6, ['curl']), {}]
        self.run.return_value = None
        self.assertEqual(e.recover(self.out, self.now)['status'], 'skipped')
        self.sleep.assert_called_once()
        self.run.assert_called_once_with(self.out)

    def test_fresh_online_with_errors_gets_an_earlier_retry(self):
        self.entry(20, errors=[['follow-up','ValueError']])
        self.assertIsNone(e.recover(self.out, self.now))
        self.entry(55, errors=[['follow-up','ValueError']])
        self.run.side_effect = ValueError('sensitive details')
        self.assertEqual(e.recover(self.out, self.now), {'status':'failed','error':'ValueError'})

    def test_offline_build_never_recovers_and_pass_before_capture_stops(self):
        def finish(*args):
            self.state.write_text(json.dumps({'passed':True}))
            return {'cycle':10,'errors':[]}
        self.run.side_effect = finish
        with patch.object(e.loop,'OUT',self.out), patch.object(e.risk,'OUT',self.out), \
                patch.object(e.risk,'train_history',return_value={}) as train, \
                patch.object(e,'capture') as capture, patch.object(e,'build'), \
                patch('paper_watch.check') as check, patch('sys.argv',['execution.py']):
            e.main()
            self.run.assert_not_called()
            with patch('sys.argv',['execution.py','--scheduled']):
                e.main()
            self.run.assert_called_once()
            check.assert_called_once()
            train.assert_called_once()
            capture.assert_not_called()
