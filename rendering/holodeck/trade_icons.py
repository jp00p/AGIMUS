"""Vector symbols for the LCARS trading viewport."""
from math import cos, radians, sin

from PIL import Image, ImageDraw


def emblem(style, size, gold, light, ink):
  scale = round(size * 4)
  layer = Image.new("RGBA", (4*scale, 2*scale))
  pen = ImageDraw.Draw(layer)

  def points(vertices):
    return [((2+x)*scale, (1+y)*scale) for x,y in vertices]

  def polygon(vertices, color):
    pen.polygon(points(vertices), color)

  def line(vertices, color, width=.06):
    pen.line(points(vertices), color, round(scale*width), joint="curve")

  def oval(x, y, w, h, color):
    pen.ellipse(points([(x-w,y-h),(x+w,y+h)]), color)

  def box(x, y, w, h, radius, color):
    pen.rounded_rectangle(points([(x-w,y-h),(x+w,y+h)]), radius*scale, color)

  def star(x, y, r, color):
    polygon([(x+u*r,y+v*r) for u,v in [(0,-1),(.22,-.22),(.85,0),(.22,.22),
                                       (0,1),(-.22,.22),(-.85,0),(-.22,-.22)]], color)

  def crew(x, y, r, color):
    oval(x, y-.22*r, .24*r, .24*r, color)
    pen.pieslice(points([(x-.43*r,y+.10*r),(x+.43*r,y+.74*r)]), 180, 360, fill=color)

  if style == "A":
    # Two personnel records with opposing transfers.
    for side, tint in [(-1,gold),(1,light)]:
      x = 1.03*side
      box(x,0,.50,.70,.12,tint)
      box(x,0,.43,.63,.06,ink)
      crew(x,-.09,.79,tint)
      box(x,.42,.28,.043,.04,tint)
      polygon([(side*u,side*v) for u,v in [(-.39,.13),(.12,.13),(.12,.01),(.43,.20),
                                          (.12,.39),(.12,.27),(-.39,.27)]],tint)
  elif style == "B":
    # Circular exchange around a holographic spark.
    for sign, tint in [(1,gold),(-1,light)]:
      arc = [(r*cos(radians(a))*sign, r*sin(radians(a))*sign)
             for r, angles in [(.92,range(171,312)),(.71,range(311,170,-1))] for a in angles]
      polygon(arc,tint)
      polygon([(sign*u,sign*v) for u,v in [(.31,-.53),(.87,-.27),(.66,-.88)]],tint)
    star(-.025,.01,.52,gold)
    star(.29,-.30,.16,light)
  elif style == "C":
    # Transfer between transporter pads.
    for side, tint in [(-1,gold),(1,light)]:
      x = side*.97
      oval(x,.63,.62,.19,tint)
      oval(x,.60,.49,.105,ink)
      crew(x,.02,.95,tint)
      for dx in (-.47,.47):
        line([(x+dx,-.22),(x+dx,.23)],tint,.042)
        line([(x+dx,-.40),(x+dx,-.31)],tint,.042)
    line([(-.98,-.59),(-.68,-.83),(.69,-.83)],gold,.085)
    polygon([(.53,-.99),(.99,-.58),(.46,-.65)],gold)
    star(0,.05,.29,light)
  elif style == "D":
    # Interlocking hands and uniform cuffs.
    for side, tint in [(-1,gold),(1,light)]:
      polygon([(side*u,v) for u,v in [(1.18,-.63),(1.68,-.45),(1.34,.37),(.89,.21)]],tint)
      oval(side*1.26,.115,.055,.055,ink)
    polygon([(-1.10,-.49),(-.67,-.69),(-.24,-.62),(-.55,-.24),(-.39,-.03),
             (-.16,-.02),(.08,-.22),(.78,.34),(.66,.50),(.51,.47),(.42,.62),(.26,.61),
             (.16,.74),(.01,.72),(-.13,.83),(-.83,.25)],gold)
    polygon([(1.10,-.49),(.63,-.69),(.04,-.67),(-.44,-.24),(-.35,-.12),(-.19,-.12),
             (.075,-.35),(.82,.25)],light)
    for x,y in [(.53,.51),(.28,.64),(.04,.76)]:
      line([(x,y),(x-.28,y-.24)],ink,.057)
  elif style == "E":
    # Paired collectible cards with a foil glint.
    for x, y, degrees, tint in [(-.49,-.08,-15,gold),(.39,.02,14,light)]:
      def rotated(u, v):
        a = radians(degrees)
        return x+u*cos(a)-v*sin(a), y+u*sin(a)+v*cos(a)
      for w,h,fill in [(.62,.83,ink),(.57,.78,tint),(.49,.70,ink)]:
        polygon([rotated(u,v) for u,v in [(-w,-h),(w,-h),(w,h),(-w,h)]],fill)
      if degrees < 0:
        crew(x-.035,y-.10,.83,gold)
      else:
        star(x+.03,y-.12,.46,gold)
      line([rotated(-.32,.47),rotated(.32,.47)],tint,.076)
    star(1.37,-.52,.22,gold)
    star(1.52,-.13,.115,light)
  else:
    raise ValueError(f"Unknown trading symbol: {style}")
  return layer.resize((round(size*4),round(size*2)), Image.Resampling.LANCZOS)
