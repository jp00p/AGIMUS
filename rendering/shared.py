import io

import discord
from PIL import Image


BEEP_BOOPS = [
  "... beep boop beep ...",
  ". boop boop .",
  ".. boop boop ba boop ..",
  "... beep BOOP boop BEEP ...",
  ". BEEP BEEP BEEP .",
  ".. BOOP beep BOOP BOOP ..",
  ".. beep ba beep boop ba boop ..",
  "...  ..... BEEP .....  ...",
  ".. BOOP beep BOOP ..",
  "... BooOOOOoooOOoOoOooooooP ...",
  ".. beep BEEEEP beep (boop) ..",
  ".... beep-beep ba-boop-boop ....",
  ". BOOP .",
  ".. beep ba-da boop ..",
]

def paginate(data_list, items_per_page):
  for i in range(0, len(data_list), items_per_page):
    yield data_list[i:i + items_per_page], (i // items_per_page) + 1

def normalize_frame_stacks(row_stacks):
  max_len = max(len(stack) for stack in row_stacks)
  return [
    [frames[i % len(frames)] for i in range(max_len)]
    for frames in row_stacks
  ]



def buffer_image_to_discord_file(image: Image.Image, filename: str) -> discord.File:
  buf = io.BytesIO()
  image.save(buf, format="PNG")
  buf.seek(0)
  return discord.File(buf, filename=filename)
