"""Per-variant artwork. Grid badges are composited after the animated tile."""
from functools import lru_cache
from io import BytesIO
from math import cos, sin, tau
from random import Random
from threading import BoundedSemaphore

import numpy as np
from PIL import Image, ImageDraw, ImageOps, ImageFilter
from . import foil


@lru_cache(maxsize=96)
def halo(radius, opacity):
  return Image.radial_gradient("L").resize((radius*2, radius*2)).point(lambda v: int(opacity*(255-v)))


def light(im, x, y, radius, rgb, opacity):
  mask = halo(radius, round(opacity,2))
  im.paste(rgb, (x-radius, y-radius, x+radius, y+radius), mask)


@lru_cache(maxsize=1)
def drift_tracks():
  """Stagger births across the loop so each star resets while invisible."""
  rng = Random(73)
  tracks = []
  for i in range(160):
    distance = rng.randrange(95, 261)
    radius = rng.randrange(8, 14) if i % 7 == 0 else rng.randrange(3, 7)
    tracks.append((rng.uniform(65, 795-distance), rng.randrange(201, 740),
                   distance, radius, rng.random(), rng.uniform(.58, .98),
                   rng.uniform(.31, .69), rng.uniform(.86, 1.0)))
  return tracks


@lru_cache(maxsize=32)
def drift_mask(radius):
  size = radius * 4 + 1
  mask = Image.new("L", (size, size))
  foil.star(ImageDraw.Draw(mask), radius*2, radius*2, radius, 255)
  return Image.blend(mask, mask.filter(ImageFilter.GaussianBlur(1.4)), .25)


def drifting_stars(im, phase):
  for start, y, distance, radius, offset, lifetime, peak, strength in drift_tracks():
    age = ((phase - offset) % 1) / lifetime
    if age >= 1:
      continue
    t = age / peak if age < peak else (1 - age) / (1 - peak)
    brightness = strength * t*t*(3 - 2*t)
    alpha = round(255 * brightness)
    if not alpha:
      continue
    travel = distance * age
    x = round(start + travel)
    y -= round(travel * .14)
    mask = drift_mask(radius)
    # Scale a small mask so the underlying nebula remains opaque during fades.
    fade = Image.blend(Image.new("L", mask.size), mask, brightness)
    im.paste((round(152+103*brightness), round(171+84*brightness), 255),
             (x-2*radius, y-2*radius, x+2*radius+1, y+2*radius+1), fade)


def orbit_star(im, pen, angle, radius):
  """Sample the trailing arc analytically so it continues across the loop seam."""
  for j in range(35, 0, -1):
    theta = angle - .011*j
    x = round(430 + radius*cos(theta))
    y = round(457 + radius*sin(theta))
    light(im, x, y, 7, (255, 210, 114), .62*(1-j/36))
  x = round(430 + radius*cos(angle))
  y = round(457 + radius*sin(angle))
  light(im, x, y, 32, (255, 200, 99), .54)
  foil.star(pen, x, y, 17, "#ffedb2")


def motion(im, level, phase, tile=False):
  d = ImageDraw.Draw(im,"RGBA")
  if level >= 4 and not tile:
    drifting_stars(im, phase)
  elif level >= 4:
    rng = Random(73)
    size = im.width
    for i in range(32):
      drift = .045*sin(tau*phase+i)
      x = int((rng.random()+drift)%1*(size*.87)+size*.065)
      y = rng.randrange(15,139)
      v = (1+sin(tau*phase*2+i))/2
      radius = 1+int(v*3)
      foil.star(d,x,y,radius,(int(152+103*v),int(171+84*v),255))
  if level >= 5:
    for i in range(3):
      angle = tau*(phase+i/3)
      if tile:
        x, y = round(79+cos(angle)*65), round(78+sin(angle)*65)
        light(im, x, y, 14, (255,179,51), .88)
        foil.star(d, x, y, 8, "#fffde7")
      else:
        orbit_star(im, d, angle, 259 + 14*i)
    if not tile:
      for offset in (0,.5):
        q = (phase*2+offset)%1
        a,b = int(129+174*q),int(12+21*q)
        d.ellipse((430-a,783-b,430+a,783+b),outline=(255,193,72,int(255*sin(q*tau/2))),width=4)


def sheen(im, phase):
  w,h = im.size
  band = np.linspace(0,1,512)
  colors = np.array([[64,182,255,0],[130,99,255,48],[255,221,150,90],[129,252,239,48],[78,205,255,0]])
  stripe = np.stack([np.interp(band,np.linspace(0,1,5),c) for c in colors.T],axis=1)
  src = Image.fromarray(stripe.astype("uint8")[None,:,:])
  mask = src.transform(im.size,Image.Transform.AFFINE,(950/w,300/h,512-1780*phase,0,0,0))
  im.paste(mask,(0,0),mask)


def crest(im, phase):
  d = ImageDraw.Draw(im)
  for y in range(1084,1154):
    v = sin((y-1084)*tau/140)
    d.line((42,y,818,y),fill=(8+int(19*v),10+int(12*v),15))
  for side in (-1,1):
    for j in range(4):
      x,y = 191-j*36,-24+j*12
      d.polygon([(430+round(side*1.35*u),1118+int(.87*v)) for u,v in
                 [(27+j*3,y+8),(x,y-8),(x-17,y+2),(30+j*3,y+15)]],fill=("#ffe497","#eaae51")[j%2])
  d.line([(430,1090),(464,1118),(430,1146),(396,1118),(430,1090)],fill="#ffd377",width=3)
  beat = cos(tau*phase*3)
  light(im,430,1118,42,(255,176,52),.58+.29*beat)
  foil.star(d,430,1118,round(22+4*beat),"#fff6bc")


@lru_cache(maxsize=256)
def face(key, size):
  from . import cards
  return ImageOps.contain(cards.sprite(key,True),(size-8,size-8),Image.Resampling.LANCZOS)


@lru_cache(maxsize=16)
def head_sky(rank, size):
  return foil.sky(rank).crop((88,216,681,656)).resize((size, size)).convert("RGB")


def head(key, size, level, phase):
  from . import cards
  rank = cards.CARDS[key]["rarity"]
  im = head_sky(rank, size).copy() if level >= 3 else Image.new("RGB", (size, size), cards.PANEL)
  if level >= 4:
    ImageDraw.Draw(im).ellipse((14,13,144,143),outline="#ffdc8d",width=2)
    motion(im,level,phase,True)
  light(im,79,77,81,(101,255,247),.23 if level>=3 else .62)
  if level >= 3:
    for x,y,r in [(22,52,6),(30,64,3),(130,28,4),(137,41,8),(134,102,4)]:
      foil.star(ImageDraw.Draw(im),x,y,r,"#fff6ce")
  p = face(key,size)
  im.paste(p,((size-p.width)//2,size-p.height-4),p)
  if level >= 5:
    light(im,79,135,42,(255,186,54),.28+.17*sin(3*tau*phase))
  if level == 6:
    sheen(im,phase)
  return im


@lru_cache(maxsize=4)
def backdrop(key,owner):
  from . import cards
  return cards.celestial(key,owner)


@lru_cache(maxsize=8)
def foreground(key,height):
  from . import cards
  return ImageOps.contain(cards.sprite(key),(692,height),Image.Resampling.LANCZOS)


def card(key,owner,level,phase):
  from . import cards
  sky = level >= 3
  src = cards.sprite(key)
  height = cards.portrait_target(key,630 if sky else 596,foil=sky) or (630 if sky else 596)
  if sky:
    im = backdrop(key,(owner[0],None) if level==6 else owner).copy()
    if level==3:
      im.paste(foil.sky(cards.CARDS[key]["rarity"]).crop((45,153,815,757)),(45,153))
      foil.figure(im,src,cards.hovering(key),height)
    else:
      motion(im,level,phase)
      p = foreground(key,height)
      im.paste(p,((860-p.width)//2,470-p.height//2 if cards.hovering(key) else 787-p.height),p)
  else:
    im = cards.single(key,owner)
    p = ImageOps.contain(src,(690,height),Image.Resampling.LANCZOS)
    width = min(750,max(346,p.width+126))
    rng = Random(key)
    d = ImageDraw.Draw(im)
    start = max(151,740-p.height)
    for x in range(413-width//2,413+width//2,19):
      for y in range(start,775):
        a = .32*sin((y-start)*tau/(2*(775-start)))
        pixel = im.getpixel((x,y))
        d.line((x,y,x+3,y),fill=tuple(int(b*(1-a)+c*a) for b,c in zip(pixel,(103,255,243))))
    for _ in range(width//8):
      foil.star(d,rng.randrange(413-width//2,413+width//2),rng.randrange(start,757),rng.randrange(2,5),"#adffff")
    im.paste(p,((826-p.width)//2,478-p.height//2 if cards.hovering(key) else 775-p.height),p)
  if level==6:
    crest(im,phase)
    sheen(im,phase)
  if level>=2:
    d = ImageDraw.Draw(im)
    w,h = im.size
    for i,color in enumerate(("#966224","#e7b960","#fff2be","#ffdc7d","#c58c36","#805319")):
      d.rounded_rectangle((i,i,w-i-1,h-i-1),42-i,outline=color)
    d.rounded_rectangle((13,13,w-14,h-14),30,outline="#e3bc68",width=2)
    for x in (34,w-35):
      for y in (34,h-35):
        foil.star(d,x,y,11,"#ffe8a7")
    mask = Image.new("L",im.size)
    ImageDraw.Draw(mask).rounded_rectangle((0,0,w-1,h-1),42,fill=255)
    im.putalpha(mask)
  return im


# Limit simultaneous frame buffers while keeping recently viewed cards ready for reuse.
CARD_RENDER_SLOTS = BoundedSemaphore(2)


@lru_cache(maxsize=4)
def animated_card(key, owner, level):
  with CARD_RENDER_SLOTS:
    frames = []
    for i in range(100):
      im = card(key, owner, level, i/100)
      frames.append(im.resize((516, 744), Image.Resampling.LANCZOS))
    out = BytesIO()
    frames[0].save(out, "WEBP", save_all=True, append_images=frames[1:],
                   duration=40, loop=0, quality=86, method=1, kmax=0)
    return out.getvalue()


def encode(draw, args, levels, summary="", cancelled=None):
  from . import cards
  grid = draw in (cards.roster, cards.mission_portraits)
  if grid:
    top = max((levels.get(k,0) for k in args[0]),default=0)
  else:
    top = levels.get(args[0],0) if len(args) > 1 and args[1] else 0
  if not top and not (summary and draw == cards.roster):
    return cards.encode(draw,*args)
  if not grid and top >= 4:
    return animated_card(args[0], args[1], top)
  frames = []
  steps = 36 if top >= 4 else 1
  base = None
  if draw == cards.roster and steps > 1:
    base = draw(*args, levels=levels, summary=summary, template=True)
  for i in range(steps):
    phase = i/steps
    if cancelled is not None and cancelled.is_set():
      return None
    if draw == cards.roster:
      # Reuse this render's static layer. Reapply markers over moving tiles only.
      im = draw(*args, levels=levels, phase=phase, summary=summary, base=base)
    elif grid:
      im = draw(*args, levels=levels, phase=phase)
    else:
      im = card(*args[:2], top, phase)
    frames.append(im)
  out = BytesIO()
  if steps==1:
    frames[0].save(out,"PNG")
  else:
    # Alternate 83 and 84 ms frame intervals to preserve the three-second loop.
    times = [round(i * 3000 / steps) for i in range(steps + 1)]
    durations = [end - start for start, end in zip(times, times[1:])]
    frames[0].save(out,"WEBP",save_all=True,append_images=frames[1:],
                   duration=durations,loop=0,quality=86,method=1)
  return out.getvalue()
