"""Stage recovering Holos around Sickbay's diagnostic arch and biobeds."""
import numpy as np
from PIL import Image

from . import recovery_scene as scene
from .recovery_scene import Position


# The near blanket hangs below the mattress on the aisle side of the bed.
BED = (
  (1040, 867), (1040, 736), (1147, 735), (1136, 635), (1130, 622), (1134, 611),
  (1133, 587), (1137, 579), (1150, 574), (1200, 566), (1300, 560),
  (1321, 560), (1342, 565), (1525, 548), (1531, 541), (1541, 536),
)
SCANNER = (
  (90, 696), (125, 654), (125, 596), (134, 592), (134, 575), (184, 562),
  (184, 547), (224, 507), (210, 490), (240, 466), (251, 479), (287, 448),
  (309, 433), (310, 423), (349, 416), (427, 413), (451, 418), (452, 432),
  (510, 434), (547, 469), (557, 466), (579, 489), (567, 500), (599, 518),
  (600, 647), (650, 867),
)

# Open space under the rail, on either side of the blanket and pedestal.
UNDER_BED = (
  ((1040, 736), (1147, 736), (1241, 706), (1254, 794), (1347, 778),
   (1294, 867), (1040, 867)),
  ((1365, 867), (1442, 763), (1487, 754), (1482, 721), (1496, 715),
   (1541, 761), (1541, 867)),
)
# The far wall is visible between the scanner arch and the sloped mattress.
ARCH = (
  ((247, 534), (299, 484), (366, 484), (266, 564), (247, 559)),
)

# Scale standing crew against the mattress surface at each depth, independently
# of the scanner arch, floating devices and poses resting on the deck.
PLACES = (
  Position(1290, 781, 475, 448, 96, BED, shadow=True, openings=UNDER_BED, blur=.3, hover_unit=590),
  Position(318, 679, 390, 330, 124, SCANNER, openings=ARCH, blur=.52, hover_unit=468),
  Position(776, 846, 568, 546, 55, shadow=True, hover_unit=752),
)


def floor(count):
  if count <= 1:
    return (PLACES[2]._replace(standing=752),) if count else ()
  # Keep low silhouettes clear of both biobeds even when the whole cast is seated.
  centers = ((654, 806), (976, 839)) if count == 2 else ((621, 813), (857, 841), (1093, 799))
  width = 318 if count == 2 else 238
  return tuple(Position(cx, deck, deck - 127, width, 78, shadow=True) for cx, deck in centers)


def sickbay_light(guest, index, left, top):
  rim, x, y = scene.light_field(guest, left, top, (10, 8, 9)[index], (-1, -1, 1)[index])
  # Overhead strips and warm biobed rails illuminate opposite edges of the crew.
  panel = (1160, 152, 815)[index]
  key = np.clip((680 - y) / 460, 0, 1) * np.clip(1 - abs(x - panel) / 740, .35, 1)
  if index == 0:
    bounce = np.clip(1 - abs(y - 576) / 211, 0, 1) ** 2
    tint = (93, 71, 53)
  elif index == 1:
    bounce = np.clip(1 - abs(y - 438) / 146, 0, 1) ** 2
    tint = (54, 74, 84)
  else:
    bounce = np.clip((y - 536) / 210, 0, 1)
    tint = (16, 42, 41)
  guest = scene.shade(guest, rim, key, bounce, tint, highlight=(92, 85, 83))
  if index < 2:
    # The light strips are screened by the bed frame below the mattress.
    cutoff = (612, 450)[index]
    shade = np.clip((y - cutoff) / 68, 0, 1)
    pixels = np.array(guest)
    pixels[:, :, :3] = pixels[:, :, :3] * (1 - .38 * shade[:, :, None])
    guest = Image.fromarray(pixels)
  return guest


def render(keys, sprite):
  return scene.render(keys, sprite, "sickbay.png", PLACES, floor, sickbay_light)
