import asyncio
import os

import discord
from PIL import Image

from rendering.animation_cache import (
  get_cached_crystal_replicator_animation_path,
  save_cached_crystal_replicator_animation,
)
from rendering.encoding import encode_webp


# __________              .__  .__               __
# \______   \ ____ ______ |  | |__| ____ _____ _/  |_  ___________
#  |       _// __ \\____ \|  | |  |/ ___\\__  \\   __\/  _ \_  __ \
#  |    |   \  ___/|  |_> >  |_|  \  \___ / __ \|  | (  <_> )  | \/
#  |____|_  /\___  >   __/|____/__|\___  >____  /__|  \____/|__|
#         \/     \/|__|                \/     \/
async def generate_crystal_replicator_confirmation_frames(crystal, replicator_type='standard'):
  # Purposeful 3 second delay to build suspense (cached replicator webps return very quickly once generated)...
  await asyncio.sleep(3)

  replicator_confirmation_filename = f"{replicator_type}-crystal_materialization_{crystal['crystal_name']}.webp"

  cached_path = get_cached_crystal_replicator_animation_path(crystal['crystal_name'], replicator_type)
  if cached_path:
    return discord.File(cached_path, filename=replicator_confirmation_filename), replicator_confirmation_filename

  def _sync_build_replicator():
    fps = 12
    duration_seconds = 5
    num_frames = fps * duration_seconds
    start_fade_frame = int(0.5 * fps)
    end_hold_duration = int(1.0 * fps)
    fade_duration = num_frames - start_fade_frame - end_hold_duration
    effect_start_frame = start_fade_frame + 6
    fade_out_frames = 6

    baseline_width, baseline_height = 256, 256
    cropped_align_x = 40
    cropped_align_y_bottom = 90 - 50 + 25 + 10 + baseline_height

    crystal_templates_dir = "./images/templates/crystals"
    base_bg = Image.open(f"{crystal_templates_dir}/{replicator_type}-replicator.png").convert("RGBA")
    icon = Image.open(f"{crystal_templates_dir}/icons/{crystal['icon']}").convert("RGBA")

    bbox = icon.getbbox()
    cropped = icon.crop(bbox)

    x = base_bg.width // 2 - baseline_width // 2 + cropped_align_x + (baseline_width - cropped.width) // 2
    y = cropped_align_y_bottom - cropped.height
    crystal_pos = (x, y)

    effect_dir = f"{crystal_templates_dir}/replicator_effect/"
    effect_filenames = sorted(os.listdir(effect_dir))
    shifted_effect_position = (base_bg.width // 2 - 300 // 2 + 50, 100)
    effect_total_frames = len(effect_filenames)

    frames = []
    for i in range(num_frames):
      frame = base_bg.copy()

      # Crystal fade-in
      if i >= start_fade_frame:
        fade_progress = min(1.0, (i - start_fade_frame) / fade_duration)
        crystal_temp = cropped.copy()
        alpha_mask = crystal_temp.split()[3].point(lambda p: int(p * fade_progress))
        crystal_temp.putalpha(alpha_mask)

        overlay = Image.new("RGBA", frame.size)
        overlay.paste(crystal_temp, crystal_pos, crystal_temp)
        frame = Image.alpha_composite(frame, overlay)

      # Materialization Effect
      effect_index = i - effect_start_frame
      if 0 <= effect_index < effect_total_frames:
        effect_path = os.path.join(effect_dir, effect_filenames[effect_index])
        effect = Image.open(effect_path).convert("RGBA")

        if effect_index >= effect_total_frames - fade_out_frames:
          frame_pos = effect_index - (effect_total_frames - fade_out_frames)
          linear_alpha = 1.0 - (frame_pos / (fade_out_frames - 1))
          faded_effect = effect.copy()
          alpha = faded_effect.split()[3].point(lambda p: int(p * linear_alpha))
          faded_effect.putalpha(alpha)
          effect = faded_effect

        overlay = Image.new("RGBA", frame.size)
        overlay.paste(effect, shifted_effect_position, effect)
        frame = Image.alpha_composite(frame, overlay)

      frames.append(frame)

    # Final crystal-only hold
    for _ in range(fps):
      frame = base_bg.copy()
      crystal_temp = cropped.copy()
      crystal_temp.putalpha(crystal_temp.split()[3])
      overlay = Image.new("RGBA", frame.size)
      overlay.paste(crystal_temp, crystal_pos, crystal_temp)
      frame = Image.alpha_composite(frame, overlay)
      frames.append(frame)

    return frames

  # Off-load CPU-heavy build
  loop = asyncio.get_running_loop()
  frames = await loop.run_in_executor(None, _sync_build_replicator)
  # Encode with async helper
  webp_buf = await encode_webp(frames)
  # Cache the result
  await save_cached_crystal_replicator_animation(webp_buf, crystal['crystal_name'], replicator_type)
  # Return Discord file and filename
  return discord.File(webp_buf, filename=replicator_confirmation_filename), replicator_confirmation_filename
