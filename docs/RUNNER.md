# The Runner: avatars on kiosks

OpenAvatar Runner is a small second app. The Studio is for you; the Runner is for the PC in the gallery. It plays what you made, fills the monitors, and has no editing tools that a visitor could get into. Both use the same engine and the same display, so an avatar behaves on the kiosk as it did on your desk.

![The Runner's set-up](images/runner.webp)

## From the Studio to the kiosk

**In the Studio**, open **Publish**, press **New project** and choose one or more displays. **Save project file** writes everything into one file, for example `Entrance hall.oav`.

**On the kiosk**, install the Runner and open the file, with a double click or like this:

```bash
sudo apt install ./OpenAvatar-Runner-1.3.0-amd64.deb
openavatar-runner "Entrance hall.oav"
```

That is for Ubuntu; the kiosk may also run [Windows or macOS](WINDOWS-MACOS.md), whatever the Studio runs on.

The set-up page lists what is still missing, in the order in which it is done: models, monitors, microphone, PIN. Then press **Start**.

**F10** brings the set-up back, and so does a finger held for four seconds in the top left corner. Set a PIN under **This PC**; the Runner then asks for it every time.

| In the project file | Not in it |
|---|---|
| the chosen displays with their settings | API keys. Enter them on the kiosk, under Engines |
| their avatars, own 3D models and pictures | your other avatars and displays |
| documents, already read, and prepared answers, already spoken | what visitors asked |
| cloned voices, with the permission record | the links of your displays |
| the Kannada and Assamese voices, if they are used (about 125 MB each) | the large models |

A cloned voice is a recording of a real person. Give such a file only to those who look after the kiosk.

## Models

With internet, open **Engines** on the kiosk and press **Download all**. That is what the project needs on this PC, and nothing else.

Without internet, press **For a kiosk without internet** in the Studio. That saves a second file, ending in `.oam`, with the programs and models. Open it in the Runner like a project. The kiosk needs it only once. A USB stick for files over 4 GB must have the exFAT format.

**No graphics card in the kiosk?** There are three ways:

| Way | How |
|---|---|
| Another PC does the work | In the Studio: Publish, the three dots beside the Runner, **Displays that run on this PC**. The kiosk only shows the picture and hears the visitor. The Studio's PC has to stay switched on. |
| A cloud service answers | On the kiosk: Engines, Who answers. Listening and voices still run on the kiosk. |
| Prepared answers only | Works without any model for answers. For everything else the avatar apologises. |

## Kinds of display

Under **Displays**, choose what each monitor shows. **Number the monitors** shows large numbers on them. A display can fill a monitor, a part of it for an LED wall, or all monitors together.

| Kind | For |
|---|---|
| Screen or projector | monitors, touch screens, projectors; also tablets and headsets |
| 3D screen or projector | a picture for each eye, see below |
| Hologram, one pane | one tilted sheet of glass or acrylic |
| Hologram pyramid; Pyramid, true sides | four panes, seen from all sides |
| LED fan | fans that take live video |
| Transparent | nothing behind the avatar |

[Hologram](HOLOGRAM.md) has sizes and positions, [Headsets and tablets](VR.md) the rest.

## Adjust it on the spot

Press **Adjust** beside a display. Every change is seen at once.

- **Test picture** shows edges, a circle and letters. If the letters are reversed, switch **Mirror the picture**. If the circle is an egg, check the projector's format.
- **Corners** straighten the picture of a projector that stands at an angle. Drag them, or use the arrow keys.
- **On your phone:** allow devices under **Headsets, tablets and your phone** and scan the code. Then you can stand in front of the hologram while you adjust it. This needs a PIN.

What you change here belongs to this kiosk. It stays when a new version of the project comes. **As in the project** takes it back.

## 3D screens and projectors

Choose **3D screen or projector**, then how your device takes 3D:

| Setting | For | On the device |
|---|---|---|
| Side by side, half width | most 3D televisions and projectors | switch its 3D mode to "Side by Side" |
| Top and bottom, half height | some 3D televisions | "Top and Bottom" or "Over-Under" |
| Side by side, full width | two projectors with polarising filters, one for each eye | put the display on **all monitors** |
| Red and cyan glasses | any screen, with paper glasses | nothing |

The avatar stands exactly in the screen; its hands and the captions come out towards the visitor. **Depth** at 100 % is natural for a life-size figure seen from about three metres. If near things look far away, switch **Swap the eyes**. The test picture shows "LEFT EYE" and "RIGHT EYE": close one eye to check.

## New versions

**With a USB stick:** save the project again and open the file on the kiosk.

**Over the network:** pair the two once.

1. On the kiosk: **Project, Show a code**. It is valid for ten minutes.
2. In the Studio: **Publish, Add a Runner**. Type the address and the code.
3. From then on, **Send** brings a new version over, on request with the models that are missing. The Runner waits until nobody is talking, then starts afresh within a few seconds.

If the kiosk has a firewall: `sudo ufw allow 8776/tcp`. Windows and macOS ask by themselves.

| Stays on the kiosk | Follows the new version |
|---|---|
| monitors, adjustments, microphone, speaker, loudness | avatars, voices, documents, prepared answers |
| PIN, opening hours, API keys | settings of a display that you have not changed on the kiosk |
| what visitors asked | facts of the front desk, if they changed in the Studio |

The version before is kept. **Project, Earlier versions** goes back to it.

**Front desk** on the kiosk changes opening hours, prices, shows and the notice of the day without the Studio, until the Studio sends new ones.

## What visitors asked

Take the questions back to the Studio, where you can write the missing answers:

- Over the network: **Publish, Fetch questions**.
- With a USB stick: on the kiosk **Visitors, Save for the Studio**, then in the Studio **Questions, From a kiosk**.

The Questions page shows on which kiosk each one was asked.

## Every day

- **Start with the PC** goes straight into the displays; the monitors turn dark at once and never show the desktop. [Kiosk](KIOSK.md) tells how to prepare Ubuntu: signing in without a password, no screen saver, switching on and off by the clock.
- **Sleep outside the opening hours** turns the displays black and switches the microphones off. **Wake for an hour** is for the staff.
- A display that stumbles comes back by itself, and so does one whose projector is switched on late.
- **Save these settings** and **Open settings** copy the set-up to the next kiosk of the same kind, without PIN, keys and links.

## From a terminal

| Command | What it does |
|---|---|
| `openavatar-runner` | starts the displays, or the set-up if there is nothing to show yet |
| `openavatar-runner FILE.oav` | opens a project; `.oam` files too |
| `openavatar-runner --setup` | starts with the set-up |
| `openavatar-runner doctor --speed` | checks the PC and measures how long a visitor waits |
| `openavatar-runner models get recommended` | downloads what the project needs |
| `openavatar-runner storage` | shows or moves the folders for models and projects |
| `openavatar-runner run --browser` | shows the displays in a Chrome, Chromium, Brave or Edge that is already on the PC, instead of the Runner's own window |

In the Studio's terminal, `openavatar project list` and `openavatar project save "Entrance hall" hall.oav` write the file without the pages.

## Problems

| What you see | What to do |
|---|---|
| The Runner does not start, or the monitors stay dark | Press F10: a message tells the reason. `openavatar-runner doctor` checks everything. The logs are `logs/engine.log` in the projects folder and `~/.config/OpenAvatar Runner/windows.log`. |
| A display is on the wrong monitor | **Displays, Number the monitors**, then choose again. |
| The avatar does not hear, or answers itself | **Sound**: choose the microphone, look at the meter, and use the PC's standard speaker. |
| "models missing" in the Studio | The project needs models that this kiosk does not have. Send it again with **Send missing models too**, or download them on the kiosk. |
| The picture flickers on a Wayland desktop | `openavatar-runner --ozone-platform=wayland` draws without XWayland. With several monitors, the desktop then decides which display goes where. |

## What has been tested

Version 1.1.0 was tested on Ubuntu 24.04 without a graphics card: with one and with three monitors under GNOME's window manager, on X11 and on Wayland; monitors switched off and on; crashes; updates over the network and by file; a kiosk without internet; and a display that runs on another PC. All kinds of display were looked at on a screen. **Not tested yet:** real 3D televisions and projectors, glass pyramids, LED fans, headsets, touch screens, NVIDIA cards, and other desktops than GNOME.
