from common.config_utils import config
from utils.check_user_access import user_check


INHERITED = {
  "zed_ops clear_recovery": "zed_ops grant_crystal_buffer_patterns",
  "zed_ops trigger_checkpoint": "zed_ops grant_crystal_buffer_patterns",
  "zed_ops complete_mission": "zed_ops grant_crystal_buffer_patterns",
  "zed_ops set_xp": "zed_ops set_bonus_xp",
  "zed_ops set_level_up_mentions": "zed_ops set_bonus_xp",
  "zed_ops grant_tuvix_orchids": "zed_ops grant_crystal_buffer_patterns",
  "zed_ops grant_random_holos": "zed_ops grant_holo",
  "zed_ops grant_holo": "zed_ops grant_crystal_buffer_patterns",
  "zed_ops grant_holo_enhancements": "zed_ops grant_crystal_buffer_patterns",
  "zed_ops remove_holo": "zed_ops grant_crystal_buffer_patterns",
  "zed_ops inspect_holo": "zed_ops grant_crystal_buffer_patterns",
  "zed_ops holo_history": "zed_ops grant_crystal_buffer_patterns",
}


def permitted(command, actor):
  policies = config["commands"]
  if command in ("zed_ops trigger_checkpoint", "zed_ops clear_recovery") and command not in policies:
    command = "zed_ops complete_mission"
  if command == "zed_ops grant_random_holos" and command not in policies:
    command = "zed_ops grant_holo"
  fallback = INHERITED[command]
  policy = policies.get(command, policies.get(fallback, {}))
  return policy.get("enabled", True) and actor in (policy.get("allowed_user_ids") or [])


async def authorized(ctx):
  command = str(ctx.command)
  if command not in INHERITED:
    return await user_check(ctx)
  if (ctx.guild or command == "zed_ops grant_tuvix_orchids") and permitted(command, ctx.author.id):
    return True
  await ctx.respond("That command is restricted.", ephemeral=True)
  return False
