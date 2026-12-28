import unittest
import hashlib
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
import numpy as np
import vision_guard as vg


class CausalMovement(unittest.TestCase):
    def test_realigning_clears_stale_signals_and_rejects_repeated_timestamps(self):
        windows=[dict(ticker='T',time=11,motion={},exitMotion={}),dict(ticker='U',time=11,motion={})]
        vg.align(windows,'T',[(600,None,None)],3,9000,100,10)
        self.assertEqual(windows[0],dict(ticker='T',time=11))
        self.assertIn('motion',windows[1])
        with self.assertRaises(ValueError):
            vg.align(windows,'T',[(600,1,1),(600,2,2)],3,9000,100,10)

    def test_recording_checks_presentation_times_for_drift_or_dropped_frames(self):
        for times in ([0,40,120],[0,40,40],[0,40,float('nan')],[0,41,82,123,164]):
            with patch.object(vg.cv,'VideoCapture') as capture:
                cap=capture.return_value
                cap.get.side_effect=[25,*times]
                cap.grab.side_effect=[True]*len(times)+[False]
                cap.retrieve.return_value=(True,np.zeros((100,200,3),np.uint8))
                with patch.object(vg,'fit',return_value=None),self.assertRaisesRegex(ValueError,'timestamp'):
                    vg.measure('test.mp4',verify_clock=True)
                cap.release.assert_called_once()

    def test_sample_reports_prediction_before_observed_label(self):
        self.assertEqual(vg.preview([(500,5,False),(1500,2,True)],5),
                         [[500,5,True,False],[1500,2,False,True]])

    def test_motion_removes_camera_translation_and_respects_court_side(self):
        corners=np.array([[80,35],[176,35],[224,108],[32,108]])
        points=np.array([[x,y] for x in range(72,185,12) for y in range(30,125,10)],float)
        end=points+[2.,1.]
        self.assertEqual(vg.speeds(points,end,corners,.2),(0.,0.))
        end[points[:,1]>92,0]+=4
        far,near=vg.speeds(points,end,corners,.2)
        self.assertEqual(far,0.)
        self.assertAlmostEqual(near,20.)
        self.assertIsNone(vg.speeds(points[:3],end[:3],corners,.2))

    def test_motion_ignores_spectators_and_follows_the_perspective_of_both_sidelines(self):
        court=np.array([[80,35],[176,35],[224,108],[32,108]],float)
        grid=np.array([[x,y] for x in range(84,175,10) for y in range(40,108,10)],float)
        # These x coordinates are outside the far end but inside the near end.
        outside=np.array([[x,36] for x in (36,42,48,207,213,218)],float)
        points=np.vstack([grid,outside,outside+[0,70]])
        end=points.copy()
        end[-12:,0]+=5
        self.assertEqual(vg.speeds(points,end,court,.2),(0.,25.))
        invalid=court.copy()
        invalid[0,0]=190
        self.assertIsNone(vg.speeds(points,end,invalid,.2))
        self.assertEqual(vg.speeds(points-[24,0],end-[24,0],court-[24,0],.2),(0.,25.))

    def test_labels_only_score_future_events_and_skip_cut_off_horizons(self):
        features=[(600,2,4),(1600,5,1),(2600,0,2)]
        rows=vg.labeled(features,[600,2600],3500)
        self.assertEqual(rows,[(600,4,False),(1600,5,True)])

    def test_unknown_motion_does_not_get_counted_as_quiet(self):
        self.assertEqual(vg.labeled([(500,None,None),(1500,0,0)],[700],3000),[(1500,0,False)])
        self.assertEqual(vg.classify([(600,1,False),(1600,5,True),(2600,2,True)],3),
                         dict(tp=1,fp=0,tn=1,fn=1))
        self.assertEqual(vg.fit_threshold([(1,0,False),(2,0,False),(3,3,True),(4,6,True)]),3)

    def test_clock_never_attaches_future_stale_or_other_match_video(self):
        moments=[dict(ticker='T',time=t) for t in (10,11,12,14)]+[dict(ticker='U',time=11)]
        vg.align(moments,'T',[(600,1,2),(1600,7,9)],3,9000,500,50)
        self.assertEqual([w.get('motion',{}).get('state') for w in moments],
                         [None,'quiet','active',None,None])
        self.assertEqual(moments[1]['motion']['availableMs'],10150)
        self.assertEqual(moments[2]['motion']['frameMs'],10600)

    def test_missing_frame_invalidates_earlier_quiet_reading(self):
        windows=[dict(ticker='T',time=11)]
        vg.align(windows,'T',[(600,1,2),(1600,None,None)],3,9000,100,10)
        self.assertNotIn('motion',windows[0])

    def test_recording_is_bound_to_verified_identity_digest_and_clock(self):
        clip=vg.ROOT/'data/validation/game1.mp4'
        if not clip.exists():self.skipTest('Needs validation MP4')
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            (root/'rally.mp4').write_bytes(clip.read_bytes())
            sample=dict(ticker='T',label='Test clip',verifiedContinuous=True,file='rally.mp4',
                        firstFrameUtcMs=100000,availabilityDelayMs=200,clockErrorMs=50,
                        sha256=hashlib.sha256(clip.read_bytes()).hexdigest())
            file=root/'alignment.json'
            study=root/'study.json'
            study.write_text(json.dumps(dict(threshold=10)))
            with patch.object(vg,'OUT',study),patch.object(vg,'RECORDINGS',root):
                data={'windows':[dict(ticker='T',label='Test clip',time=t) for t in (99,102,104,111)],
                      'unresolved':[dict(ticker='T',label='Test clip',time=t) for t in (102,104)]}
                for bad in [dict(sha256='wrong'),dict(label='Other fixture'),dict(verifiedContinuous=False)]:
                    file.write_text(json.dumps([dict(sample,**bad)]))
                    with self.assertRaises(ValueError):vg.attach(data)
                file.write_text(json.dumps([sample]))
                vg.attach(data)
                self.assertNotIn('motion',data['windows'][0])
                self.assertNotIn('motion',data['windows'][-1])
                self.assertTrue(any('motion' in w for w in data['windows']))
                self.assertEqual(data['unresolved'],data['windows'][1:3])
                for w in data['windows']:
                    if 'motion' in w:self.assertLessEqual(w['motion']['availableMs'],w['time']*1000)
