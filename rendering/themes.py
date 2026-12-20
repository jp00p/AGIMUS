from collections import namedtuple

from queries.badge_colors import db_get_user_badge_page_color_preference
from services.badges.prestige import PRESTIGE_THEMES


# ___________.__                          .__
# \__    ___/|  |__   ____   _____   ____ |__| ____    ____
#   |    |   |  |  \_/ __ \ /     \_/ __ \|  |/    \  / ___\
#   |    |   |   Y  \  ___/|  Y Y  \  ___/|  |   |  \/ /_/  >
#   |____|   |___|  /\___  >__|_|  /\___  >__|___|  /\___  /
#                 \/     \/      \/     \/        \//_____/
async def get_theme_preference(user_id, theme_type):
  preference = await db_get_user_badge_page_color_preference(user_id, theme_type)
  return preference or "green"


ThemeColors = namedtuple("ThemeColors", ("primary", "highlight", "darker_primary", "darker_highlight"))
def get_theme_colors(theme: str):
  """
  Returns (primary_color, highlight_color) based on the user's theme.
  Values are RGBA tuples.
  """
  colors = THEME_TO_RGBS.get(theme, THEME_TO_RGBS['green'])
  primary = colors['primary']
  highlight = colors['highlight']

  darker_primary = tuple(
    int(channel * 0.65) if index < 3 else channel
    for index, channel in enumerate(primary)
  )

  darker_highlight = tuple(
    int(channel * 0.85) if index < 3 else channel
    for index, channel in enumerate(highlight)
  )

  return ThemeColors(primary, highlight, darker_primary, darker_highlight)

THEME_TO_RGBS = {
  'orange': {
    'primary': (152, 85, 39),
    'highlight': (186, 111, 59)
  },
  'purple': {
    'primary': (59, 17, 96),
    'highlight': (87, 64, 183)
  },
  'teal': {
    'primary': (22, 96, 109),
    'highlight': (71, 170, 177)
  },
  'green': { # Default if not explicit
    'primary': (6, 102, 25),
    'highlight': (84, 177, 69)
  },

  # Special Themes
  'gold': { # Used for Trade images
    'primary': (213, 172, 91),
    'highlight': (255, 215, 0)
  },

  # Prestige Themes
  "nebula": {
    "primary": PRESTIGE_THEMES[1]["primary"],
    "highlight": PRESTIGE_THEMES[1]["highlight"]
  },
  "galaxy": {
    "primary": PRESTIGE_THEMES[2]["primary"],
    "highlight": PRESTIGE_THEMES[2]["highlight"]
  },
  "supernova": {
    "primary": PRESTIGE_THEMES[3]["primary"],
    "highlight": PRESTIGE_THEMES[3]["highlight"]
  },
  "cascade": {
    "primary": PRESTIGE_THEMES[4]["primary"],
    "highlight": PRESTIGE_THEMES[4]["highlight"]
  },
  "nexus": {
    "primary": PRESTIGE_THEMES[5]["primary"],
    "highlight": PRESTIGE_THEMES[5]["highlight"]
  },
  "transcendence": {
    "primary": PRESTIGE_THEMES[6]["primary"],
    "highlight": PRESTIGE_THEMES[6]["highlight"]
  }
}
