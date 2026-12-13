import discord
from discord import ui


def _matches_component(item, component):
  if component is None or item.type != component.type:
    return False
  if getattr(item, "custom_id", None) != getattr(component, "custom_id", None):
    return False

  if isinstance(item, ui.Section):
    if (item.accessory is None) != (component.accessory is None):
      return False
    if item.accessory and not _matches_component(item.accessory, component.accessory):
      return False

  if isinstance(item, ui.ActionRow):
    return _matches_layout(item.children, component.components)
  if isinstance(item, (ui.Container, ui.Section)):
    return _matches_layout(item.items, component.components)
  return True


def _matches_layout(items, components):
  return len(items) == len(components) and all(
    _matches_component(item, component)
    for item, component in zip(items, components)
  )


def install_view_refresh_guard():
  if discord.__version__ != "2.8.1":
    return

  refresh = ui.DesignerView._refresh

  def refresh_matching_layout(view, components):
    # Gateway edits can describe an earlier screen. Pycord 2.8.1 refreshes
    # nested items by position, so validate the whole tree before mutating it.
    if _matches_layout(view.children, components):
      refresh(view, components)

  ui.DesignerView._refresh = refresh_matching_layout
