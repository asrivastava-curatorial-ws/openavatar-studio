# Running all day in a gallery

## Set up the display

Use the [Runner](RUNNER.md). It is made for this: no editing tools, a PIN, several monitors, and settings that stay on the kiosk.

1. In the Studio: **Publish**, make a project, save it.
2. On the kiosk: open the file in the Runner, choose the monitors, set a PIN under **This PC**, and switch on **Start with this PC**.
3. Press **Start**. The avatar fills the monitor; the usual keys for closing or reloading do nothing. **F10**, or a finger held in the top left corner, brings the set-up back.

If the engine or the graphics driver stumbles, the display comes back by itself within a few seconds. A microphone that was unplugged is used again as soon as it is back. If models or projects are on a drive that is mounted late, the app waits up to two minutes for it at start-up.

For a trial, the Studio has a kiosk mode too: **Displays, Settings, Kiosk**. There, **Ctrl+Shift+Q** brings you back.

No program can switch off the keys of the desktop itself, such as the Super key or Alt+Tab. Leave no keyboard where visitors can reach it, or only a number pad or buttons.

## Prepare Ubuntu

For Windows see [A kiosk](WINDOWS-MACOS.md#a-kiosk).

Log in without a password after switching on. Use an account of its own for this, here `kiosk`:

```bash
sudo sed -i -e 's/^#\? *AutomaticLoginEnable *=.*/AutomaticLoginEnable=true/' -e 's/^#\? *AutomaticLogin *=.*/AutomaticLogin=kiosk/' /etc/gdm3/custom.conf
grep AutomaticLogin /etc/gdm3/custom.conf
```

As that user, switch off screen saver, lock and notifications:

```bash
gsettings set org.gnome.desktop.session idle-delay 0
gsettings set org.gnome.desktop.screensaver lock-enabled false
gsettings set org.gnome.desktop.notifications show-banners false
gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 'nothing'
```

Switch the PC off every evening, for example at 18:30, and let the BIOS switch it on in the morning ("RTC alarm" or "Power on by RTC"):

```bash
echo '30 18 * * * root /sbin/shutdown -h now' | sudo tee /etc/cron.d/exhibit-off
```

## Microphone and speaker

This decides more about good answers than any setting.

| Place | Microphone | Listening |
|---|---|---|
| Quiet room | any USB microphone within an arm's length | Always |
| Gallery | directional ("shotgun" or gooseneck) microphone, 20 to 40 cm from the mouth | After a tap |
| Noisy hall, school groups | gooseneck or handset, with a button | While held |

- Point the speaker away from the microphone, or put it behind or below it. The avatar recognises its own voice and ignores it, but quiet air between the two is better. The Home page warns if it keeps hearing itself.
- Set the microphone's level so that normal speech reaches about two thirds of the meter: `pavucontrol`, Input Devices.
- Use the PC's standard speaker for the avatar if you can. The avatar's own voice is removed from the microphone most reliably there.
- In the Runner, **Sound** has a meter and lets you choose the devices for each display. For the Studio, choose them in Ubuntu, which remembers them:

```bash
wpctl status
wpctl set-default NUMBER
```

Test with the voices of children and older people, and with the hall at its loudest.

## Settings that help

| Setting | Where | Advice |
|---|---|---|
| Patience | Displays | "patient" for children and older visitors |
| Start afresh after | Displays | 30 s in a busy gallery, so that the next visitor gets a greeting |
| Interrupting | Displays | "By tapping" if voices in the background stop the avatar |
| Box for typing | Displays | helps visitors who cannot or do not want to speak |
| Longest answer | Avatars, Answers | 2 or 3 sentences keep people talking |

## Buttons and sensors

**A button.** The space bar is the talk button. Any arcade button, foot pedal or big switch with a USB keyboard encoder works if it sends a space.

**Languages.** The keys 1, 2, 3 and so on choose the first, second and third language of the avatar. That helps beside a hologram, where there is nothing to touch.

**A motion sensor.** A small controller can greet visitors as they arrive. Switch on **Settings, Network**, then copy the request from **Displays, Settings, Motion sensor or push button**. For an ESP32 with a PIR sensor on pin 13:

```cpp
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>

const char *WIFI = "museum", *PASSWORD = "...";
const char *ADDRESS = "https://192.168.1.50:8766/api/stage/DISPLAY_ID/wake";   // from the Studio
const char *TOKEN = "...";                                                      // from the Studio
const int PIR = 13;
unsigned long last = 0;

void setup() {
  pinMode(PIR, INPUT);
  WiFi.begin(WIFI, PASSWORD);
  while (WiFi.status() != WL_CONNECTED) delay(250);
}

void loop() {
  if (digitalRead(PIR) && (last == 0 || millis() - last > 30000)) {   // at most every 30 seconds
    last = millis();
    WiFiClientSecure net;
    net.setInsecure();          // the certificate was made on the PC itself
    HTTPClient http;
    http.begin(net, ADDRESS);
    http.addHeader("X-Stage-Token", TOKEN);
    http.POST("");
    http.end();
  }
  delay(50);
}
```

The avatar greets only if nobody is talking with it already. This sketch has not been tried on a board yet.

## Before the opening

- Ask the ten most likely questions in each language, standing where visitors stand.
- Pull the network cable. With a local model everything must go on working.
- Pull the power plug and plug it in again. The display must come back without a keyboard.
- Save a backup of the Studio: **Settings, Backup**, or `openavatar backup ~/avatar-backup.zip`.
