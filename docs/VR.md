# Headsets, tablets and other PCs

The engine stays on the PC. Other devices only show the avatar in their browser, so they need no power of their own.

## Switch it on

1. **Settings, Network**: allow tablets, headsets and other PCs. Set a PIN if you want to use the Studio itself from other devices.
2. If the PC has a firewall (Windows and macOS ask by themselves):

```bash
sudo ufw allow from 192.168.1.0/24 to any port 8766 proto tcp    # your own network's address range
```

3. **Displays, Settings, Links** shows the address and a QR code.

On a kiosk with the [Runner](RUNNER.md), all this is in one place: **Displays, Headsets, tablets and your phone**. Its port is 8776.

The browser warns once that it does not know the certificate, because the PC made it itself. Choose **Advanced**, then **Continue**. After that, the connection is encrypted, and the microphone and the headset view work.

## Tablet or phone

Scan the QR code, accept the certificate and allow the microphone. On a tablet that stands in the gallery, Android's app pinning (Settings, Security) keeps visitors on the page.

## Meta Quest 3

1. Put the headset on the same Wi-Fi, best 5 GHz or 6 GHz.
2. In the Meta Quest Browser, open `https://ADDRESS-OF-THE-PC:8766`, sign in with the PIN, go to Displays and open the display. Bookmark it. With the Runner, scan the code under Displays.
3. Allow the microphone.
4. **Enter VR** puts the avatar in front of you in a quiet round gallery. **Show in this room** puts it into your real surroundings.
5. Squeeze the trigger, or pinch, to talk or to interrupt. If the display is set to "While held", hold it while you speak.

The avatar stands about one and a half metres away, looks into your eyes and turns when you walk around it. Question and answer appear on a panel beside it.

Realistic 3D characters look best here. Photos and drawings are flat and always turn towards you.

This has been tested in a desktop browser only, not yet in a headset.

## When it does not work

| What you see | What to do |
|---|---|
| The page does not open | Same network? Guest Wi-Fi often keeps devices apart. Is the firewall open for the port? |
| "This page needs a secure address" | Use the `https://` address, not `http://`. |
| No **Enter VR** button | The browser has no WebXR, or the page was opened with `http://`. |
| Words arrive late | Move closer to the access point. Sound needs little bandwidth but a steady connection. |
