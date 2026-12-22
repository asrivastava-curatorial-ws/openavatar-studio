# Holograms

These are reflections (Pepper's ghost): a bright picture on black, seen in clear glass or acrylic at 45 degrees. Black does not reflect, so the avatar seems to float. The room should be dim, with nothing bright in front of the glass.

Make a new display, choose the kind, publish it, and open it in the [Runner](RUNNER.md) on the hologram's PC. There, press **Adjust**: the **test picture** shows at once whether top is up, whether letters are reversed, and where the edges are. Then set size and position until the avatar sits right. With the set-up page on your phone you can do that while standing in front of the glass.

Holograms show the avatar alone, without buttons and labels. If it portrays a real person, put a sign beside it, for example "AI portrayal of Sir M. Visvesvaraya".

## One pane

A sheet of acrylic at 45 degrees. **Mirror the picture** stays on, because one reflection swaps left and right.

| Screen | Pane | Turn picture |
|---|---|---|
| lies flat below, its lower edge towards the visitors | leans towards the visitors: lower edge at the back, upper edge at the front | Upside down |
| hangs above, facing down, its lower edge towards the visitors | leans away from the visitors: upper edge at the back, lower edge at the front | Upright |

## Pyramid

Four panes, seen from all sides. **Hologram pyramid** shows the same face on every side, so that everyone can talk with the avatar. **Pyramid, true sides** shows its real front, sides and back.

| Screen | Pyramid | Heads point |
|---|---|---|
| lies flat below | upside down, small end on the screen | outwards |
| hangs above, facing down | upright, small end touching the screen | inwards |

Cut four equal trapezoids. For panes at 45 degrees, with `S` the large edge and `s` the small edge:

```text
height of each piece = (S - s) / 2 × 1.414
height of the finished pyramid = (S - s) / 2
```

| Screen (16:9) | Its height | Large edge S | Small edge s | Height of each piece | Height of the pyramid | Gap in the middle |
|---|---|---|---|---|---|---|
| 15.6 inch | 194 mm | 190 mm | 25 mm | 117 mm | 82 mm | 13 % |
| 24 inch | 299 mm | 290 mm | 40 mm | 177 mm | 125 mm | 13 % |
| 32 inch | 398 mm | 380 mm | 55 mm | 230 mm | 162 mm | 14 % |
| 43 inch | 529 mm | 510 mm | 70 mm | 311 mm | 220 mm | 13 % |
| 55 inch | 680 mm | 650 mm | 90 mm | 396 mm | 280 mm | 13 % |

These sizes are calculated, not yet built. Make one from overhead transparency film first; it costs nothing. Use acrylic of 2 mm up to 32 inch, 3 mm above, clear and without protective coating. Thicker sheets show a second, faint picture.

**Gap in the middle** in the display settings is the small edge divided by the height of the screen.

## LED fan

**LED fan** shows a round picture on black. The fan must take live video through HDMI. Models that only play files uploaded from a phone cannot show a conversation.

## Transparent screens

- Transparent OLED: black is clear. Choose the layout **Screen or projector** and the background **Black**.
- Transparent LCD: white is clear. Choose the background **One colour** and set it to white.

## Over other pictures

**Transparent** has no background at all. In OBS Studio, add a browser source with the display's link to lay the avatar over a film or a slide show.

## Sound

Hide the microphone near the visitor's edge of the pyramid. With visitors on four sides, use four small directional microphones on a mixer, or one button on each side and **While held**.
