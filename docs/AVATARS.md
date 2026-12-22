# Avatars

Open **Avatars, New avatar**. The picture on the left is live: change something and see it, press **Speak** and hear it. Displays follow as soon as you save.

| Kind | Good for | You need |
|---|---|---|
| 3D character | screens, holograms, VR; whole body with gestures | nothing; six are included, or your own model |
| Talking photo | a founder, a scientist, a colleague | one sharp photo, and permission |
| Illustrated | children's galleries, slow PCs | nothing; choose hair, colours, glasses and so on |
| Robot | technology galleries, slow PCs | nothing; choose the colours |

## Talking photo

Use a photo from the front, eyes open, mouth closed, with even light, at least 800 pixels wide. The app finds the face by itself; the photo never leaves the PC. For holograms, use a PNG with a transparent background.

Use only pictures of people who agreed to it, or of historical people whose picture you are allowed to use. Make clear on the exhibit label that the words are not theirs.

## Your own 3D character

Open **Look, Add your own**, or drop the file on the characters. The app takes GLB, GLTF, VRM, FBX, OBJ, PLY and STL, with their pictures beside them. It then does what is missing:

| The model has | What happens |
|---|---|
| skeleton, face shapes | used as it is |
| skeleton, no face shapes (Mixamo, many downloads) | the mouth is cut open, gets teeth and a tongue, and the eyes learn to blink |
| no skeleton (a scan, a statue, a bust) | the head turns and nods on its neck, lips and eyelids move, no arm gestures |
| no recognisable face | the body moves; the app tells you that lips are not possible |

Look at the result in the dialog. **Height of the lips** helps when the mouth opens a little above or below the real one. **Statue: no teeth** suits stone, bronze and plaster. **Keep the body still** moves only head and face, as with a bust. The finished character is stored in your projects folder, travels with an exported avatar, and can be used by several avatars.

Keep models below about 100 000 triangles; larger ones are simplified. Use only models that you may use. From a terminal: `openavatar character add my-model.glb --name "Our guide"` for files that can speak already.

The six included characters were made with MakeHuman; the script is `tools/avatars/make_avatar.py`.

## A real person

For somebody from history, or somebody who agreed to it: **Character, A real person**.

- **Speaks as this person** ("I built the dam") or **about this person** ("he built the dam").
- **Lived until** tells the avatar what came after its time.
- **Written by this person**: tick the books and letters in which "I" means them.
- **Who gave permission** is for your records.

The display then always says "AI portrayal of ...", whatever the display's own setting is. The avatar is told to take everything about the person's life, work and views from your documents, to invent no quotations, and to say openly that it is an AI when somebody asks. Only one step remains yours: a curator should read what it says.

## Front desk

The **Front desk** tab holds what a receptionist knows by heart: opening hours, tickets, shows, places, contact and a notice for today. The avatar always knows all of it, without searching. What is open now and which show comes next is worked out from the clock, not guessed. Empty fields are answered with "please ask at the ticket counter".

**Questions to tap** appear on the display while nobody is talking, up to six for each language.

## What it does not talk about

Under **Character** you choose the topics that the avatar declines: insults, sex, weapons and harm, hate, politics, religious opinions, private details, and tricks on the AI. All are switched on at first. Add your own in words, such as "the price of the new building", or as a list of words.

Each question is checked before it is answered:

1. against words and phrases in all four languages, also in disguised spelling;
2. by the answering model, which names the topic while it writes the answer (with a large graphics card or a cloud model; elsewhere with **Always wait for the second check**);
3. by the model again, which may refuse instead of answering;
4. sentence by sentence before anything is spoken.

The avatar then says one polite line. After three such questions in a row it takes a break of half a minute. **Questions, Turned away** shows what was stopped and why, so that you can see mistakes. Honest questions about science, medicine, the human body and history pass on purpose. In a test with 87,599 questions from a public English question set, the first check stopped 6, all about sex, slurs or the existence of God; none of the 1,190 Hindi questions was stopped.

If someone says that they want to harm themselves, the avatar does not answer the question. It asks them to talk to your staff and names the free helpline Tele-MANAS, 14416. The Studio shows a notice, and what was said is not kept. No filter is perfect: keep staff within reach.

## Character and manner

The **Character** tab tells the model who it is: role, place, visitors, manner and special instructions. Write instructions as you would brief a new volunteer: "Always mention the 11 o'clock demonstration when someone asks about the steam engine."

**Names to listen for** helps the listening with names it often mishears. Names in your documents are known already.

## Carry an avatar to another PC

**Export** saves the look, the character and the documents in one `.openavatar` file; **Import** on the other PC brings it in. Cloned voices are not included, because the permission was given to you.
