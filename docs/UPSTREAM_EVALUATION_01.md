# Upstream evaluation 01 — 2026-12-03

Codex Desktop installed (user screenshot shows local computer mode and permission prompts). CLI not yet verified.

## Shortlist (README and manifest review, not runtime or security audit)
- https://github.com/CursorTouch/Windows-MCP — MIT, Windows 10/11, screenshots, UIA, mouse movement duration, keyboard, window operations. Current pyproject requires Python >=3.14; existing user Python 3.12.4 should not be replaced. Broad tools include filesystem, registry and PowerShell; restrict access and review telemetry before use.
- https://github.com/BenjaminTia/guide-cursor — MIT, Python >=3.10, Tk overlay, JSON commands, optional speech via edge-tts/ffplay. Small young project; test DPI, click-through and shutdown. Avoid speech/network in first test.
- https://github.com/Almanex/FlowGuide — recording and UIA overlays; reference pending license/code review.
- https://github.com/microsoft/OmniParser — visual parsing fallback; defer until Resolve UIA test, verify model licenses and hardware.

## Next step
Use installed Codex Desktop in local mode, clone only our repo into a dedicated folder, read docs, inspect versions and report. Do not install dependencies, configure MCP, move mouse or capture screens yet. Then review pinned upstream code and test Guide Cursor in isolated test window; Windows-MCP only after separate permission and isolated Python environment. No direct ordinary-chat-to-local bridge verified. Candidate choices are provisional. No runtime tests performed.
