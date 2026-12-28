"""Court geometry, cautious stroke classification and placement estimates."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from analyze import DEMO, load_config
from court import calibrate, initial, paint
from metrics import attach
from players import homography, project
from strokes import classify, enrich, speed_range, target


class CalibrationTests(unittest.TestCase):
    def test_blank_frame_is_rejected(self):
        blank=np.zeros((540,960),np.uint8)
        with self.assertRaises(ValueError):
            initial(blank,paint(blank))

    def test_camera_fit_uses_only_video(self):
        if not DEMO.exists():
            self.skipTest('Needs the Vienna clip')
        self.assertNotIn('corners',load_config(DEMO))
        manual=load_config(DEMO,manual=True)['corners']
        fit=calibrate(DEMO)
        self.assertGreater(fit['minFrameSupport'],.85)
        np.testing.assert_allclose(fit['corners'],manual,atol=.006)

    def test_custom_clip_defaults_and_overrides(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'test.mp4'
            path.write_bytes(b'placeholder')
            self.assertEqual(load_config(path)['hands'],[None,None])
            with self.assertRaises(ValueError):
                load_config(path,manual=True)
            settings=path.with_suffix('.json')
            for bad in [{'hands':['R']},{'hands':['right',None]},{'sha256':'wrong'}]:
                settings.write_text(json.dumps(bad))
                with self.assertRaises(ValueError):
                    load_config(path,settings)


class StrokeTests(unittest.TestCase):
    @staticmethod
    def kind(side, hand, x, evidence='turn',status='observed'):
        player=dict(box=[200,100,60,100],pose=[[200,100,.9]]*17)
        shot=dict(frame=0,poseFrame=0,side=side,evidence=evidence)
        return classify(shot,[dict(players=[player,player],ball=[x,100,status])],hand)[0]

    def test_hitter_perspective_and_left_hand(self):
        for side,x in [(0,150),(1,250)]:
            self.assertEqual(self.kind(side,'R',x),'Forehand')
            self.assertEqual(self.kind(side,'L',x),'Backhand')
            self.assertEqual(self.kind(side,'L',400-x),'Forehand')
            self.assertEqual(self.kind(side,None,x,'overhead'),'Serve')

    def test_ambiguous_strokes_are_withheld(self):
        self.assertEqual(self.kind(1,None,260),'Unresolved')
        self.assertEqual(self.kind(1,'R',205),'Unresolved')
        self.assertEqual(self.kind(1,'L',260,status='interpolated'),'Unresolved')

    def test_unpaired_bounce_does_not_transfer_to_a_later_shot(self):
        hits=[dict(frame=20,side=1),dict(frame=55,side=0)]
        bounces=[dict(frame=i,landing=[0,-8]) for i in [3,36,65]]
        attach(hits,bounces,30)
        self.assertEqual(hits[0]['bounce'],36)
        self.assertNotIn('bounce',hits[1])
        self.assertEqual(len(bounces),3)

    def test_placement_boundaries(self):
        self.assertEqual(target([-2,11],[1.37,-10]),'Middle')
        self.assertEqual(target([-2,11],[3,-10]),'Crosscourt')
        self.assertEqual(target([-2,11],[-3,-10]),'Same side')
        self.assertEqual(target([0,11],[-3,-10]),'Wide placement')

    def test_horizontal_pace_uses_hitter_depth_and_requires_good_evidence(self):
        corners=[[.3,.25],[.7,.25],[.9,.8],[.1,.8]]
        H=homography(corners,1280,720)
        u=project([[2,10]],np.linalg.inv(H))[0,0]
        self.assertEqual(speed_range(20,30,30),[62,83])
        self.assertIsNone(speed_range(20,4,30))
        for support,observations,expected in [(1,31,True),(.78,31,False),(1,12,False)]:
            player=dict(ground=[1.5,10,0])
            frames=[dict(players=[None,player],ball=[u,110,'observed'] if i<observations else None)
                    for i in range(31)]
            shot=dict(frame=0,side=1,poseFrame=0,evidence='turn',bounce=30,landing=[-2,-10])
            report=dict(shots=[shot],frames=frames,fps=30)
            enrich(report,H,[None,None],dict(support=support,minFrameSupport=.98))
            self.assertEqual('groundKmhRange' in shot,expected)
            if support<.9:
                self.assertNotIn('direction',shot)
                self.assertEqual(report['placements'][1]['mapped'],0)
            if expected:
                self.assertEqual(shot['origin'],[2.,10])
                self.assertEqual(shot['flightMs'],1000)
                self.assertEqual(report['placements'][1]['crosscourt'],1)
                self.assertEqual(shot['groundKmhRange'],speed_range(np.hypot(4,20),30,30))
