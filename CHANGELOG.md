# Changes

## 1.3.1 (December 2026)

Studio, Runner and Animator for **Windows and macOS**:

- Set-up programs for Windows 10 and 11, and disk images for Macs with Apple's and with Intel processors. The same pages, projects, figures and models files as on Linux; files can be carried between all three systems
- Commands such as `openavatar doctor` on Windows and macOS as well
- Answers on the PC itself with Ollama for Windows and for macOS, which the Studio downloads like the rest. On Macs with Apple's processor, their memory counts as graphics memory when a model is recommended
- The projects folder is closed to other people who use the same Windows PC, as on Linux
- When a program is closed, or crashes, nothing of it stays behind on any system

For everybody who builds it:

- GitHub builds all three programs for Linux, Windows and macOS from one tag, installs and starts every package on the system it is for, and drafts one release
- `scripts/build.sh` works on all three systems, and makes the Windows packages on Linux too
- The versions of all libraries are fixed, with checksums
- `scripts/version.py` raises the version everywhere

Corrected:

- Imports and exports kept their temporary files open until the program was closed
- A models file for another system is opened; the programs that do not fit are left out
- Rights that other people had been given on the projects folder itself, on Windows, are taken away too, not only those that come from the drive
- If another program already listens at the usual port, ours take the next free one on Windows and macOS as well
- A cable or adapter that cannot run at the speed chosen for the motors is named as the reason, instead of "not connected"

Version 1.3.0 was only tried out on GitHub and never released.

## 1.2.0 (December 2026)

**OpenAvatar Animator**, a third app: a physical figure does what the avatar does, at the same moment.

- Follows the display of the Studio or the Runner on the same PC by itself, or one on another PC by its link: jaw, lips, eyes, eyelids, brows, head, body, arms and hands
- Speech starts a moment later while a figure follows, so that motors and sound meet
- Ready motor set-ups for Sir M. Visvesvaraya and Jonaki, each as a table test with one Arduino and as a full figure, with wiring plan and parts list
- Boards: Arduino Uno, Nano and Mega, Raspberry Pi Pico, ESP32, with servo boards PCA9685; Pololu Maestro; Feetech and Dynamixel motors on a data line; DMX and Art-Net; own controllers over OSC. The program for the Arduinos and the Pico is installed with one click
- Setting up each motor by hand with the real figure in view, also from a tablet; ends that are never passed
- Emergency stop on every page, with the space bar and with a button on the figure; gentle start; motors go to rest by themselves when the PC or a cable fails
- Shows: recorded from the avatar, made from a sound recording, or acted before a webcam; played at set times, by a push button, or when somebody comes
- Eye contact with visitors through a webcam, lights that show when the avatar listens, and a count of how much each motor has worked

In the Studio and the Runner:

- Displays show when a figure follows them
- Setting or removing the PIN signs out all other devices at once, but no longer the PC on which it is done

## 1.1.0 (December 2026)

**OpenAvatar Runner**, a small second app for the PCs in the gallery:

- The Studio's new page **Publish** writes displays, avatars, voices and documents into one project file; the Runner plays it
- Settings of its own on every kiosk: monitors, picture, microphone, speaker, engines, opening hours, PIN. They stay when a new version comes, and the version before is kept
- Several displays at once, one for each monitor; a part of a monitor for LED walls; one picture across all monitors
- Pairing with the Studio: send new versions and missing models over the network, fetch what visitors asked, or let the kiosk show a display that runs on the Studio's PC
- A models file for kiosks without internet
- Displays that are dark outside the opening hours

Also new, in both apps:

- 3D screens and projectors: side by side, top and bottom, or red and cyan
- Corners that straighten the picture of a tilted projector, and a test picture
- Displays take over most changes without a break in the conversation
- The keys 1 to 9 choose the language, for buttons beside a hologram
- Both installers are smaller, because copies of libraries that nothing used are gone

## 1.0.0 (December 2026)

First release.

- Spoken conversations in English, Hindi, Kannada and Assamese, with pauses, interruptions and echo handled
- Two ready-made examples: Sir M. Visvesvaraya, and the receptionist of Science City, Guwahati
- Answers from PDF, Word, PowerPoint, Excel, web and text files, with the page shown; prepared answers; a list of questions that need one
- Local answers with Gemma 4 or Qwen 3.5 through Ollama; cloud services as an option or a backup
- Ready-made voices, and voice cloning with a permission record
- Voices from old recordings: hum, crackle and hiss are taken out, the clearest part is found, the words are written down
- 3D characters, talking photos, illustrated people and robots; six 3D characters; your own models as GLB, VRM, FBX, OBJ, PLY or STL, with skeleton and mouth made where they are missing
- Lips timed by the sound of the voice, gestures from the words
- Avatars that show a real person: they speak as or about the person, from your documents, with a label that stays
- A front desk with opening hours, tickets, shows and places, and questions to tap on the display
- Unfit questions are stopped before they are answered; you choose the topics; a break after three in a row
- Displays for screens, hologram panes and pyramids, LED fans, tablets and VR headsets
- Separate, movable folders for models and projects
- Kiosk mode, start with the PC, recovery after a crash, wake-up by a sensor
- `openavatar` on the command line: doctor, models, storage, character, example, backup, restore
