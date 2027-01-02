"""Wan CPU shadow probe: feasibility maths, procedural stays primary.

Lokesh's direction (2027-01-02): test Wan on CPU in shadow at Rs0,
with the procedural engine remaining the primary/production path.
This module is the bounded, honest version of that test:

- Documented Wan2.1-T2V-1.3B facts (Apache-2.0): 480p, 81 frames,
  8.19 GB VRAM in the project's consumer-GPU configuration, roughly
  4 minutes for a 5-second 480p clip on an RTX 4090.  The full
  checkpoint (transformer + umT5 text encoder + VAE) is ~17.6 GB.
- CPU cost is estimated from first principles, not vibes: DiT FLOPs
  ~= 2 * params * latent_tokens * steps * (2 if CFG else 1), with
  latent tokens after Wan-VAE compression (temporal /4, spatial /8)
  and patchification (/2 per spatial axis).  Runtime divides by a
  *measured* CPU GFLOPS figure, derated for attention/memory-bound
  work that a dense matmul benchmark flatters.
- Three tiers are assessed: a micro probe (does it run at all), a
  small probe (is motion visible), and the production-shaped clip.
  A tier is only ``within_budget`` when measured throughput, RAM,
  disk and the wall-clock cap all pass; missing measurements fail
  closed as ``measure_first``, never as feasible.

Report-only and shadow-only: never renders, uploads, approves or
sets ``publisher_eligible``.  ``primary_engine`` is always
``"procedural"``; promotion of any Wan output still has to clear
``shadow_scorecard.evaluate_shadow`` (>=5 paired same-brief samples,
Rs0, Lokesh-approved sample) plus every existing publication gate.
Native Wan 1.3B output is 480p landscape, so it also does not meet
the 1080x1920 Shorts spec without an unproven crop/upscale step.
"""

from __future__ import annotations

import math

# Documented Wan2.1-T2V-1.3B figures (see module docstring).
TRANSFORMER_PARAMS = 1.3e9
CHECKPOINT_GB = 17.6
DOCUMENTED_VRAM_GB = 8.19
RTX4090_BASELINE_S = 231.0  # ~4 min, 5 s 480p clip, unquantised

# Free GitHub-hosted runner envelope (standard Linux runner).
RUNNER_RAM_GB = 16.0
RUNNER_JOB_LIMIT_MIN = 360.0
DEFAULT_MAX_WALL_MIN = 330.0  # headroom under the 6 h job limit
MIN_RAM_GB = 14.0  # sequential offload of fp16 weights; peak unmeasured
MIN_DISK_GB = 25.0  # checkpoint + environment + probe output
DERATING = 0.6  # matmul GFLOPS -> effective DiT throughput

TIERS = {
    "micro_probe": {"frames": 17, "width": 448, "height": 256,
                    "steps": 10, "cfg": False},
    "small_probe": {"frames": 33, "width": 640, "height": 368,
                    "steps": 20, "cfg": True},
    "production_clip": {"frames": 81, "width": 832, "height": 480,
                        "steps": 50, "cfg": True},
}


def latent_tokens(frames: int, width: int, height: int) -> int:
    """DiT token count after VAE compression + patchification."""
    if frames < 1 or width < 16 or height < 16:
        raise ValueError("frames>=1 and width/height>=16 required")
    temporal = (frames - 1) // 4 + 1
    return temporal * (height // 16) * (width // 16)


def dit_flops(frames: int, width: int, height: int, steps: int,
              cfg: bool) -> float:
    if steps < 1:
        raise ValueError("steps>=1 required")
    passes = 2 if cfg else 1
    return (2.0 * TRANSFORMER_PARAMS
            * latent_tokens(frames, width, height) * steps * passes)


def estimate_runtime_s(flops: float, measured_cpu_gflops,
                       derating: float = DERATING):
    """Seconds at measured throughput, or None if unmeasured."""
    if (isinstance(measured_cpu_gflops, bool)
            or not isinstance(measured_cpu_gflops, (int, float))
            or not math.isfinite(measured_cpu_gflops)
            or measured_cpu_gflops <= 0):
        return None
    return flops / (measured_cpu_gflops * 1e9 * derating)


def _tier_report(name, cfg, measured_cpu_gflops, max_wall_min):
    flops = dit_flops(cfg["frames"], cfg["width"], cfg["height"],
                      cfg["steps"], cfg["cfg"])
    runtime_s = estimate_runtime_s(flops, measured_cpu_gflops)
    return {
        "tier": name,
        **cfg,
        "latent_tokens": latent_tokens(cfg["frames"], cfg["width"],
                                       cfg["height"]),
        "dit_tflops": round(flops / 1e12, 2),
        "estimated_runtime_min": (round(runtime_s / 60.0, 1)
                                  if runtime_s is not None else None),
        "within_wall_budget": (runtime_s is not None
                               and runtime_s <= max_wall_min * 60.0),
    }


def assess_wan_cpu_shadow(*, measured_cpu_gflops=None,
                          ram_gb=None, disk_free_gb=None,
                          max_wall_min=DEFAULT_MAX_WALL_MIN,
                          cost_inr=0) -> dict:
    """Assess Wan-on-CPU tiers; procedural primary, shadow only."""
    blockers = []
    if cost_inr != 0:
        blockers.append("cost_not_zero_inr")
    if estimate_runtime_s(1.0, measured_cpu_gflops) is None:
        blockers.append("cpu_throughput_unmeasured")
    if not isinstance(ram_gb, (int, float)) or isinstance(ram_gb, bool):
        blockers.append("ram_unmeasured")
    elif ram_gb < MIN_RAM_GB:
        blockers.append(f"ram_{ram_gb}gb_below_{MIN_RAM_GB}gb_minimum")
    if (not isinstance(disk_free_gb, (int, float))
            or isinstance(disk_free_gb, bool)):
        blockers.append("disk_unmeasured")
    elif disk_free_gb < MIN_DISK_GB:
        blockers.append(
            f"disk_{disk_free_gb}gb_below_{MIN_DISK_GB}gb_minimum")
    if max_wall_min > RUNNER_JOB_LIMIT_MIN:
        blockers.append("wall_budget_exceeds_runner_job_limit")

    tiers = {name: _tier_report(name, cfg, measured_cpu_gflops,
                                max_wall_min)
             for name, cfg in TIERS.items()}
    env_ok = not blockers
    for tier in tiers.values():
        tier["within_budget"] = bool(env_ok
                                     and tier["within_wall_budget"])

    if blockers:
        verdict = "measure_first" if any(
            b.endswith("unmeasured") for b in blockers) else "blocked"
    elif tiers["production_clip"]["within_budget"]:
        verdict = "production_tier_within_budget_shadow_only"
    elif tiers["small_probe"]["within_budget"]:
        verdict = "small_probe_only"
    elif tiers["micro_probe"]["within_budget"]:
        verdict = "micro_probe_only"
    else:
        verdict = "infeasible_on_this_cpu"

    return {
        "report_only": True,
        "shadow_only": True,
        "primary_engine": "procedural",
        "publisher_eligible": False,
        "promotion_ready": False,
        "promotion_path": "shadow_scorecard.evaluate_shadow",
        "model": "Wan2.1-T2V-1.3B",
        "license": "Apache-2.0",
        "checkpoint_gb": CHECKPOINT_GB,
        "documented_vram_gb": DOCUMENTED_VRAM_GB,
        "native_output": "480p landscape; 1080x1920 Shorts spec "
                         "needs unproven crop/upscale",
        "measured_cpu_gflops": measured_cpu_gflops,
        "derating": DERATING,
        "max_wall_min": max_wall_min,
        "tiers": tiers,
        "blockers": blockers,
        "verdict": verdict,
    }
