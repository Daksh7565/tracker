# Step 1 results: models and speed

Tested 2026-12-04 on the development laptop (Intel i5-1245U, Intel UHD Graphics, 16 GB RAM), on battery power. Colab GPU numbers are still to come (see the end).

**Summary:** our ONNX pipeline gives the same results as Ultralytics. The laptop's Intel GPU runs the `s` models at about 16 fps, above the 10 fps target. Phones need the `s` model or larger, and overhead camera angles hide phones.

## 1. Our pipeline matches Ultralytics

`scripts/check_models.py` runs the same `.onnx` file through our pre/post-processing and through Ultralytics, on one frame from each of 5 clips, and matches every detection.

| Backend | Precision | Result |
|---|---|---|
| ONNX Runtime CPU (`ort-cpu`) | FP32 | All people, objects and body points identical (< 0.01 px) for n, s and m |
| OpenVINO CPU (`ov-cpu`) | FP32 | Identical (< 0.01 px) for n, s and m |
| OpenVINO Intel GPU (`ov-gpu`) | FP16 | Same detections; boxes and body points move about 1 px (up to 10–15 px on blurred or half-hidden points); an object near the 0.25 cutoff can drop out |

The FP16 differences are rounding. On a 1920-px frame they are under 1% of the width, far below the shoulder-width scale our activity rules work at.

## 2. Phones need at least the `s` model

The clip shows a woman holding a phone to her ear (clip 8449543). Cell-phone scores at 5 points in the clip; the cutoff is 0.25:

| Model | 10% | 30% | 50% | 70% | 90% | Phone found |
|---|---|---|---|---|---|---|
| yolo11n | 0.27 | 0.15 | none | 0.15 | none | 1 of 5 |
| yolo11s | 0.55 | 0.50 | 0.52 | 0.46 | 0.52 | 5 of 5 |
| yolo11m | 0.55 | 0.69 | 0.62 | 0.71 | 0.74 | 5 of 5, also the phone lying on the desk |

`m` also gave cleaner laptop boxes (0.90, no duplicates) than `n` (0.25–0.71, with duplicates).

## 3. Speed on the laptop (on battery)

Full pipeline = pose model every frame + object model every 2nd frame. Medians over 30 frames of a 1920×1080 clip.

| Size | ONNX Runtime CPU | OpenVINO CPU | OpenVINO Intel GPU |
|---|---|---|---|
| n | 9.2 fps | 6.9 fps | 27.7 fps |
| s | 3.9 fps | 2.1 fps | **15.9 fps** |
| m | 1.5 fps | 1.2 fps | 5.7 fps |

- The Intel GPU is 3–6× faster than the CPU, so `auto` now picks it on this laptop.
- On the CPU, ONNX Runtime beat OpenVINO, so it is the CPU fallback.
- These are on-battery numbers, so expect higher on the charger. Some CPU rows ran alongside other work and are noisy. The full table is in `outputs/benchmark-laptop-on-battery.md` (not committed).

**What this means:** the laptop alone can be the phase 1 worker with the `s` models at about 16 fps, or with `m` at about 5 fps. Colab is no longer required for phase 1 testing; it remains useful for the larger models.

## 4. Real CCTV-style footage (iStock previews, 768×432)

| Clip | What happened |
|---|---|
| Overhead "CAM 1" office (2226585003) | Both people found. The standing man's phone at his ear was **not** detected: from above, his head and hand hide it. Body points from straight above are rough. |
| Wide overhead office (1289002194) | The 5 people near the desk were found. About 8 people in the background (40–60 px tall) were **missed**. |

**For the live-camera phase:**
- Mount cameras at an angle, front or side, around head height to 45° down. Don't point them straight down.
- Use at least 1080p.
- If distant desks still matter, run the model at a larger input size (960 or 1280 px), at a speed cost.

## Not done yet

- **Colab T4 speed and check.** Push this step to GitHub, then run `notebooks/colab_benchmark.ipynb`.
- **Laptop on the charger.** Re-run with `worker\.venv\Scripts\python scripts\benchmark.py --label laptop-on-charger`.
