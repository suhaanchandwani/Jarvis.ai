# Jarvis

Jarvis is a voice-first macOS assistant for Apple Silicon. Its native SwiftUI overlay and menu-bar widget let you speak commands or type them. Jarvis can answer questions, open apps and websites, control Apple Music, and perform supported actions in WhatsApp and other Mac apps.

## Voice architecture

```mermaid
flowchart LR
    mic["Mac microphone"] --> buffer["Python mic buffer<br/>PortAudio callback, queue and pre-roll"]
    buffer -->|"Level samples"| menu["SwiftUI menu-bar mic meter"]
    buffer -->|"Hey Jarvis or push-to-talk"| whisper["MLX Whisper<br/>large-v3-turbo"]
    whisper -->|"Transcript"| router["Context and intent router<br/>Brain.respond and intent.handle"]
    typed["Typed request"] --> router
    context["Recent conversation and<br/>optional captured screen text"] --> router
    router -->|"Conversation or tool selection"| qwen["Local Ollama<br/>Qwen 2.5 7B"]
    router -->|"Recognized Mac command"| bridge["macOS action tools<br/>Accessibility and AppleScript bridges"]
    qwen -->|"Supported tool call"| bridge
    bridge -->|"Action result"| response["Spoken response preparation<br/>Jarvis.deliver"]
    qwen -->|"Answer"| response
    response --> kokoro["Local Kokoro TTS"]
    response --> overlay["SwiftUI overlay"]
    kokoro --> speakers["Mac audio output"]
```

[The Python capture loop](jarvis/audio.py) owns the microphone buffer and sends level samples to the menu bar. [The coordinator](main.py) passes captured speech to [MLX Whisper](jarvis/stt.py). [The router](jarvis/brain.py) handles recognized commands through [the intent parser](jarvis/intent.py) and uses Qwen for conversation and model-selected tools. [The tool registry](jarvis/tools.py) dispatches Mac actions and returns their results for display and [Kokoro speech](jarvis/tts.py).
