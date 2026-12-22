"""Procedural foil, stellar scenery and engraved geometric trim for Holo cards."""
import math
import random
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .ground import ground_shadow, stage_glow

W, H = 860, 1240
PALETTE = {
  "Special": ((40,114,153), (255,176,72)),
  "Common": ((53,91,143), (179,222,255)),
  "Uncommon": ((10,99,102), (78,237,173)),
  "Rare": ((59,65,172), (216,115,255)),
  "Legendary": ((153,42,68), (255,139,48)),
  "Unobtanium": ((127,24,169), (255,120,217)),
  "Mythic": ((42,61,180), (45,237,255)),
}


def star(d, x, y, r, color):
  a = max(1,r//6)
  d.polygon([(x,y-r),(x+a,y-a),(x+r,y),(x+a,y+a),(x,y+r),(x-a,y+a),
             (x-r,y),(x-a,y-a)], fill=color)


def field(rng):
  result = np.zeros((H,W),dtype=np.float32)
  for n in range(8):
    noise = rng.normal(size=(6<<n,4<<n)).astype(np.float32)
    layer = Image.fromarray(noise).resize((W,H),Image.Resampling.BICUBIC)
    result += np.asarray(layer) * (.68**n)
  return result


@lru_cache(maxsize=6)
def sky(rank):
  seed = list(PALETTE).index(rank)+213
  rng = np.random.default_rng(seed)
  rand = random.Random(seed)
  cool, warm = PALETTE[rank]
  y,x = np.ogrid[:H,:W]
  x = x.astype(np.float32)-430
  y = y.astype(np.float32)
  cloud = field(rng)
  dust = field(rng)
  radius = np.hypot(x,y-463)
  band = np.exp(-((y-470+x*.58+cloud*64)/132)**2)
  light = np.exp(-(radius/327)**2)
  mist = (.64*light + .65*band)*np.clip(.82+cloud*.25+dust*.21,.1,1.8)
  fire = (.8*np.exp(-(radius/175)**2)+band*.5)*np.clip(.7+.25*dust,0,1.5)
  horizon = np.hypot(x,y-1740)-1080
  rim = np.exp(-abs(horizon)/26)
  fade = np.clip((857-y)/143,0,1)
  grain = rng.normal(0,2.9,(H,W)).astype(np.float32)
  pixels = np.empty((H,W,3),dtype=np.uint8)
  for j,base in enumerate((7,12,26)):
    color = cool[j]*mist+warm[j]*fire
    ground = cool[j]*np.clip(.28+.12*dust+.11*cloud,0,1)*np.exp(np.minimum(horizon,0)/70)
    surface = np.where(horizon<0,ground,color)+rim*(warm[j]+45)
    pixels[:,:,j] = np.clip(base+grain+surface*fade,0,255)
  im = Image.fromarray(pixels)
  d = ImageDraw.Draw(im)
  for _ in range(1750):
    u = rand.randrange(26,W-26)
    v = rand.randrange(135,750)
    if horizon[v,u] < 0:
      continue
    bright = rand.randrange(95,256)
    c = (bright,bright,min(255,bright+32))
    if rand.random()<.019:
      star(d,u,v,rand.randint(4,11),c)
    else:
      d.point((u,v),c)
  for i in range(7):
    v = 749+int(i**1.65*4)
    d.line((32,v,828,v),fill=(56,59,76))
  for i in range(-12,13):
    d.line((430+i*44,749,430+i*99,823),fill=(56,59,76))
  return im


@lru_cache(maxsize=1)
def engraving():
  y,x = np.ogrid[:H,:W]
  shine = np.sin(x*.011+y*.005)+.58*np.sin(x*.029-y*.014)
  grain = np.random.default_rng(32).normal(0,6,(H,W))
  metal = Image.fromarray(np.stack([np.clip(b+shine*c+grain,0,255).astype('uint8')
                                    for b,c in [(225,38),(178,54),(95,57)]],axis=2))
  mask = Image.new("L",(W,H))
  d = ImageDraw.Draw(mask)
  for inset,width,opacity in [(8,7,255),(19,2,215),(29,2,170)]:
    d.rounded_rectangle((inset,inset,W-1-inset,H-1-inset),54-inset,outline=opacity,width=width)
  for x0,s in [(30,1),(829,-1)]:
    for y0,t in [(30,1),(1209,-1)]:
      for delta in (0,9,18):
        d.line([(x0+s*(104+delta),y0),(x0+s*(59+delta),y0+t*10),
                (x0+s*10,y0+t*(59+delta)),(x0,y0+t*(104+delta))],fill=225,width=2)
      star(d,x0+23*s,y0+23*t,15,255)
  for r,opacity in [(246,110),(257,194),(260,165),(286,150)]:
    d.ellipse((430-r,457-r,430+r,457+r),outline=opacity,width=2)
  for a in range(0,360,2):
    u,v = math.cos(math.radians(a)), math.sin(math.radians(a))
    r = 280 if a%10==0 else 266
    d.line((430+u*262,457+v*262,430+u*r,457+v*r),fill=185,width=2)
    if a%30==0:
      star(d,round(430+u*286),round(457+v*286),13,255)
  for side in (-1,1):
    for y0,r in ((457,111),(846,166),(1117,62)):
      start = 430+side*r
      end = 430+side*365
      d.line((start,y0,end,y0),fill=205,width=2)
      star(d,start,y0,10,255)
      star(d,end,y0,6,230)
  d.ellipse((185,759,675,815),outline=154,width=2)
  d.ellipse((214,765,646,808),outline=215,width=2)
  return metal,mask


def background(rank):
  im = sky(rank).copy()
  metal,mask = engraving()
  im.paste(metal,mask=mask)
  return im


def figure(im, source, airborne=False, target=None):
  art = ImageOps.contain(source,(692, target or 630),Image.Resampling.LANCZOS)
  x = (W-art.width)//2
  y = 470-art.height//2 if airborne else 787-art.height
  aura = Image.new("L",(W,850))
  alpha = art.getchannel("A")
  aura.paste(alpha if airborne else stage_glow(alpha),(x,y))
  im.paste((255,226,153),(0,0,W,850),aura.filter(ImageFilter.GaussianBlur(13)))
  ground_shadow(im, alpha, x, y, 787, airborne)
  im.paste(art,(x,y),art)
