"""Exclude the unused audio backend from the graphics-only frozen application.

UnityPy's export package eagerly imports its audio converter even when exporting
sprites. Supply an explicit unsupported-operation boundary instead of bundling
or downloading FMOD. This hook applies only to the frozen installer process.
"""
import sys
import types


def unsupported_audio(*args, **kwargs):
    raise NotImplementedError("Landscape Framework Installer supports graphics only; audio conversion is unavailable.")


if getattr(sys, "frozen", False):
    module = types.ModuleType("fmod_toolkit")
    module.raw_to_wav = unsupported_audio
    sys.modules["fmod_toolkit"] = module
