# Benchmarks (MEASURED)

All values measured on this PC by `bench/run.py` (250 ms sampling). VRAM in MiB, CPU as % of the whole machine (16 threads).

| Time | Scenario | Note | GPU VRAM used mean / max | Game VRAM max | GPU util % mean | Game CPU % mean | Game RAM MB max | Agent CPU % mean | Agent RAM MB max | Agent VRAM max | System RAM used MB mean | Capture FPS |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-11-26 16:38:32 | S0 | NOT idle: user playing Palworld (3.6 GB VRAM, ~32% CPU), Discord, Chrome open; game closed | 5503.75 / 5544.97 | - | 51.38 | - | - | 0.07 | 53.55 | 0.0 | 21562.29 | - |
| 2026-11-27 14:19:12 | S1 | warning screen, idle, fullscreen 1920x1080 | 2256.7 / 2320.63 | 735.38 | 41.04 | 9.44 | 1320.88 | 0.05 | 52.93 | 0.0 | 15482.81 | - |
| 2026-11-27 14:19:44 | S3 | warning screen + WGC capture | 2268.52 / 2268.62 | 694.88 | 45.3 | 10.02 | 1317.76 | 4.49 | 122.26 | 26.25 | 15511.09 | 54.0 |
| 2026-11-27 15:05:48 | S2 | in run, day 2 start, room idle | 2618.36 / 2621.84 | 1166.86 | 39.27 | 16.5 | 1796.22 | 0.05 | 52.92 | 0.0 | 16045.21 | - |
