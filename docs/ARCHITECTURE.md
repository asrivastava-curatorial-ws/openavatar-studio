# How it works

```mermaid
flowchart LR
  subgraph display [Display: a web page on a screen, tablet or headset]
    mic[Microphone<br/>echo removed] --> ws1[(WebSocket)]
    ws2[(WebSocket)] --> play[Speaker, lips,<br/>gestures, captions]
  end
  subgraph engine [Engine: Python, on the PC]
    vad[Silero VAD] --> stt[Listening<br/>Nemotron, Omnilingual]
    stt --> turn[Has the visitor<br/>finished?]
    turn --> find[Search in<br/>your documents]
    find --> llm[Answering model<br/>Ollama or cloud]
    llm --> cut[First clause<br/>as early as possible]
    cut --> tts[Voice]
    tts --> lips[Mouth shapes]
  end
  ws1 --> vad
  lips --> ws2
```

| Folder | What is in it |
|---|---|
| `engine/` | the engine: FastAPI, ONNX Runtime, sherpa-onnx, SQLite |
| `ui/` | the Studio and the display: TypeScript, Preact, three.js |
| `desktop/` | the desktop apps: `main.js` is the Studio, `runner.js` the Runner, `animator.js` the Animator, `common.js` what they share |
| `board/` | the program for motor boards, an Arduino sketch |
| `packs/` | characters and voices that ship with the app |
| `tools/` | scripts that made the characters, the Kannada voice and the cloning server |

**Why Electron and not Tauri?** Avatars need fast WebGL, and conversations need echo cancellation from the browser. The web view that Tauri uses on Linux offers neither reliably. The engine does not depend on Electron: `openavatar serve --open` runs everything in an ordinary browser.

**Why no PyTorch?** Every speech model runs through ONNX Runtime or C++. The installers stay small, start in seconds, and leave the graphics card to the answering model.

## Studio and Runner

Both start the same engine. The variable `OPENAVATAR_APP=runner` gives it other folders, another set of routes and another start page.

- A **project file** (`.oav`) is a zip: `project.json` with checksums, the documents' text and vectors, prepared answers and their sound, characters, cloned voices, and the Kannada and Assamese voices. `engine/openavatar/project.py` writes and reads it.
- The Runner keeps every opened version as a small Studio of its own, with a database. What is set on the kiosk is in one file, `runner.json`, and is laid over the project's settings when they are read. So a new version changes everything that nobody has touched on the kiosk, and nothing else (`engine/openavatar/runner/core.py`).
- `runner.js` asks the engine which windows to open (`GET /api/runner/shell`) and tells it which monitors there are. The engine answers with a line on its output when something changes: `SHELL apply`, `start`, `identify` or `quit`.
- On Wayland, a program may not choose its monitor. The Runner therefore runs through XWayland.
- For pairing, both sides stretch the code with scrypt and exchange proofs that include the Runner's TLS key. Later connections trust that key alone.

## The Animator

```mermaid
flowchart LR
  d[Display<br/>works out all movements] -- 50 a second --> e[Engine of the Studio<br/>or Runner] --> a[Animator's engine<br/>movements to motor positions]
  a --> b[Board: Arduino, Pico, ...] --> m[Motors]
  a --> s[Shows, eye contact,<br/>hand movements]
```

It is the same engine with `OPENAVATAR_APP=animator`. Speech and language models are not loaded and not installed with it.

- **Movements.** `engine/openavatar/animator/signals.py` lists what an avatar can move, 50 numbers in all: angles for joints, 0 to 1 for lips, lids and fingers, and what is happening, for example that the avatar listens. `ui/src/avatars/body.ts` reads the angles from any skeleton.
- **Finding each other.** A running Studio or Runner leaves a small file, `running.json`, in its settings folder, readable only by the same user. The Animator reads it. For another PC it uses the display's link and remembers that PC's key.
- **Lips and sound.** Every motor has a delay. The display sends the mouth ahead of time by the delay of the slowest mouth motor plus 40 ms, and speech starts that much later. Faster motors get their orders later. `rig.py` has no threads and no hardware, so all of this is tested as arithmetic.
- **Motors.** A motor has calibration points and ends. `drive.py` works out new positions fifty times a second and gives them to one thread for each board. All ways of stopping end there.
- **The board** gets positions in microseconds, with a checksum. It knows the ends of every motor and stops by itself when it hears nothing for half a second. The orders are listed at the top of `board/OpenAvatarBoard/OpenAvatarBoard.ino`.
- **Shows** are folders with `show.json`, `motion.bin` (50 rows a second, one 16-bit number for each movement) and `sound.wav`. The page on the figure's PC plays the sound and reports when it is heard; the engine takes the movements from that clock.

A figure of your own kind: follow `/ws/figure/ID` with `{"type": "hello", "token": "...", "lead": 0}` as the first message and you get the same movements, as `{"type": "motion", "t": seconds, "v": [50 numbers]}`.

## Where the time goes

The wait is counted from the visitor's last sound to the avatar's first sound.

| Step | What is done to shorten it |
|---|---|
| Listening | Text is written while the visitor speaks (English, Hindi), so little is left to do at the end. Kannada is recognised in one go after the question. |
| Waiting for the end | 0.3 s of silence is enough when wording and melody sound finished, up to 1.15 s when they do not. |
| Drafting | The answer is started after 0.22 s of silence, before the wait is over, and thrown away if the visitor goes on. |
| Search | Runs in milliseconds. The best passages are given to a local model while the visitor is still talking, so it has read them already. |
| Thinking | Only the first few words are needed; the rest streams in behind. |
| Voice | The first clause is spoken on its own. The Kannada voice hands out its first second while it works on the rest of the sentence. Greetings and prepared answers come from a cache. |

If an answer still takes longer than 2.2 seconds, the avatar says "Let me think", once.

`openavatar doctor --speed` measures these steps on your PC. **Questions** shows the wait of every real answer, and `?debug` in the display's address shows it live.

## A conversation

1. The browser sends 16 kHz sound in packets of 32 ms.
2. A voice detector opens an "ear". The recogniser runs beside it, so listening never waits.
3. When it is quiet, two judges decide whether the question is finished: the words ("how heavy is the" is not) and the melody (Smart Turn, English and Hindi).
4. Names are repaired: a recogniser writes "harrogate engine", the documents say "Harrowgate", and both sound alike.
5. The search combines words (SQLite FTS5) and meaning (BGE-M3). Follow-up questions are searched together with the question before them.
6. The model gets its instructions, the last three turns, the passages, the time of day and the question. If it is not sure, it starts with a mark; the avatar then says so and the question is listed for you.
7. Each clause becomes speech, mouth shapes and gestures, and is sent to the display.
8. When a visitor speaks while the avatar is talking, the voice drops. What is heard is compared with what the avatar just said. If it is an echo, the avatar goes on; if it is a person, it stops and listens.

## The live connection

`wss://PC:8766/ws/stage/ID`, or `ws://127.0.0.1:8765/ws/stage/ID` on the PC itself. The first message must be `{"type": "hello", "token": "..."}`.

| To the engine | |
|---|---|
| binary | sound, 16-bit, 16 kHz, one channel |
| `{"type": "listen", "on": true}` | open or close the ear |
| `{"type": "text", "text": "..."}` | a typed question |
| `{"type": "lang", "lang": "kn"}` | change the language |
| `{"type": "greet"}`, `{"type": "interrupt"}`, `{"type": "reset"}` | what they say |
| `{"type": "played", "id": 7, "state": "start"}` | a piece of speech has started (or `end`) |

| From the engine | |
|---|---|
| `ready` | settings of the display and the avatar |
| `state` | `idle`, `listening`, `hearing`, `thinking`, `speaking` |
| `partial`, `final` | what was heard so far, and the question |
| binary | speech: 4 bytes with the length of the header, the header as JSON (text, mouth shapes, gestures), then 16-bit sound at 24 kHz |
| `sources` | document and page of the answer |
| `stop`, `duck` | be quiet; lower the voice |
| `metrics` | the time each step took |

This is enough to write a display of your own, for example in Godot or Unity. `ui/src/common/protocol.ts` has all fields.
