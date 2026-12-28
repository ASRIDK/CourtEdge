import unittest
from profiles import collect, orient, recovery


def rally():
    frames=[dict(players=[dict(ground=[-2,-13,0]),dict(ground=[3-i*.1,13,0])])
            for i in range(31)]
    return dict(meta=dict(title='Demo',near='Alice',far='Bob',sha256='clip'),
                calibration=dict(checkFit=False),fps=30,frames=frames,
                shots=[dict(side=1,frame=0,kind='Backhand',origin=[2,13],landing=[-3,-9],
                            bounce=14,direction='Crosscourt'),
                       dict(side=0,frame=20,kind='Forehand',origin=[-2,-12],
                            landing=[3,8],bounce=29,direction='Crosscourt')])


class PlayerProfiles(unittest.TestCase):
    def test_flip_both_axes_for_far_player(self):
        self.assertEqual(orient([1,-7],0),[-1,7])
        self.assertEqual(orient([-1,7],1),[-1,7])
        self.assertIsNone(orient(None,0))

    def test_recovery_is_same_player_at_the_two_contacts(self):
        doc=rally()
        r=recovery(doc,0)
        self.assertEqual(r['start'],[3,13])
        self.assertEqual(r['end'],[1,13])
        self.assertEqual(r['towardCenter'],2)
        self.assertEqual(r['replyFrame'],20)
        self.assertEqual(r['elapsedMs'],667)
        self.assertIsNone(recovery(doc,1))
        doc['frames'][20]['players'][1]['ground'][0]=-4
        self.assertEqual(recovery(doc,0)['towardCenter'],-1)

    def test_no_invented_recovery(self):
        for case in ('same','gap','camera','tooLate','noPosition'):
            doc=rally()
            if case=='same':doc['shots'][1]['side']=1
            if case=='gap':doc['frames'][6]['players'][1]=None
            if case=='camera':doc['calibration']['checkFit']=True
            if case=='tooLate':doc['fps']=6
            if case=='noPosition':doc['frames'][0]['players'][1]['ground']=None
            self.assertIsNone(recovery(doc,0),case)

    def test_group_by_player_without_counting_same_video_twice(self):
        first,second=rally(),rally()
        second['meta'].update(near='Carla',far='Alice',sha256='another')
        profiles=collect([('a',first),('duplicate',first),('b',second)])
        self.assertEqual(len(profiles['Alice']),2)
        self.assertEqual(profiles['Alice'][1]['landing'],[-3,-8])
        self.assertEqual(profiles['Alice'][1]['opponent'],'Carla')

    def test_anonymous_people_never_merge_and_weak_fit_has_no_map(self):
        first,second=rally(),rally()
        first['meta']['near']=second['meta']['near']='Near player'
        first['calibration']['checkFit']=True
        second['meta']['sha256']='other'
        profiles=collect([('a',first),('b',second)])
        self.assertNotIn('Near player',profiles)
        self.assertIsNone(profiles['Bob'][0]['landing'])
        self.assertIsNone(profiles['Bob'][0]['origin'])
        self.assertEqual(len(profiles['Bob']),2)
