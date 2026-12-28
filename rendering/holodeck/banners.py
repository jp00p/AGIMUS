"""LCARS banners drawn over a shared Holodeck grid."""
from math import cos, radians, sin

from PIL import Image, ImageDraw

from .trade_icons import emblem

STYLE = "viewport"
TRADE_ICON = "A"  # original, A, B, C, D or E
INK = "#080a10"
GOLD = "#ffcb59"
LIGHT = "#ffe7b0"
ORANGE = "#ff8958"
BLUE = "#91c9ff"
OVERRIDE = "AGIMUS OVERRIDE"


def symbol(draw, title, x, y, size, color, accent):
  def points(vertices):
    return [(x + a * size, y + b * size) for a,b in vertices]

  if title == "Enhancements":
    for offset in (.46, -.11, -.68):
      draw.polygon(points([(-.81,offset+.13),(0,offset-.28),(.81,offset+.13),
                           (.81,offset+.45),(0,offset+.04),(-.81,offset+.45)]),
                   accent if offset < -.5 else color)
  elif title == "Holodeck Achievements":
    for side in (-1, 1):
      draw.polygon(points([(0,.12),(.42*side,.04),(.66*side,.99),(.32*side,.82),(.08*side,1)]), color)
    for radius, tint in ((.72,color),(.62,INK)):
      r = round(radius*size)
      draw.ellipse((x-r,y-size*.26-r,x+r,y-size*.26+r), tint)
    draw.polygon(points([(0,-.79),(.15,-.45),(.52,-.42),(.24,-.17),(.33,.21),
                         (0,0),(-.33,.21),(-.24,-.17),(-.52,-.42),(-.15,-.45)]), accent)
  elif title == "Away Missions":
    for a in (-.84, 0, .84):
      tint = color if a else accent
      for v in (-.86,.86):
        draw.ellipse(points([(a-.38,v-.10),(a+.38,v+.10)]), tint)
      for dx in (-.29,.29):
        draw.line(points([(a+dx,-.67),(a+dx,.67)]),color,2)
      draw.ellipse(points([(a-.13,-.48),(a+.13,-.22)]), tint)
      draw.polygon(points([(a-.21,-.14),(a+.21,-.14),(a+.12,.54),(a-.12,.54)]), tint)
  elif title == "Holo Trading":
    for sign, tint in [(1, color), (-1, accent)]:
      shape = [(-.85,-.15),(.32,-.15),(.32,.05),(.85,-.29),(.32,-.63),(.32,-.42),(-.85,-.42)]
      draw.polygon(points([(sign*a, sign*b) for a,b in shape]), fill=tint)
  elif title == "Database":
    for top in (.32, -.15, -.62):
      draw.ellipse(points([(-.94, top), (.94, top+.50)]), color)
      draw.rectangle(points([(-.94, top), (.94, top+.25)]), color)
      draw.ellipse(points([(-.94, top-.25), (.94, top+.25)]), INK)
    draw.ellipse(points([(-.94, -.87), (.94, -.37)]), accent)
  elif title == "Roster":
    # A crew manifest with a portrait and three record lines.
    draw.rounded_rectangle(points([(-1.18,-.82),(1.18,.82)]), size*.19, INK, color, round(size*.075))
    draw.ellipse(points([(-.86,-.46),(-.33,.07)]), fill=accent)
    draw.pieslice(points([(-1.01,.14),(-.18,.96)]), 180, 360, fill=color)
    for top, right in [(-.38,.92), (-.06,.78), (.26,.62)]:
      draw.rounded_rectangle(points([(.02,top),(right,top+.13)]), size*.06, color if top < 0 else accent)
  elif title == "Bridge Crew":
    # Command chair with inset cushions and armrest controls.
    draw.rounded_rectangle(points([(-.61,-.90),(.61,.01)]), size*.20, color)
    draw.rounded_rectangle(points([(-.51,-.80),(.51,.01)]), size*.13, INK)
    draw.rounded_rectangle(points([(-.40,-.69),(.40,-.49)]), size*.07, accent)
    draw.polygon(points([(-.39,-.41),(.39,-.41),(.31,-.04),(-.31,-.04)]), color)
    draw.rounded_rectangle(points([(-.50,.08),(.50,.32)]), size*.08, accent)
    for side in (-1, 1):
      draw.polygon(points([(side*a,b) for a,b in [(.61,.08),(.87,.08),(.87,.35),
                                                (.67,.51),(-.02,.51),(-.02,.39),(.61,.39)]]), color)
      cx = side*.76
      draw.rounded_rectangle(points([(cx-.25,-.29),(cx+.25,.09)]), size*.10, INK)
      draw.rounded_rectangle(points([(cx-.20,-.24),(cx+.20,.03)]), size*.06, color)
      draw.rounded_rectangle(points([(cx-.13,-.15),(cx+.13,-.07)]), size*.035, INK)
    draw.rectangle(points([(-.15,.50),(.15,.72)]), color)
    draw.polygon(points([(-.44,.73),(.44,.73),(.58,.85),(-.58,.85)]), accent)
  elif title == "Dustbuster Club":
    # A six-pad transporter platform for the landing party.
    draw.ellipse(points([(-1.59,-.05),(1.59,.89)]), INK, color, round(size*.06))
    for cx, base in [(-1.08,.33),(-.36,.21),(.36,.21),(1.08,.33),(-.72,.58),(.72,.58)]:
      draw.ellipse(points([(cx-.25,base-.085),(cx+.25,base+.085)]), accent if base > .4 else color)
      for dx, length in [(-.08,.60),(0,.92),(.08,.71)]:
        xp = cx + dx
        bottom = base-.14
        draw.line(points([(xp,bottom-length),(xp,bottom)]), INK, round(size*.08))
        draw.line(points([(xp,bottom-length+.15),(xp,bottom)]), color, round(size*.04))
        draw.line(points([(xp,bottom-length),(xp,bottom-length+.08)]), accent, round(size*.04))
  elif title == "Wishlist":
    star = [(sin(radians(36*i))*r, -cos(radians(36*i))*r)
            for i in range(10) for r in [.94 if i%2 == 0 else .42]]
    draw.polygon(points(star), fill=INK, outline=color, width=6)
    draw.polygon(points([(a*.7,b*.7) for a,b in star]), fill=accent)
  elif title == "The Arch":
    # Open arch with a recessed header and a corridor in one-point perspective.
    def arch(half_width, top, radius, fill):
      draw.rounded_rectangle(points([(-half_width, top), (half_width, .20)]), size * radius, fill)
      draw.rectangle(points([(-half_width, -.18), (half_width, .78)]), fill)

    arch(1.22, -.83, .34, color)
    arch(1.07, -.68, .21, INK)
    draw.polygon(points([(-.68,-.78),(-.48,-.51),(.48,-.51),(.68,-.78)]), color)
    draw.rounded_rectangle(points([(-.42,-.74),(.42,-.59)]), size * .07, INK)
    for dx in (-.30, -.17):
      draw.ellipse(points([(dx-.035,-.70),(dx+.035,-.63)]), accent)
    draw.rounded_rectangle(points([(.04,-.70),(.32,-.63)]), size * .03, ORANGE)

    for side in (-1, 1):
      draw.line(points([(side*.86,-.52),(side*.29,-.06),(side*.29,.30),(side*.86,.76)]),
                color, width=round(size*.05), joint="curve")
    for width, top, bottom in ((.39,-.38,-.26),(.23,-.18,-.10)):
      draw.polygon(points([(-width,top),(width,top),(.74*width,bottom),(-.74*width,bottom)]), accent)
    draw.polygon(points([(-.17,.38),(.17,.38),(.28,.51),(-.28,.51)]), color)
    draw.polygon(points([(-.35,.59),(.35,.59),(.52,.78),(-.52,.78)]), color)
  else:
    for side in (-1, 1):
      for t in (0, .333, .667, 1):
        a = side * .8 * t
        draw.line(points([(a,.92-.46*t),(a,-.01-.46*t),(a-side*.8,-.47-.46*t)]),
                  fill=color, width=5 if t in (0,1) else 2, joint="curve")
        draw.line(points([(0,.92-.93*t),(.8*side,.46-.93*t)]), fill=color, width=3)
    draw.line(points([(0,.92),(0,-.01),(.8,-.47)]), fill=accent, width=6)


def scene(title, size):
  w,h = size
  area = Image.new("RGB", size, "#10101a")
  d = ImageDraw.Draw(area)
  for i in range(-14,15):
    x = w//2+i*42
    d.line([(x,0),(x,h*.69),(x+i*36,h)], fill="#573e28", width=2)
  for y in [h*.69-i*42 for i in range(7)] + [h*.74,h*.82,h*.94]:
    d.line((0,y,w,y), fill="#573e28", width=2)
  if title in ("Trade Pending", "Trade Complete"):
    complete = title == "Trade Complete"
    left, right = ("#9972df", "#b6a2d2") if complete else ("#ffb433", LIGHT)
    icon = emblem("A", 74, left, right, INK)
    cx, cy = w//2, 65
    area.paste(icon, (cx-icon.width//2, cy-icon.height//2), icon)
    if complete:
      d.ellipse((cx-36, cy-36, cx+36, cy+36), INK, "#bf9cff", 5)
      d.line([(cx-21, cy), (cx-6, cy+15), (cx+22, cy-16)], "#bf9cff", 8, joint="curve")
  elif title == "Holo Trading" and TRADE_ICON != "original":
    icon = emblem(TRADE_ICON, h*.43, GOLD, LIGHT, INK)
    area.paste(icon, ((w-icon.width)//2,(h-icon.height)//2), icon)
  else:
    symbol(d,title,w//2,h//2,h*.43,GOLD,LIGHT)
  return area


def viewport(im, d, title, text):
  # The lower rail shares the same radius and tangent as the top elbow.
  d.rounded_rectangle((12,12,1187,269), 65, GOLD)
  d.rounded_rectangle((82,32,1167,249), 47, INK)
  d.rectangle((10,96,84,184), INK)
  d.rectangle((12,103,81,147), fill=ORANGE)
  d.rectangle((12,155,81,177), fill=LIGHT)
  d.rectangle((491,9,555,34), INK)
  d.rectangle((502,12,544,31), ORANGE)
  d.rectangle((362,246,486,272), INK)
  d.rectangle((374,250,475,269), "#bf9cff")
  window = scene(title,(551,205))
  mask = Image.new("L",window.size)
  ImageDraw.Draw(mask).rounded_rectangle((0,0,550,204),41,255)
  im.paste(window,(609,38),mask)
  border = "#bf9cff" if title == "Trade Complete" else GOLD
  d.rounded_rectangle((609,38,1159,242),41,outline=border,width=3)
  if title in ("Trade Pending", "Trade Complete"):
    complete = title == "Trade Complete"
    status = "Transfer Complete" if complete else "Transfer Pending"
    d.rounded_rectangle((628, 170, 1140, 231), 31, "#bf9cff" if complete else "#ffb433")
    text(im, 884, 197, status, 64, 464, INK)
    title = "Holo Trading"
  text(im,120,157,title,136,443,LIGHT,anchor="lm")
  d.rounded_rectangle((120,60,317,77),9,ORANGE)
  d.rounded_rectangle((328,60,438,77),9,GOLD)
  d.rounded_rectangle((449,60,482,77),9,LIGHT)
  d.rectangle((892,0,1112,34),INK)
  text(im,1002,18,OVERRIDE,33,202,GOLD)


def panorama(im, d, title, text):
  # The two dark wings keep text readable at narrow Discord display sizes.
  im.paste(scene(title, (746,282)), (227,0))
  for side in (1,-1):
    edge = [(0,0),(446,0),(373,282),(0,282)]
    d.polygon([(x if side==1 else 1199-x,y) for x,y in edge], fill=INK)
    a,b = (452,380) if side==1 else (747,819)
    d.line((a,4,b,278), fill=GOLD, width=5)
  for y in (14,254):
    d.rounded_rectangle((18,y,356,y+13),7,GOLD)
    d.rounded_rectangle((843,y,1181,y+13),7,GOLD)
  text(im,34,138,title,118,344,GOLD,anchor="lm")
  text(im,1002,140,OVERRIDE,55,314,LIGHT)
  for i,c in enumerate((ORANGE,GOLD,LIGHT)):
    x = 936+i*47
    d.rounded_rectangle((x,187,x+36,197),5,c)


def schematic(im, d, title, text):
  for x in range(0,1200,30):
    d.line((x,0,x,281),fill="#142539")
  for y in range(0,282,30):
    d.line((0,y,1199,y),fill="#142539")
  for a in range(0,360,6):
    u,v = cos(radians(a)), sin(radians(a))
    r = 114 if a%30 else 105
    d.line((216+u*r,141+v*r,216+u*122,141+v*122),fill=BLUE,width=3)
  if title == "Holo Trading" and TRADE_ICON != "original":
    icon = emblem(TRADE_ICON, 92, BLUE, LIGHT, INK)
    im.paste(icon, (216-icon.width//2,141-icon.height//2),icon)
  else:
    symbol(d,title,216,141,92,BLUE,LIGHT)
  d.rounded_rectangle((379,41,1171,242),48,INK,outline=BLUE,width=2)
  d.rounded_rectangle((407,29,707,51),11,GOLD)
  d.rounded_rectangle((719,29,785,51),11,ORANGE)
  d.rounded_rectangle((801,232,1144,252),10,BLUE)
  text(im,428,144,title,131,635,LIGHT,anchor="lm")
  d.rectangle((818,15,1126,64),INK)
  text(im,974,41,OVERRIDE,39,288,GOLD)
  for y in (89,135,181):
    d.rounded_rectangle((1084,y,1137,y+19),9,BLUE if y!=135 else GOLD)


STYLES = {"viewport": viewport, "panorama": panorama, "schematic": schematic}


def draw_banner(title, text, style=None):
  im = Image.new("RGB", (1200,282), INK)
  STYLES[style or STYLE](im, ImageDraw.Draw(im), title, text)
  return im
