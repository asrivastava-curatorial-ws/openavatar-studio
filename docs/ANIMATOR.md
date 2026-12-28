# The Animator: a figure that moves like the avatar

OpenAvatar Animator is a third app beside the Studio and the Runner. It lets a physical figure do what the avatar on the display does, at the same moment: jaw, lips, eyes, eyelids, brows, head, body, arms and hands. The avatar listens and answers as before; the figure gives it a body.

![The Animator with a figure at work](images/animator.webp)

You need the Studio or the Runner with an avatar, version 1.2.0 or newer, and for the figure a board, servo motors and a supply. To look around, you need none of that: a figure on the screen shows every movement.

## A first test on the table

For Sir M. Visvesvaraya and for Jonaki there is a table test: eight small servos on one Arduino, without any figure. Both have the same wiring, so you can change from one to the other with a click.

**Parts:** Arduino Uno or Nano with its USB cable, up to eight SG90 or MG90S servos, a 5 V supply with 3 A or more, a switch, a capacitor of 1000 µF (10 V), a breadboard and wires. Fewer servos are fine.

**Wiring:** each servo has three wires. Signal (orange or yellow) goes to its pin, plus (red) to the 5 V supply, minus (brown or black) to the minus of the supply. **The minus of the supply and GND of the Arduino must be joined.** Never feed servos from the 5V pin of the Arduino.

| Pin | Servo | Pin | Servo |
|---|---|---|---|
| D3 | jaw | D7 | eyelids |
| D4 | head turns | D8 | left elbow |
| D5 | head up and down | D9 | right elbow |
| D6 | eyes left and right | D10 | right arm forward |

A light on D11 (LED with 330 Ω) shows when the avatar listens.

**Steps:**

1. Install the Animator and open it. On Ubuntu:
   ```bash
   sudo apt install ./OpenAvatar-Animator-1.3.0-amd64.deb
   openavatar-animator
   ```
   For other PCs see [On Windows and macOS](WINDOWS-MACOS.md).
2. **Figure, New figure**, then *Sir M. Visvesvaraya, table test* or *Jonaki, table test*.
3. Plug in the Arduino. Under **Boards** press **Install the board program**. That takes a few seconds and needs no Arduino IDE.
4. Switch on the supply of the servos and press **Start the motors**. Under **Live** press **Look around** or **Every motor in turn**.
5. Open the avatar's display in the Studio or the Runner, or with the button in the Animator. Ask something. The servos answer with it.

## A full figure

*Sir M. Visvesvaraya, full figure* has 25 motors, *Jonaki, full figure* 26: face, head, body or breathing, both arms and hands, on two servo boards PCA9685. **Figure, Wiring plan and parts** draws the schematic and the list of parts for exactly the motors that your figure has. Leave motors out or add others, and the plan changes with them.

What decides whether a figure works:

- **Weight.** For a shoulder: weight of the whole arm in kg × distance of its centre from the shoulder in cm × 2 must stay below the kg·cm of the servo. Hollow arms and hands of foam or 3D-printed shells are the usual way. Springs or counterweights help more than a stronger motor.
- **Supply.** All servos together need far more current than an Arduino can give. The plan says how many amperes, with a fuse for each servo board. The 230 V side is work for an electrician.
- **Horns last.** Mount the servo horns and rods only while the Animator holds all servos in the middle: **Motors, All to the middle**.
- **An emergency stop** within reach of the staff, wired as in the plan: one contact cuts the supply, the other tells the board.

## Setting up the motors

A ready figure knows which motor does what. How far each one may turn depends on your mechanism, so every motor is set up once, with the real figure in view. A tablet in your hand is best for that, see below.

Under **Motors** choose one and press **Move by hand**. A figure at work stops for that. Only this motor is on, and it moves slowly.

1. Move it until the mouth is closed, and press **Set here** beside *0 %, the mouth is closed*. Do the same for *100 %, the mouth is wide open*. For head and arms the points are angles.
2. **Never beyond** are its ends. Set them just before anything touches. They are kept whatever the avatar does, by the Animator and once more by the board itself.
3. Press **Slow test over the whole way**, then **It is right**.

If it turns the wrong way, press **It turns the wrong way round**. Left and right are always the figure's own. A finished arm can be taken over for the other side, mirrored.

![Setting up one motor](images/animator-motor.webp)

**Speed** and **Softness** decide how a movement looks. The ready figures have calm values for Sir M. Visvesvaraya and livelier ones for Jonaki.

## Lips and sound

Motors need time to move. The Animator therefore learns the mouth a moment before it is heard, and the avatar speaks 0.1 to 0.3 seconds later than without a figure. Play the tones under **Live, Fine adjustment**: the jaw must open exactly when a tone begins. If it is late, move the slider to the right.

## Which avatar

By itself, the figure follows the display that is open on the same PC. If none is open, the Animator offers the one that suits the figure: Jonaki's motors go with Jonaki's display. Under **Settings, Which avatar** you can choose one for good, or paste the link of a display on another PC. The connection comes back by itself after a restart of either side. When the display is closed, the figure goes to its rest.

A figure needs no picture beside it. Minimise the window of the display: the avatar goes on listening, speaking and moving the figure.

Every kind of avatar works. Photos, busts and drawn characters have no arms that could be copied; for them the Animator adds gestures of its own.

## Shows

A show is movement with sound that can be played again without the Studio. There are three ways to make one:

- **Record the avatar.** Ask it something; its answer becomes a show.
- **From a sound recording,** for example an original recording of Sir M. Visvesvaraya. Type the words that are spoken: the lips follow them. Blinking, glances and gestures come by themselves, calm or lively as you choose.
- **Act before the camera.** A webcam reads your head, eyes and mouth, and the figure copies you at once. Arms move with buttons. Your picture is not kept.

In a show you can cut the beginning and the end, make the lips again, and do single movements over again with your finger while it runs.

Shows play at set times, every few minutes, when somebody comes, or with a push button on the figure (**Boards, Push buttons**). A show waits while somebody is talking with the avatar.

## Eye contact

With a webcam beside the figure, it looks at the people in front of it, and wakes up when somebody comes: **Settings, Eye contact with visitors**. The camera only finds out where faces are. No picture is kept or sent, and nobody is recognised. It sees people up to about two metres away. The display and the Animator cannot share one camera.

## Every day in the gallery

- **Start with this PC** and **Motors begin by themselves**, both under Settings, make it work without a keyboard. Closing the window then leaves it running; its symbol in the top bar opens it again.
- After three minutes without visitors the motors rest and are switched off. They wake up by themselves. You can change the time under **Live, Fine adjustment, Liveliness**.
- After an emergency stop, or when somebody has pressed Stop, the motors never start by themselves.
- The Animator counts how long each motor has worked and can remind you to look at it. Small servos with plastic gears wear out first.

**From a tablet:** set a PIN and switch on **Open to devices in the same network**. The address is shown below it. The browser warns once, because the certificate was made by your PC.

## Boards and motors

| Board | Motors | Notes |
|---|---|---|
| Arduino Uno (R3), Nano | 9 on its pins D3 to D11, up to 40 with servo boards | program installed by the Animator |
| Arduino Mega 2560 | 32 on its pins, up to 64 with servo boards | program installed by the Animator |
| Raspberry Pi Pico | 16 on GP6 to GP21, up to 64 with servo boards | hold BOOTSEL while you plug it in, then install |
| ESP32 | 9 on its pins, up to 64 with servo boards | open the program in the Arduino IDE: Boards, Install, Save the program |
| Pololu Maestro | 6 to 24 | set it to *USB Dual Port* in its own program |
| Feetech STS and SMS, Dynamixel X | up to 252 on one data line | report position, load and temperature; the Animator gives them their numbers |
| DMX with Enttec USB Pro, Art-Net | one or two channels for each motor | for lighting controllers and DMX servo cards |
| Your own controller | any | OSC over the network, a number from 0 to 1 for each motor |

Not suited are the Arduino Leonardo, the Micro and the Uno R4: their pins or their processor are different.

**Servo boards PCA9685:** sockets are written as board and number, for example 2.13. The first board has the address 0x40; close the solder bridge A0 on the second one for 0x41. Their data cable goes to A4 and A5 (Mega: D20 and D21, Pico: GP4 and GP5, ESP32: IO21 and IO22).

| | Uno, Nano, Mega | Pico | ESP32 |
|---|---|---|---|
| Emergency stop to GND | D2 | GP2 | IO33 |
| Relay for the motor supply | D12 | GP22 | IO15 |
| Push buttons to GND | A0 to A3 | GP26 to GP28, GP3 | IO25, IO26, IO27, IO32 |

## Safety

The Animator starts motors gently and one after the other, keeps every motor within its ends, and lets go of all of them with the red button, the space bar or the button on the figure. If the PC, the program or the cable fails, the board notices it within half a second, brings the motors to their rest by itself and switches them off.

**This is not a certified safety device.** For strong motors you need an emergency stop that cuts the supply, a barrier or a distance that visitors cannot reach across, and a test of the whole figure before the public comes near it. Moving parts that a hand could get between need a cover.

## If something does not work

| | |
|---|---|
| The board is not found | Try another USB cable; many carry only current. On Ubuntu 22.04 a program for Braille displays takes away boards with a CH340 chip: `sudo apt remove brltty`, then plug the board in again |
| "This user may not use …" | Unplug the board and plug it in again. If that does not help: `sudo usermod -aG dialout $USER`, then sign out and in |
| The board starts again and again, servos twitch | The supply is too weak, or the servos are fed from the Arduino. Add the capacitor, use a stronger supply, join the grounds |
| Servo board not found | Check its 5 V, SDA and SCL, and the address of the second board |
| A servo hums or becomes hot | It pushes against something. Set its end a few degrees earlier |
| The lips are late | Live, Fine adjustment. Also check that the mouth motors are not set to a slow speed or a high softness |
| No sound in shows | The Animator must be open on the PC of the figure; its window may be closed if it works in the background |
| Nothing follows the avatar | The display must be open, and the Studio or the Runner must be version 1.2.0 or newer. Settings, Which avatar says what is found |

## In the terminal

```bash
openavatar-animator boards                       # what is plugged in, and what runs on it
openavatar-animator install arduino              # put the program on a board: arduino, mega, pico
openavatar-animator add figure.oaf show.oas      # figures and shows from files
openavatar-animator storage --projects /new/folder
openavatar-animator serve --open                 # without the window, in the browser
```

Figures are saved as `.oaf`, shows as `.oas`. Both open with a double click.

## What has been tested

Version 1.2.0 was developed without real motors. The board programs for Arduino Uno and Pico ran in simulators of these chips, with up to 25 imitated servos on two imitated servo boards: pulses were right within 5 µs, which is less than half a degree, the ends were kept, and the emergency stop and a lost cable did what is written above. The installer was tried with the original start programs of the Uno, the old Nano and the Mega. With the Studio, a real avatar speaking and the imitated Arduino, lips and sound met within a few hundredths of a second. Drivers for the other boards were tested against imitations made from the makers' descriptions.

**Not tested yet:** any real board, servo or figure; the program for the ESP32, which was only compiled; real visitors in front of the camera. Begin with the table test, and please report what you find.
