# Security and privacy

## What visitors say

| | Kept? | Leaves the PC? |
|---|---|---|
| Sound from the microphone | Never. It is turned into text in memory and dropped. | Never, unless you enter the address of your own listening server |
| Text of questions and answers | For 90 days, except when somebody says that they want to harm themselves: that is never kept, for the Questions page. Settings, Privacy changes the time or switches it off. | Only with a cloud model: the question, the last few turns and matching passages from your documents |
| Name, face, device or location | Not asked for and not recorded | no |

The app sends no statistics and looks for no updates. ONNX Runtime's own usage reports and Ollama's online features are switched off.

Visitors should know that they are talking to a computer, so the display carries an "AI guide" label. If the avatar shows a real person, the label says "AI portrayal of ..." and cannot be switched off. A small notice beside the exhibit is a good idea, for example: "The guide listens only while you talk with it. Your voice is not recorded. The text of questions is kept for 90 days to improve the answers."

If a person says something private, delete it under **Questions**. With text keeping switched off, only counts and waiting times remain.

## Cloned voices

A voice cannot be cloned without the speaker's name and a confirmed permission, for somebody who has died from the family, a trust or an archive. Both are stored with the recording, together with the date and the purpose. Recordings are readable only by the user account that runs the app, are not part of exported avatars, and are deleted with the voice. They are part of backups, so keep backups in a safe place.

## Who can get in

- By default the engine answers only programs on the same PC (`127.0.0.1`).
- The Studio needs a key that is made at random, or a PIN that you set. After five wrong PINs an address must wait five minutes.
- Every display has its own link with its own secret. It can talk with its avatar, and nothing else. **Replace links** makes the old one useless.
- With **Settings, Network** switched on, other devices connect through HTTPS on a second port. The certificate is made on the PC. Plain HTTP stays closed to the network.
- Pages run under a strict content security policy: no code from other servers, no evaluated text. Other websites cannot call the engine; the address and the origin of every request are checked.
- API keys for cloud services are stored in `secrets.json` in the projects folder, readable only by your account. They are never shown again, not even in the Studio, and are not part of backups.

Use the network switch only on a network you trust. Do not make the ports reachable from the internet.

## Kiosks

- Set a PIN in the Runner. F10 and the hidden corner then ask for it every time, and after ten quiet minutes the set-up closes by itself. Without a PIN, anyone with a keyboard can change things, and other devices cannot open the set-up at all.
- **Project files** hold data, never programs. The Runner checks every part against its checksum, reads nothing outside the file's own folder, and refuses what does not belong there. They contain cloned voices and your documents, so treat them like the originals. API keys, visitors' questions and links are not in them.
- **Models files** contain programs for the answering model. The Runner accepts only those whose checksum is part of the app.
- **Pairing** needs a code that is shown on the kiosk for ten minutes; after five wrong ones it is gone. The code proves to both sides that nobody sits between them. After that, each side knows the other's key; another PC with the same address is refused. **Remove** ends it, on either side.
- A paired Studio can send projects and models, fetch questions, and let the kiosk show one of its displays. It cannot change the PIN or see the kiosk's API keys.

## Figures with motors

- The Animator opens its pages only on its own PC. Other devices need the PIN and the network switch, as in the Studio.
- Moving a motor needs the same sign-in as changing settings. The display of the avatar can only say how the avatar is held; ends, speed and stopping are decided by the Animator and the board.
- For eye contact and for acting, pictures of the camera are looked at in memory and thrown away. Only the places of faces are used. Nothing is stored or sent, and nobody is recognised.
- **Figure files** (`.oaf`) and **show files** (`.oas`) hold data, never programs.
- The emergency stop in the program is no replacement for a button that cuts the supply. See [The Animator](ANIMATOR.md#safety).

## Documents and models

- Instructions hidden inside documents are treated as text, not as orders. The model has no tools: the worst a bad document can do is a bad answer.
- Uploaded files are checked for type and size and read in the engine's own process. Add only documents from sources you trust.
- Downloads are compared with checksums that are part of the app. Models come from Ollama's registry, which checks its own.

## What the model may say

Answers can be wrong. The setting "Say so" (Avatars, Answers) limits the avatar to your documents and is the safest for facts about the museum. Prepared answers are spoken word for word. Rude and unfit questions are turned away in all four languages before they are answered; you choose the topics. How this works, and what it cannot do, stands in [Avatars](AVATARS.md#what-it-does-not-talk-about).

It must not be used for medical, legal or emergency advice.

## Report a problem

Please write to a.srivastava@ncsm.gov.in and not in a public issue. Say what you did, what happened, and which version you use.
