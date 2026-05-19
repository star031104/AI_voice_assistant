"""Screen observer subsystem.

The screen subsystem is deliberately isolated from the main Agent runtime:
- one-shot capture / VLM analysis tools are safe and explicit;
- continuous watching must be explicitly started by the user;
- screenshots are kept in cache only, with short retention and no automatic long-term storage;
- current screen understanding is VLM-only and does not use local OCR engines.
"""

from app.screen.capture import capture_screen
from app.screen.analyzer import analyze_screen
from app.screen.vlm import read_visible_text_with_vlm

__all__ = ["capture_screen", "analyze_screen", "read_visible_text_with_vlm"]
