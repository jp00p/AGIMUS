"""Composite resting crew into the 1541 x 867 Ten Forward set."""
import numpy as np

from . import recovery_scene as scene
from .recovery_scene import Position


# Screen coordinates at the source resolution, nearest position first.
# Each contour traces only furniture in front of its respective guest.
CHAIRS = (
  (780, 600), (869, 612), (883, 614), (963, 708), (1010, 682),
  (1056, 657), (1084, 645), (1112, 638), (1140, 635), (1161, 636),
  (1180, 641), (1194, 649), (1204, 661), (1210, 679), (1211, 695),
  (1207, 712), (1167, 836), (1227, 806), (1284, 780), (1327, 765),
  (1367, 758), (1400, 757), (1424, 760), (1442, 765), (1463, 775),
  (1480, 790), (1490, 806), (1496, 827), (1495, 847), (1490, 867),
)
BAR = (
  (0, 483), (247, 489), (279, 496), (278, 477), (287, 477),
  (291, 485), (292, 476), (306, 475), (307, 501), (373, 513),
  (393, 505), (410, 501), (424, 501), (436, 505), (443, 513), (444, 528),
  (500, 540), (519, 526), (540, 520), (558, 520), (571, 523),
  (579, 531), (582, 542), (580, 555), (650, 570),
)
AISLE = (
  (580, 555), (637, 566), (658, 553), (681, 546), (700, 546), (718, 552),
  (726, 564), (727, 582), (774, 591), (774, 566), (781, 564), (786, 577),
  (791, 565), (811, 564), (817, 588), (845, 580), (873, 578), (899, 580),
  (918, 589), (929, 601), (937, 620), (933, 641), (927, 654), (963, 708),
  (1010, 682),
)


PLACES = (
  Position(1140, 1112, 885, 674, 116, CHAIRS),
  Position(350, 808, 614, 510, 85, BAR, blur=.45),
  Position(849, 561, 325, 266, 182, AISLE, shadow=True, blur=.62),
)


def floor(count):
  aisle = PLACES[2] if count < 3 else PLACES[2]._replace(center=839, width=200)
  return (aisle, Position(1330, 695, 459, 298, 170, shadow=True, blur=.35),
          Position(1054, 638, 397, 213, 170, shadow=True, blur=.45))[:count]


def lounge_light(guest, index, left, top):
  """Light the silhouette in room coordinates without changing its transparency."""
  rim, x, y = scene.light_field(guest, left, top, (14, 10, 5)[index], (-1, 1, 1)[index])
  if index == 0:
    # Overhead light from the left, blue spill from the step on the right.
    key = np.clip((1350 - x) / 450, 0, 1) * np.clip((795 - y) / 530, 0, 1)
    bounce = np.clip((y - 435) / 370, 0, 1) * np.clip((x - 965) / 360, 0, 1)
    tint = (20, 58, 89)
  elif index == 1:
    # The bar top glows from below, with a softer highlight from the wall panel.
    key = np.clip((x - 170) / 330, 0, 1) * np.clip((600 - y) / 300, 0, 1)
    bounce = np.clip(1 - (493 + .19 * (x - 270) - y) / 155, 0, 1) ** 2
    tint = (84, 72, 64)
  else:
    # The guest in the aisle stands just below the ceiling fixture.
    key = np.clip((555 - y) / 320, 0, 1)
    bounce = np.clip((y - 455) / 122, 0, 1)
    tint = (14, 22, 35)

  return scene.shade(guest, rim, key, bounce, tint)


def render(keys, sprite):
  return scene.render(keys, sprite, "ten_forward.png", PLACES, floor, lounge_light)
