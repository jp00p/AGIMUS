from collections import namedtuple


CollectionGridDimensions = namedtuple("CollectionGridDimensions", ["margin", "header_height", "footer_height", "row_height", "canvas_width"])
def _get_collection_grid_dimensions() -> CollectionGridDimensions:
  return CollectionGridDimensions(
    margin=6,
    header_height=265,
    footer_height=100,
    row_height=145,
    canvas_width=945
  )

CollectionGridLayout = namedtuple("CollectionGridLayout", ["badges_per_page", "badges_per_row", "init_x", "init_y"])
def _get_collection_grid_layout() -> CollectionGridLayout:
  return CollectionGridLayout(
    badges_per_page=30,
    badges_per_row=6,
    init_x=45,
    init_y=-140
  )

BadgeSlotDimensions = namedtuple("BadgeSlotDimensions", ["slot_width", "slot_height", "badge_width", "badge_height", "badge_padding", "thumbnail_width", "thumbnail_height"])
def _get_badge_slot_dimensions() -> BadgeSlotDimensions:
  return BadgeSlotDimensions(
    slot_width=280,
    slot_height=280,
    badge_width=200,
    badge_height=200,
    badge_padding=40,
    thumbnail_width=190,
    thumbnail_height=190
  )

CanvasRowDimensions = namedtuple("CanvasRowDimensions", ["row_width", "row_height", "row_margin", "offset", "bar_margin", "bar_x", "bar_w", "bar_h", "bar_y", "start_y"])
def _get_canvas_row_dimensions() -> CanvasRowDimensions:
  """
  Returns layout metrics for drawing a single badge row and its components.

  Returns:
    dict: A dictionary containing:
      - row_width (int): Total width of the row image.
      - row_height (int): Total height of the row image.
      - offset (int): Left margin where text and content begin.
      - bar_margin (int): Right padding after progress bar.
      - bar_x (int): X-coordinate where progress bar starts.
      - bar_w (int): Width of the progress bar.
      - bar_h (int): Height of the progress bar.
      - bar_y (int): Y-coordinate of the progress bar.
      - start_y (int): Y-position of the first row on the page image.
  """
  row_width = 850
  row_height = 140
  row_margin = 5
  offset = 125
  bar_margin = 20
  bar_x = offset
  bar_w = row_width - offset - bar_margin
  bar_h = 16
  bar_y = row_height - bar_h - 15
  start_y = 122

  return CanvasRowDimensions(
    row_width, row_height, row_margin, offset,
    bar_margin, bar_x, bar_w, bar_h, bar_y,
    start_y
  )
