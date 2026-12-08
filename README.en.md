# MIRA — Voice-First Personal AI Assistant

*[Türkçe](README.md)*

Mira is a personal desktop assistant that listens to you, speaks Turkish, controls your Windows PC and your Android phone, and can see your screen. The easiest start is a free **Google Gemini** key ([aistudio.google.com](https://aistudio.google.com/apikey)); to run offline, use a **local model** on your PC with Ollama. Claude, OpenAI, Groq, OpenRouter, DeepSeek, Mistral, xAI and any OpenAI-compatible endpoint also work.

> **Language note:** Mira starts in Turkish. Switch the web UI to English in **Settings → Dil / Language**, and Mira then replies, listens and speaks in English too. The setup wizard, the Android app, Gemini Live voice chat and most documentation are still in Turkish, and so are most code comments. Contributions that add other languages are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

> **Current version: 0.9.1-beta (public beta).** Downloads, the Android APK and release notes: **[Releases](https://github.com/KaizenDew/mira/releases)**. New in this version: English UI and replies, keys and memory encrypted on disk, slow-model hint and update notice ([full changelog](CHANGELOG.md)). If something breaks, open an issue and attach `data/logs/mira.log` (it contains no keys).

## Features
- **Voice and text:** say *"Hey Mira"* (offline wake word on PC and phone) and get spoken answers sentence by sentence. Live conversation mode lets you keep talking without repeating the wake word; with a Gemini key it uses Gemini Live.
- **PC control:** open apps, volume and per-app volume, brightness, windows, media keys, clipboard, files and PDFs, system status.
- **Phone control:** the Android app works like a voice assistant: media volume, ringer mode, Do Not Disturb, brightness, screen timeout, flashlight, music playback, alarms and timers, camera, find my phone, opening apps and settings panels (Wi-Fi, Bluetooth and so on; Android lets the user flip those switches), message drafts and calls with confirmation.
- **Sees the screen:** *"look at my screen, what is this error?"*, or watch the screen live during a Gemini Live session.
- **Memory:** notes, reminders, long-term facts it learns from conversations, summaries of past chats. Passwords and card numbers are never stored.
- **Google:** Gmail (drafts, sending with confirmation), Calendar, Contacts, Drive backups.
- **Spotify and YouTube:** play songs, playlists and liked songs through the Spotify Web API or the desktop app.
- **Its own browser:** searches the web, reads pages, clicks links, and opens the best result on your screen.
- **Skills:** teach it in chat (*"when I say movie time, set volume to 60%"*) and it repeats the steps when you say the phrase.
- **Hand-off between devices:** *"send this to my phone"* moves the playing music or open page.
- **Your own plugins:** drop a single Python file into `eklentiler/` to add a tool, e.g. "mc aç" opens Minecraft and joins your last world. See [eklentiler/README.md](eklentiler/README.md).
- **New abilities through MCP:** connect existing MCP servers (the same ones Claude Desktop and Cursor use: files, GitHub, smart home…) by adding them to `data/mcp.json`. No code needed; their tools ask for approval by default. See [MCP.md](MCP.md) (English summary at the bottom).
- **English or Turkish:** pick the language in Settings; replies, speech recognition and the voice follow it.
- **Encrypted at rest:** API keys and service tokens are encrypted with Windows DPAPI, and memory, chat history and logs with Windows EFS (Pro/Enterprise/Education editions). See [GIZLILIK.md](GIZLILIK.md).
- **Slow-model hint and update notice:** the UI tells you when your model is slow or keeps failing and suggests a faster one you have configured, and shows a small note when a new Mira version is out (`MIRA_UPDATE_CHECK=0` turns it off).
- **Balanced safety:** safe actions run automatically; risky ones (PowerShell, writing files, closing apps, sending mail, calling) ask for approval first.

## Requirements
- **Windows 10 or 11.** PC control (audio, windows, Spotify app, clipboard) relies on Windows APIs, so Mira currently runs only on Windows.
- Python 3.12 and Node.js LTS (the installer sets them up with `winget`).
- An AI model: a free Gemini key from [aistudio.google.com](https://aistudio.google.com/apikey), or a local model with [Ollama](https://ollama.com/download).
- Optional: Android 10+ phone for the phone app.

## Quick install
1. `git clone https://github.com/KaizenDew/mira.git`
2. Double-click **`Kur.bat`**. It installs Python/Node if missing, creates `.venv`, installs pinned packages (`requirements.txt` with `constraints.txt`), builds the web UI, then opens a step-by-step terminal setup wizard (AI key with a live check, voice, city, Google, Spotify, phone, backup, start with Windows; every step can be skipped with Enter), adds a desktop shortcut and starts Mira.
3. Your browser opens the **Mira HUD** at `http://127.0.0.1:8765`. The web UI starts in Turkish; to switch it to English, open **Settings** (gear icon, top right) and pick **English** under **Dil / Language** at the top. The choice is saved in the browser. With English selected, Mira replies in English, listens for English voice commands and reads aloud with a multilingual English voice.

Run `Kur.bat` again to update, and `Ayarla.bat` to change settings later (the wizard is in Turkish). Manual setup: `.\setup.ps1`, fill in `.env` (see `.env.example`), then `.\start.ps1`.

The Android app is built from source with `.\android\build.ps1`; see [android/README.md](android/README.md). Each install signs the APK with its own key, and the phone updates itself from your PC afterwards.

## Security
Mira can run PowerShell, write files, send mail and control your phone, so treat access to it like access to your computer.
- The web UI listens on `127.0.0.1:8765` and only accepts WebSocket connections and state-changing requests from its own origin, so other websites open in your browser cannot drive it. The `Host` header is checked against DNS rebinding.
- The only port opened to your home network is the HTTPS `LAN_HTTPS_PORT` (default `8766`) for the phone. Every request from outside the PC must present `MIRA_ACCESS_KEY` (phone) or a session opened with Mira's password (remote browser).
- For access from outside your home, use Cloudflare Tunnel as described in [UZAK-ERISIM.md](UZAK-ERISIM.md). Do not forward ports on your router. Use a long random access key and a unique password.
- Keep `SECURITY_MODE=balanced` so risky actions always ask for approval. `autonomous` turns approvals off.
- MCP servers are programs that run with your permissions; only add ones you trust. Their tools ask for approval and their output is never treated as instructions.
- Report vulnerabilities privately, not in public issues: see [SECURITY.md](SECURITY.md).
- What stays on your PC and what is sent to which service (AI provider, speech, search): see [GIZLILIK.md](GIZLILIK.md) (English summary at the bottom).

## Third-party services and their limits
Some features rely on other companies' services, which Mira does not control and which may change, be rate limited or shut down:
- **Turkish voice (`edge-tts`)** uses Microsoft Edge's read-aloud service through an **unofficial** method. If it stops working, switch to Gemini voices, ElevenLabs (`ELEVENLABS_API_KEY`) or your own TTS server (`LOCAL_TTS_URL`) in Settings.
- **Web search (`ddgs`)** reads DuckDuckGo results without an official API and may be throttled under heavy use.
- **AI providers' free tiers** (Gemini, Groq) have daily or per-minute limits. Mira falls back to the next provider, so adding more than one key helps.
- **Google** (Gmail, Calendar, Drive...): you create your own Google Cloud project and OAuth client (`GOOGLE_CLIENT_ID`). While the project is in "Testing", add your account as a *test user*. Google then asks you to reconnect **every 7 days**. The "Google hasn't verified this app" screen is expected: the app is your own project.
- **Spotify**: you create your own Spotify developer app (`SPOTIFY_CLIENT_ID`). In development mode you may need to add your account as a user.

## Development
```powershell
.\.venv\Scripts\pytest -q
.\.venv\Scripts\ruff check .
cd web; npm test; npm run build
```
- Python server: `mira/` (FastAPI). The LLM tool loop lives in `mira/brain.py`.
- Tool definitions: `mira/tools/schemas/` (one file per topic); risk classes in `mira/tools/schemas/__init__.py` (`TOOL_RISK`); implementations are registered in `mira/tools/__init__.py`.
- Web HUD: `web/` (React + Vite). `npm run dev` serves it on `:5173` with hot reload.
- Android app: `android/` (Kotlin, Jetpack Compose, offline Vosk wake word).
- CI (GitHub Actions) runs pytest, ruff, the web tests and the Android unit tests on every push.

See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request, and [CHANGELOG.md](CHANGELOG.md) for notable changes.

## License
[MIT](LICENSE).
