# ALEX — Real-Time Voice Assistant for Windows

ALEX is a real-time, voice-first desktop assistant for Windows, built on the **Google Gemini Live API**. You talk to it naturally; it listens continuously over your microphone, answers with a native-audio voice, and uses tool calling to act on your computer — opening apps, controlling media, sending messages, browsing the web, and working with your files.

## Features

- **Real-time voice conversation** — bidirectional audio streaming with Gemini Live (`gemini-2.5-flash-native-audio`), with interruption support and a selectable voice.
- **Calendar & reminders** — opens your calendar, creates and tracks local reminders, and can give a scheduled morning briefing.
- **Messaging** — Telegram (via a Telethon user session or the Telegram Web fallback) and WhatsApp Web, with a local contact book for resolving names to recipients.
- **Remote control** — an optional Telegram bot lets you send commands to ALEX from your phone.
- **Browser control** — open sites, search the web and YouTube, and drive Chrome (tabs, navigation) through Selenium.
- **Media** — play/pause/next/previous for whatever is playing (Spotify, YouTube, other players), system volume control, and optional Spotify Web API integration.
- **File system tools** — find, open, create, move and organize files and folders in known locations (Desktop, Documents, Downloads, …).
- **System & desktop** — launch applications, manage windows, report battery/CPU/RAM/disk, and run safe shell commands.
- **Vision** — analyze the current screen or the webcam feed with Gemini, plus OCR for on-screen text.
- **Extras** — weather, currency rates, web research, YouTube channel stats, and a built-in coding agent that can scaffold and run small projects.

## Tech Stack

- **Python 3.12** (PyAudio does not yet ship wheels for newer versions)
- **asyncio** for concurrent audio capture, playback and tool execution
- **PyAudio** for low-latency microphone input and speaker output
- **Google Gemini Live API** via the `google-genai` SDK
- Tkinter UI, `pycaw` / `comtypes` for Windows audio, Selenium, Telethon, OpenCV, `mss`, `pytesseract`
- `python-dotenv` for configuration

## Installation

### Prerequisites

- Windows 10 or 11
- Python 3.12 (check "Add Python to PATH" during installation)
- A Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey)
- Optional: Google Chrome (browser and messaging automation), Tesseract OCR (on-screen text reading)

### Steps

1. **Clone the repository**

   ```bash
   git clone https://github.com/SuleymanKadamov/alex-voice-assistant.git
   cd alex-voice-assistant
   ```

2. **Run the setup script** — creates a virtual environment, installs dependencies, creates `.env`, and installs the bundled fonts:

   ```bat
   setup.bat
   ```

   Or set it up manually:

   ```bash
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   copy .env.example .env
   copy config\api_keys.example.json config\api_keys.json
   ```

3. **Configure your keys** — open `.env` and set at least:

   ```env
   GEMINI_API_KEY=your-key-here
   ```

   Every other variable in `.env.example` is optional and enables a specific integration (Telegram, Spotify, YouTube). Run `TELEGRAM_BOT_KUR.bat`, `TELEGRAM_HESAP_KUR.bat` or `SPOTIFY_KUR.bat` to set those up; they write their values into `.env` for you.

4. **Start ALEX**

   ```bat
   BASLAT.bat
   ```

   or `python main.py` from the activated virtual environment.

## Configuration

| File | Purpose | Committed |
| --- | --- | --- |
| `.env` | API keys, tokens and session secrets | No |
| `.env.example` | Template listing every supported variable | Yes |
| `config/api_keys.json` | Non-secret preferences (voice, channel handle, morning brief time) | No |
| `memory/*.json` | Local memory, contacts and reminders | No |

Secrets are only read from environment variables, so you can also set them in your system environment instead of using `.env`.

## Security Notes

- Never commit `.env`, Telegram session strings, or OAuth tokens; `.gitignore` already excludes them.
- ALEX can control your desktop, send messages and run commands. Run it only on your own machine and review the tools it exposes in `tool_defs.py`.
