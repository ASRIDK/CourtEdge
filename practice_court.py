"""Local demonstration with an original synthetic court and measured pixel centers.

The pinhole camera looks down a regulation-sized court. Alternating simulated shots
follow ballistic arcs, bounce once and change direction at a virtual return.
"""
from functools import lru_cache
import math
import cv2 as cv
import numpy as np


def screen(x, y, z=0):
    # Camera at (0,-23,8) m, oriented at the net.
    norm = math.hypot(23,8)
    depth = ((y+23)*23-(z-8)*8)/norm
    vertical = ((y+23)*8+(z-8)*23)/norm
    return (round(640+1140*x/depth),round(323-1140*vertical/depth))


@lru_cache(maxsize=1)
def surface():
    img = np.full((720,1280,3),(44,38,19),np.uint8)
    corners = [screen(a,b) for a,b in [(-5.485,-11.885),(5.485,-11.885),(5.485,11.885),(-5.485,11.885)]]
    cv.fillConvexPoly(img,np.array(corners),(100,65,24),cv.LINE_AA)
    for x in [-5.485,-4.115,4.115,5.485]:
        cv.line(img,screen(x,-11.885),screen(x,11.885),(203,198,181),2,cv.LINE_AA)
    for y in [-11.885,-6.4,6.4,11.885]:
        w = 4.115 if abs(y)<8 else 5.485
        cv.line(img,screen(-w,y),screen(w,y),(203,198,181),2,cv.LINE_AA)
    cv.line(img,screen(0,-6.4),screen(0,6.4),(203,198,181),2,cv.LINE_AA)
    for h in np.arange(.05,.9,.085):
        cv.line(img,screen(-6,0,h),screen(6,0,h),(57,44,24),1,cv.LINE_AA)
    for x in np.linspace(-6,6,121):
        cv.line(img,screen(x,0),screen(x,0,.91),(57,44,24),1,cv.LINE_AA)
    cv.line(img,screen(-6,0,.91),screen(6,0,.91),(241,231,207),3,cv.LINE_AA)
    return img


def position(i):
    # A virtual shot lasts 42 frames at 30 Hz, with 30 frames before the bounce.
    shot, index = divmod(i,42)
    t = index/30
    land = (3.4,-3.3,1.8,-1.7,-3.8,2.4)
    start, end = land[shot%6],land[(shot+1)%6]
    direction = 1 if shot%2==0 else -1
    ground_speed = 23/(1+.40*.77)
    distance = ground_speed*(min(t,1)+.77*max(0,t-1))
    x,y = start+(end-start)*distance/23,direction*(distance-11.5)
    z = 1+(4.905-1)*t-4.905*t*t if t<1 else (t-1)*(4.462-4.905*(t-1))
    return x,y,max(0,z)


def sample(i):
    image = surface().copy()
    x,y,z = position(i)
    point = screen(x,y,z)
    radius = max(3,round(75/(y+23)))
    cv.ellipse(image,screen(x+.26*z,y+.2*z),(radius+1,2),0,0,360,(56,43,22),-1,cv.LINE_AA)
    # Two short missing stretches and a bright bystander near the court.
    obstacle = (121+int(21*math.sin(i/15)),405+int(9*math.sin(i/6)))
    cv.circle(image,obstacle,12,(130,142,148),-1,cv.LINE_AA)
    if i%126 not in (37,38,89,90,91):
        cv.circle(image,point,radius,(37,249,230),-1,cv.LINE_AA)
        return image,point
    return image,None
