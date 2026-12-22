# Avatars

Open **Avatars, New avatar**. The picture on the left is live: change something and see it, press **Speak** and hear it. Displays follow as soon as you save.

| Kind | Good for | You need |
|---|---|---|
| Realistic 3D | screens, holograms, VR; whole body with gestures | nothing; Asha, Arjun, Dr Rao and Meera are included |
| Talking photo | a founder, a scientist, a colleague | one sharp photo, and permission |
| Illustrated | children's galleries, slow PCs | nothing; choose hair, colours, glasses and so on |
| Robot | technology galleries, slow PCs | nothing; choose the colours |
| VRM character | your own mascot | a `.vrm` file, for example from the free [VRoid Studio](https://vroid.com/en/studio) |

## Talking photo

Use a photo from the front, eyes open, mouth closed, with even light, at least 800 pixels wide. The app finds the face by itself; the photo never leaves the PC. For holograms, use a PNG with a transparent background.

Use only pictures of people who agreed to it, or of historical people whose picture you are allowed to use. Make clear on the exhibit label that the words are not theirs.

## Your own 3D character

Drop a `.glb` file on the **Realistic 3D** card. It needs:

- one skeleton with Mixamo bone names (`Hips`, `Spine`, `LeftArm`, ...), standing in T-pose or A-pose
- face shapes, either the 15 Oculus visemes (`viseme_aa`, `viseme_O`, ...) or the 52 ARKit shapes
- about 100 000 triangles or fewer, and pictures of 2048 pixels or smaller

The app says what is missing. [TalkingHead's guide](https://github.com/met4citizen/TalkingHead#appendix-a-create-your-own-3d-avatar) explains how to prepare one in Blender. The four included characters were made with MakeHuman; the script is `tools/avatars/make_avatar.py`.

## Character and manner

The **Character** tab tells the model who it is: role, place, visitors, manner and special instructions. Write instructions as you would brief a new volunteer: "Always mention the 11 o'clock demonstration when someone asks about the steam engine."

**Names to listen for** helps the listening with names it often mishears. Names in your documents are known already.

## Carry an avatar to another PC

**Export** saves the look, the character and the documents in one `.openavatar` file; **Import** on the other PC brings it in. Cloned voices are not included, because the permission was given to you.
