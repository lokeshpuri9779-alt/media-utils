# Wan CPU shadow probe (procedural primary)

Direction (Lokesh, 2027-01-02): test Wan on CPU in shadow at ₹0;
the procedural engine stays primary. Nothing Wan-side publishes.

## Documented model facts

- Wan2.1-T2V-1.3B, Apache-2.0, 480p landscape, 81 frames (~5 s).
- Project-documented consumer-GPU config: 8.19 GB VRAM; ~4 min per
  5 s 480p clip on an RTX 4090, unquantised.
- Full checkpoint (transformer + umT5 text encoder + VAE) ~17.6 GB.
- Native output does not meet the 1080×1920 Shorts spec; crop/
  upscale quality is unproven.

## Feasibility maths (`astra_v2/wan_cpu_shadow.py`)

DiT FLOPs ≈ 2 × 1.3B params × latent tokens × steps × CFG passes.
Latent tokens: temporal /4, spatial /16 (VAE /8 × patch /2).

| Tier | Shape | Steps/CFG | DiT TFLOPs |
| --- | --- | --- | --- |
| micro_probe | 17f 448×256 | 10, no CFG | ~58 |
| small_probe | 33f 640×368 | 20, CFG | ~861 |
| production_clip | 81f 832×480 | 50, CFG | ~8,500 |

Runtime = FLOPs / (measured CPU GFLOPS × 0.6 derating). Measured
reference: the Muse VM managed ~3.5 GFLOPS fp32 matmul on
2027-01-02 — production tier would take weeks there. Even at an
optimistic 100 GFLOPS runner-class CPU, the production clip is
~39 hours, far beyond the 6 h free-runner job limit; only the
micro probe (~16 min) and small probe (~4 h) fit the 330 min cap.

## Verdict and next step

- Procedural remains primary; Wan CPU is **not** a production path
  on free CPU runners. A micro probe on a GitHub runner is the
  largest honest ₹0 test, and only to measure real throughput/RAM —
  its output is not publishable quality evidence.
- Any future Wan sample still needs ≥5 paired same-brief samples
  through `shadow_scorecard.evaluate_shadow`, ₹0 verified, a
  Lokesh-approved sample, and every existing publication gate.
- Revisit only if a free GPU route appears or a much smaller/
  quantised model changes the FLOPs by an order of magnitude.
