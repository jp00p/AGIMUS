"""Full-size, lossless Crystalix frame cache. Badge labels and Prestige frames are drawn afterward."""
import asyncio
from contextvars import ContextVar
from hashlib import sha256
import json
from pathlib import Path
import random
from tempfile import NamedTemporaryFile

import numpy as np
from PIL import Image, ImageOps


# Reserve the global version for changes to the composition pipeline.
VERSION = "crystalix-1"
EFFECT_REVISIONS = {"shimmer_flux": "omega_v2"}
ORDER = {1: 0, 2: 1, 4: 2, 5: 2, 6: 2, 3: 3}
_render_slots = asyncio.Semaphore(2)
_python = ContextVar("effect_python", default=random)
_numpy = ContextVar("effect_numpy", default=np.random)
_seed = ContextVar("effect_seed", default=None)


def python_rng():
  return _python.get()


def numpy_rng():
  return _numpy.get()


def generator():
  return np.random.default_rng(_seed.get())


def effect_cache_key(effect):
  """Version individual effects consistently in standalone and combined renders."""
  revision = EFFECT_REVISIONS.get(effect)
  return f"{effect}_{revision}" if revision else effect


def _compose(image, badge, stages, registry, seed):
  py = _python.set(random.Random(seed))
  numeric = _numpy.set(np.random.RandomState(seed))
  entropy = _seed.set(seed)
  try:
    frames = [image.copy().convert("RGBA")]
    for _, rank, effect in stages:
      if effect not in registry:
        raise ValueError(f"Unknown Crystalix effect {effect}")
      handler = registry[effect]
      processed = []
      for frame in frames:
        result = handler(frame, badge)
        processed.extend(result if isinstance(result, list) else [result])
      # Borders and some animations expand the canvas. Fit the entire
      # transparent layer before passing it to fixed-size animation handlers.
      if rank in (2, 4, 5):
        processed = [ImageOps.pad(f.convert("RGBA"), image.size, method=Image.Resampling.LANCZOS)
                     if f.size != image.size else f for f in processed]
      if not processed or any(f.size != image.size for f in processed):
        raise ValueError(f"Invalid Crystalix frame dimensions from {effect}")
      frames = [f.convert("RGBA") for f in processed]
    return frames
  finally:
    _python.reset(py)
    _numpy.reset(numeric)
    _seed.reset(entropy)


def _render(image, badge, spec, registry, directory):
  stages = sorted(json.loads(spec), key=lambda p: ORDER[p[1]])
  ranks = {rank for _, rank, _ in stages}
  if (not 2 <= len(stages) <= 4 or len(ranks) != len(stages)
      or len({ident for ident, _, _ in stages}) != len(stages)
      or (max(ranks) >= 5 and not ranks <= {1, 2, max(ranks)})):
    raise ValueError("Invalid Crystalix effect sequence")
  if stages[-1][2] == "transparency_starfield":
    # Apply the glass surface after tinting, then composite the starfield under each finished frame.
    ident, rank, _ = stages.pop()
    index = 1 if stages[0][1] == 1 else 0
    stages.insert(index, (ident, 1, "aluminum_surface"))
    stages.append((ident, rank, "aluminum_background"))
  # Include the expanded stages so only affected combinations need a fresh cache entry.
  cache_stages = [(ident, rank, effect_cache_key(effect)) for ident, rank, effect in stages]
  identity = [VERSION, badge["badge_info_id"], image.size, cache_stages]
  digest = sha256(json.dumps(identity).encode() + image.convert("RGBA").tobytes()).hexdigest()
  path = Path(directory) / "crystalix" / f"{digest}.npz"
  if path.exists():
    with np.load(path, allow_pickle=False) as data:
      frames = [Image.fromarray(frame) for frame in data["frames"]]
  else:
    frames = _compose(image, badge, stages, registry, int(digest[:8], 16))
    path.parent.mkdir(parents=True, exist_ok=True)
    # A frame array preserves identical hold frames and partial alpha exactly.
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
      tmp = Path(temp.name)
      try:
        np.savez_compressed(temp, frames=np.stack([np.asarray(f) for f in frames]))
        temp.close()
        tmp.replace(path)
      finally:
        tmp.unlink(missing_ok=True)
  return frames[0] if len(frames) == 1 else frames


async def render(image, badge, spec, registry, directory):
  async with _render_slots:
    return await asyncio.to_thread(_render, image, badge, spec, registry, directory)
