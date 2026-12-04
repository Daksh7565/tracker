"""Run an ONNX model on whichever backend suits the machine.

Backends:
    ort-cuda  ONNX Runtime with CUDA (Colab, any NVIDIA GPU)
    ort-cpu   ONNX Runtime on the CPU
    ov-cpu    OpenVINO on the CPU (Intel laptops)
    ov-gpu    OpenVINO on an Intel integrated GPU

The same .onnx file works on all of them.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

BACKENDS = ("ort-cuda", "ort-cpu", "ov-cpu", "ov-gpu")


def resolve_backend(backend: str = "auto") -> str:
    """Turn "auto" into a concrete backend: NVIDIA GPU, else Intel GPU, else CPU.

    Order from the step 1 speed test (docs/results/step1-models.md): on the i5-1245U laptop the
    Intel GPU through OpenVINO was 3-6x faster than the CPU, and ONNX Runtime was the faster
    of the two CPU backends.
    """
    if backend != "auto":
        if backend not in BACKENDS:
            raise ValueError(f"unknown backend {backend!r}; choose from {BACKENDS} or 'auto'")
        return backend
    try:
        import onnxruntime as ort

        if "CUDAExecutionProvider" in ort.get_available_providers():
            return "ort-cuda"
    except ImportError:
        pass
    try:
        import openvino as ov

        if "GPU" in ov.Core().available_devices:
            return "ov-gpu"
    except ImportError:
        pass
    return "ort-cpu"


class OnnxModel:
    """One ONNX model with a single input and a single output, run on one backend."""

    def __init__(self, path: str | Path, backend: str = "auto") -> None:
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(f"{self.path} not found; run scripts/export_models.py first")
        self.backend = resolve_backend(backend)
        if self.backend.startswith("ort"):
            self._init_onnxruntime()
        else:
            self._init_openvino()

    def _init_onnxruntime(self) -> None:
        import onnxruntime as ort

        if self.backend == "ort-cuda":
            if hasattr(ort, "preload_dlls"):  # finds the CUDA/cuDNN libraries pip installed
                ort.preload_dlls()
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        else:
            providers = ["CPUExecutionProvider"]
        options = ort.SessionOptions()
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        session = ort.InferenceSession(str(self.path), sess_options=options, providers=providers)
        if self.backend == "ort-cuda" and "CUDAExecutionProvider" not in session.get_providers():
            raise RuntimeError("CUDA was requested but ONNX Runtime fell back to the CPU")
        model_input = session.get_inputs()[0]
        self.input_shape = tuple(model_input.shape)
        name = model_input.name
        self._run = lambda blob: session.run(None, {name: blob})[0]

    def _init_openvino(self) -> None:
        import openvino as ov

        device = "GPU" if self.backend == "ov-gpu" else "CPU"
        compiled = ov.Core().compile_model(str(self.path), device, {"PERFORMANCE_HINT": "LATENCY"})
        request = compiled.create_infer_request()
        self.input_shape = tuple(int(d) for d in compiled.input(0).shape)
        self._run = lambda blob: request.infer({0: blob})[0]

    def __call__(self, blob: np.ndarray) -> np.ndarray:
        return self._run(blob)
