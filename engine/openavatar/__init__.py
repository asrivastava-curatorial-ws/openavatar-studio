"""OpenAvatar Studio engine: listens, looks things up, answers and speaks."""

import os as _os

__version__ = "1.0.0"
APP_NAME = "OpenAvatar Studio"

# ONNX Runtime reports usage to Microsoft unless told not to. Nothing leaves this PC without the curator's choice.
_os.environ["ORT_DISABLE_TELEMETRY"] = "1"
_os.environ.setdefault("DO_NOT_TRACK", "1")
