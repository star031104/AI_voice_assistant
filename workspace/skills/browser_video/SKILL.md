---
name: browser_video
version: 1.0.0
description: Generic browser page and video understanding skill. Uses fast page metadata, accessibility text, captions, timestamps, and visible text before any screenshot or VLM. Use for video/page summaries, video companion chat, and current page understanding.
user-invocable: true
metadata:
  local_agent:
    generic: true
    execution_mode: prompt
    tools:
      - browser_page_context
      - browser_video_context
      - desktop_content_summary
      - screen_active_window_analyze
---

# Browser Video / Page Context Skill

This Skill helps the assistant understand browser pages and video pages in a fast, generic way.

## Design

Use the same layered approach as mature browser assistants:

1. Page/window metadata first: title, URL, process, active window.
2. Structured visible text / accessibility text second.
3. Video page context: title, description-like text, captions/transcript-like lines, timestamps, chapters, visible text.
4. Screenshot + VLM only when the user asks about the current frame, visual scene, image, UI layout, or when text context is insufficient.

## When to Use

Use this Skill when the user asks:

- summarize the current page
- what is this page/article/video about
- summarize the current video
- watch this video with me
- explain the current video/page based on available page text
- extract key points from a browser/video page

## Tool Guidance

- `browser_page_context`: first choice for page/article/web summary.
- `browser_video_context`: first choice for video/media-page summary and video companion chat.
- `desktop_content_summary`: fallback for non-browser document/window text.
- `screen_active_window_analyze`: only when the user asks about the current visible frame or page layout, or text context is insufficient.

## Safety and Privacy

- Do not claim to know hidden tabs, full browsing history, private data, or unavailable video frames.
- For video pages, say when an answer is based on title/page text/subtitles rather than direct visual frames.
- Do not automatically save page text, captions, or screenshots into long-term memory.
- Do not auto-click, auto-like, auto-comment, auto-purchase, or send messages.

## Response Style

- Be concise and conversational.
- Prefer key points and timestamps when available.
- If context is insufficient, suggest: “你可以让我分析当前窗口，我会用视觉模型看当前画面。”
