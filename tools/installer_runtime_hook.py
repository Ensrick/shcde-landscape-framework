"""Exclude the unused audio decoder from the frozen local importer.

UnityPy's export package eagerly imports its audio converter even when exporting
sprites. Raw audio and existing playable encodings are imported directly without
this converter. Keep FSB banks as source data instead of bundling/downloading
FMOD. This hook applies only to the frozen installer process.
"""
import sys
import types


def unsupported_audio(*args, **kwargs):
    raise NotImplementedError("FSB audio decoding is unavailable. Audio source import preserves the original payload without decoding.")


if getattr(sys, "frozen", False):
    module = types.ModuleType("fmod_toolkit")
    module.raw_to_wav = unsupported_audio
    sys.modules["fmod_toolkit"] = module
