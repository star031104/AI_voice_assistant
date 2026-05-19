---
name: screen_observer
version: 4.0.0
description: Generic screen and window understanding skill. Use it when the user asks about visible computer content, current activity, active window state, target window content, visible text, UI/page/document/code/image/video-frame understanding, or explicit screen observation.
user-invocable: true
metadata:
  local_agent:
    supports_tools: true
    vision_tools: true
    generic: true
    architecture: "Windows event driven OS metadata first; local fast interpreter for window switches; accessibility text second; vision on demand"
    tools:
      - desktop_active_window
      - desktop_context_summary
      - browser_page_context
      - browser_video_context
      - desktop_accessibility_text
      - desktop_content_summary
      - screen_capture
      - screen_read_text
      - screen_analyze
      - screen_active_window_analyze
      - screen_window_list
      - screen_window_capture
      - screen_window_analyze
      - screen_watch_start
      - screen_watch_stop
      - screen_watch_status
---

# Screen Observer Skill

This Skill describes how the Agent should use generic screen and window vision tools.

The core design is intentionally generic:

- fast desktop awareness is event-driven when available: Windows foreground/title-change events trigger OS-level metadata reads without screenshots;
- a local lightweight desktop interpreter can turn window metadata into quick generic prompts;
- when text is available through Windows accessibility/UI Automation, use it before screenshots;
- when the user asks for content-level understanding that metadata/accessibility cannot answer, the vision backend analyzes a screenshot and directly answers;
- concrete providers, model names, endpoints, prompts, and retention settings live in configuration files, not in this Skill;
- no application-specific behavior is hard-coded here.

## When to Use

Use this Skill when the user explicitly asks about visible computer content, for example:

- what am I doing now?
- what am I looking at?
- analyze the current screen
- analyze the current active window
- read visible text on the screen
- analyze a specific window by title keyword
- list open windows so the user can choose one
- explain a visible page, document, code editor, terminal, chart, image, video frame, or application UI
- suggest what to say based on visible communication/input context
- start, stop, or check a screen observation session

## When NOT to Use

Do not use this Skill when:

- the user is asking a general question unrelated to the visible screen or windows;
- the user did not ask you to inspect the screen/window and the proactive observer is not explicitly enabled;
- the user wants content from hidden windows, background tabs, private histories, or unavailable apps;
- the user asks you to click, type, submit, purchase, delete, send, or otherwise operate the computer automatically;
- the task requires privileged access outside the visible UI.

## Tool Selection

- `desktop_context_summary`: best for “what am I doing now?” because it reads the active window title/process without screenshots.
- `desktop_accessibility_text`: read visible/accessible text from the active window when the app exposes it.
- `desktop_content_summary`: summarize current window/page/document text using OS/Accessibility first; use this before screenshots for article/page/document summary requests.
- `screen_active_window_analyze`: use only when the user asks to understand visible content that metadata/accessibility cannot reliably answer.
- `screen_analyze`: analyze the currently visible screen.
- `screen_read_text`: ask the vision backend to directly read visible text. It does not use OCR or a second text-model pass.
- `screen_window_list`: list visible windows when the target window is unclear.
- `screen_window_analyze`: analyze a target window by title keyword.
- `screen_window_capture`: only capture a target window when the user asks for a screenshot/capture.
- `screen_watch_start`: start explicit background observation.
- `screen_watch_stop`: stop background observation.
- `screen_watch_status`: summarize the latest observation state.

## Observation Architecture

Desktop and screen tools should follow this flow:

1. For current-activity questions, read OS-level active-window metadata first. Do not screenshot.
2. For page/article/document/text-summary questions, try accessibility/UI Automation text before screenshots.
3. For content-level questions that need visual layout, images, videos, screenshots, or inaccessible UI, capture only the current/target window when possible.
4. Send that image to the configured vision backend.
5. Let the vision backend directly answer the user's visual question.
6. Use full-screen capture only when the user explicitly asks for the whole screen.

This keeps fast desktop awareness lightweight while using vision only for visible content that OS metadata cannot know.

## Proactive Observation Rules

If proactive window-switch observation is enabled by configuration:

1. Prefer Windows foreground/title-change events over polling when available.
2. For simple window switches, use OS metadata plus the fast local desktop interpreter; do not screenshot or call the vision model.
3. Keep comments short and lightweight.
4. Do not repeatedly comment on the same window.
5. Do not infer hidden content or application-internal data.
6. Do not issue commands or perform actions.

## Privacy and Safety Rules

1. Do not silently start long-running observation unless the configuration/user has enabled it.
2. Analyze only what is visible in the captured image.
3. Do not claim to see background windows, hidden tabs, full histories, full conversations, or content outside the image.
4. For communication/input contexts, only suggest or draft wording; never claim a message was sent.
5. For dynamic media or games, state that the judgment is based on the current frame/recent visible frame.
6. Do not write screenshots or sensitive visible text into long-term memory unless the user explicitly asks.
7. If the vision backend is disabled, unavailable, or missing a key, say so clearly.

## Response Style

- Answer in the user's language.
- Be concise and conversational.
- Separate “what I can see” from “what you might do next” when useful.
- Do not expose internal JSON, file paths, raw screenshots, or provider details unless the user asks for debugging information.
