# OpenAvatar Studio

Talking avatars for museums and science centres. A visitor asks a question aloud; an avatar with a face, hands and a voice answers, in English, Hindi, Kannada or Assamese, from your own documents. It runs on one PC, without the internet if you like.

![An avatar on a display](docs/images/display.webp)

## What it does

- **Listens.** Visitors just speak, tap first, or hold a button. The avatar waits when someone pauses in the middle of a question, and stops when it is interrupted.
- **Answers from your documents.** Add PDF, Word, PowerPoint, Excel, web or text files. The display shows the page an answer came from. If the documents are silent, the avatar says that it is not sure instead of guessing.
- **Speaks.** Ready-made voices in all four languages, or a copy of a real voice, made with permission. Old recordings are cleaned first.
- **Looks alive.** Lips follow the sound of the voice. The avatar looks at the visitor, blinks, nods, smiles, does a namaste and talks with its hands.
- **Takes any form.** 3D characters (six are included), your own 3D model, a talking photo, an illustrated person, or a robot.
- **Portrays people from history.** The avatar speaks as the person, but only from your documents, and the display always says that it is an AI portrayal.
- **Works at the front desk.** It knows opening hours, tickets, shows and directions by heart, and what is open right now.
- **Stays decent.** Unfit questions are stopped before they are answered. You choose the topics.
- **Appears anywhere.** Screens and projectors, 3D screens, a hologram pane or pyramid, LED fans, tablets, and VR headsets.
- **Goes to the gallery in one file.** The small **OpenAvatar Runner** plays it on the kiosk, with settings of its own and nothing to edit. New versions come on a USB stick or over the network.
- **Gets a body.** With **OpenAvatar Animator** a physical figure with servo motors does what the avatar does: lips, eyes, head, arms and hands, in time with the voice.
- **Learns from its gaps.** Questions it could not answer are listed. Write the answer once and it knows it from then on.
- **Keeps your files where you want them.** One folder for models and one for projects, on any drive, movable at any time.

Two examples are ready to add with one click: **Sir M. Visvesvaraya**, who welcomes visitors in Bengaluru, and **Jonaki**, the receptionist of Science City, Guwahati. See [docs/EXAMPLES.md](docs/EXAMPLES.md).

![The two examples](docs/images/examples.webp)

![The Studio](docs/images/studio.webp)

## What you need

| | To try it | For visitors |
|---|---|---|
| System | Ubuntu 24.04 or newer, or another recent Linux; Windows 10 or 11; macOS 14 or newer; all 64-bit | the same |
| Graphics card | none, with a cloud model for the answers | NVIDIA with 12 to 16 GB, for example RTX A4000, 4070 Ti, 5060 Ti 16 GB; or a Mac with Apple's processor and 24 GB of memory |
| Memory | 8 GB | 32 GB or more |
| Disk | 3 GB | 25 GB on an SSD |
| Sound | headphones and any microphone | a directional microphone close to the visitor, and a speaker pointing away from it |

Listening, voices and lip movement use the processor. The graphics card is left for the answering model.

## Install

There are three apps on the [releases page](https://github.com/asrivastava-curatorial-ws/openavatar-studio/releases): the **Studio** for making avatars, the **Runner** for the PCs in the gallery, and the **Animator** for physical figures. On your own PC with Ubuntu:

```bash
sudo apt install ./OpenAvatar-Studio-1.3.1-amd64.deb
openavatar-studio
```

On Windows open `OpenAvatar-Studio-1.3.1-setup.exe`, on a Mac the `.dmg`. Both warn, because the files carry no paid certificate; [On Windows and macOS](docs/WINDOWS-MACOS.md) shows what to press.

At the first start you choose two folders, one for models and one for projects, and press **Download all**. The set for a 16 GB graphics card is about 15 GB. Then open the display on the Home page and say hello.

The same from a terminal:

```bash
openavatar storage --models /projects/OpenAvatar-Studio/models --projects /projects/OpenAvatar-Studio/projects
openavatar models get recommended
openavatar doctor --speed
```

`openavatar doctor --speed` checks the PC and measures how long a visitor waits in each language. More in [docs/INSTALL.md](docs/INSTALL.md).

When the avatar is ready for visitors, open **Publish** in the Studio, save the project, and open that file on the kiosk:

```bash
sudo apt install ./OpenAvatar-Runner-1.3.1-amd64.deb
openavatar-runner "Entrance hall.oav"
```

More in [docs/RUNNER.md](docs/RUNNER.md).

![The Runner's set-up](docs/images/runner.webp)

For a figure with motors, install the Animator on the same PC as the Studio or the Runner:

```bash
sudo apt install ./OpenAvatar-Animator-1.3.1-amd64.deb
openavatar-animator
```

[docs/ANIMATOR.md](docs/ANIMATOR.md) begins with a test on the table: one Arduino and up to eight small servos.

![The Animator](docs/images/animator.webp)

## Guides

| | |
|---|---|
| [Install](docs/INSTALL.md) | graphics driver, folders, updates, command line, problems |
| [On Windows and macOS](docs/WINDOWS-MACOS.md) | installing, warnings, commands, kiosks, what is different |
| [The two examples](docs/EXAMPLES.md) | Sir M. Visvesvaraya and the receptionist: voice, books, front desk |
| [Knowledge](docs/KNOWLEDGE.md) | documents, prepared answers, good answers |
| [Voices](docs/VOICES.md) | ready-made voices, cloning with permission, old recordings, pronunciation |
| [Avatars](docs/AVATARS.md) | the kinds, your own 3D models, real people, the front desk, topics it declines |
| [The Runner](docs/RUNNER.md) | projects on kiosks, new versions, 3D screens, adjusting on the spot |
| [The Animator](docs/ANIMATOR.md) | figures with motors: a table test, wiring, setting up, shows, safety |
| [Kiosk](docs/KIOSK.md) | running all day in a gallery, microphones, sensors and buttons |
| [Hologram](docs/HOLOGRAM.md) | panes, pyramids with cutting sizes, LED fans |
| [Headsets and tablets](docs/VR.md) | Quest 3 and other devices on the same network |
| [Offline](docs/OFFLINE.md) | PCs that never see the internet |
| [Security and privacy](docs/SECURITY.md) | what is kept, what leaves the PC, who can get in |
| [How it works](docs/ARCHITECTURE.md) | the parts, the delay, the interfaces |
| [Building](docs/BUILDING.md) | from source, tests, releases |

## What has been tested

This was developed and tested on a Linux PC without a graphics card.

| Tested | Not tested yet |
|---|---|
| Installing the three `.deb` files on Ubuntu 24.04, first start, folders, downloads, kiosk mode, recovery after a crash | NVIDIA graphics cards, and the delay on them |
| The Runner with one and three monitors under GNOME, on X11 and Wayland; projects by file and over the network; a kiosk without internet | Other desktops than GNOME, touch screens |
| Spoken questions in all four languages through a browser, with computer voices | Real microphones, noisy halls, children's voices and dialects |
| Supertonic, Indic-TTS and Pocket TTS voices, cloning in English, also from an artificially aged recording | ZONOS3-Mini with its real model, so cloning in Hindi and Kannada; real recordings from archives |
| The word and phrase check for unfit questions, with 88,789 public questions and lists in four languages | The judgement of a real answering model on such questions |
| The Animator with a simulated Arduino Uno and Pico, imitated servo boards and imitated motor controllers; lips against sound with a real avatar | Any real board, servo or figure |
| A small stand-in for the answering model, and Ollama itself | Gemma 4, Qwen 3.5, BGE-M3 and cloud services |
| All kinds of avatars, eleven 3D models from other programs, and all display layouts, in a browser | Real glass pyramids, LED fans, 3D televisions and projectors, VR headsets |
| Texts in Hindi, Kannada and Assamese by the script and by the voices | A review by native speakers, above all of the Assamese and Kannada texts |
| Windows: the engine's own tests on a real Windows at GitHub; the three set-up programs and a spoken conversation in all four languages in Wine, an imitation of Windows | Windows on a real PC with a microphone, a graphics card, a touch screen or motor boards |
| macOS: the engine's own tests on a real Mac at GitHub | The programs in daily use on a Mac |

Please report what you find.

## Licence

GPL-3.0-or-later, see [LICENSE](LICENSE). The app stands on the work of many others, listed with their licences in [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md). The six characters are CC0.

The avatar carries an "AI guide" label on the display. Please leave it on: visitors have a right to know that they are talking to a computer. Copy a voice, and show a real person, only with permission.
