# Install

This is for Ubuntu and other Linux systems. For other PCs see [On Windows and macOS](WINDOWS-MACOS.md). The first start, checking the PC and the command line work the same there.

## 1. Graphics driver

With an NVIDIA card, check that the driver works:

```bash
nvidia-smi
```

If the command is missing:

```bash
sudo ubuntu-drivers install
sudo reboot
```

Without a graphics card everything works except fast local answers. Use a cloud service for those (Engines, Answers).

## 2. The app

```bash
cd ~/Downloads
sha256sum -c SHA256SUMS --ignore-missing
sudo apt install ./OpenAvatar-Studio-1.3.1-amd64.deb
```

This is the Studio, for the PC on which you work. The PCs in the gallery get the smaller Runner, see [The Runner](RUNNER.md). Physical figures with motors need the Animator, see [The Animator](ANIMATOR.md). Both can be on the same PC, for example to try a project before you carry it over; then they share the answering model.

`apt` also installs Tesseract, which reads scanned PDFs in English, Hindi, Kannada and Assamese.

On other distributions use the AppImage:

```bash
chmod +x OpenAvatar-Studio-1.3.1-x86_64.AppImage
./OpenAvatar-Studio-1.3.1-x86_64.AppImage
```

On Ubuntu the `.deb` is the better choice. AppImages need `sudo apt install libfuse2t64` there, and Ubuntu's protection rules stop them from using the browser's own sandbox.

## 3. First start

```bash
openavatar-studio
```

1. **Folders.** Choose where models and projects go, for example `/projects/OpenAvatar-Studio/models` and `/projects/OpenAvatar-Studio/projects`. The app checks free space and write access first.
2. **Downloads.** Press **Download all**. Interrupted downloads continue where they stopped, and every file is compared with its checksum.
3. **Try it.** On the Home page, open the display and ask Asha about the sample museum: "When was the Harrowgate engine built?"

| Folder | What is in it | Size |
|---|---|---|
| Models | speech models, voices, the answering model, Ollama | 5 to 15 GB; can be downloaded again |
| Projects | avatars, cloned voices, documents, conversations, displays, backups | small; keep a backup |

To move them later, open **Settings, Folders**. Files are copied, each copy is compared with its original, and only then is the original removed. From a terminal, with the app closed:

```bash
openavatar storage                                     # shows both folders
openavatar storage --models /mnt/ssd2/openavatar/models   # moves the models
```

If a folder is on a drive that is not connected, the app says so and starts nothing in its place.

## 4. Check the PC

```bash
openavatar doctor --speed
```

The last lines show the wait in each language, from the visitor's last word to the avatar's first sound. If it is too long:

- Use a smaller answering model: `openavatar models get answer-gemma4-e4b`, then choose it under Engines, Answers.
- Look at the graphics memory on the Home page. If it is full, the model runs partly on the processor and becomes slow. Close other programs that use the card.
- Under Displays, set Patience to "quick", or use "While held" for listening.

## Using the Ollama you already have

OpenAvatar Studio runs its own copy of Ollama on a private port, so that models land in your models folder. To use the one that is already on the PC, open Engines, Answers and choose **In the Ollama already on this PC**. Models you pulled there appear at once:

```bash
ollama pull gemma4:12b
ollama pull bge-m3
```

## Command line

| Command | What it does |
|---|---|
| `openavatar doctor --speed` | checks everything and measures the wait |
| `openavatar models list` | shows what can be installed, with sizes and licences |
| `openavatar models get recommended` | installs the set that suits this PC |
| `openavatar models remove NAME` | removes one |
| `openavatar storage` | shows or moves the folders |
| `openavatar backup FILE.zip` | saves everything except models and keys |
| `openavatar restore FILE.zip` | brings a backup back |
| `openavatar project save NAME FILE.oav` | writes a project file for the Runner |
| `openavatar serve --open` | runs without the desktop app, in your browser |

On a PC without a screen, run it as a service:

```bash
mkdir -p ~/.config/systemd/user
tee ~/.config/systemd/user/openavatar.service <<'EOF'
[Unit]
Description=OpenAvatar Studio engine
After=network-online.target

[Service]
ExecStart=/usr/bin/openavatar serve --port 8765 --port-fixed
Restart=on-failure

[Install]
WantedBy=default.target
EOF
systemctl --user enable --now openavatar
loginctl enable-linger "$USER"
journalctl --user -u openavatar -n 20
```

The log shows the address with the key for signing in. To work in the Studio from another PC, switch on Settings, Network and set a PIN first.

## Update

Install the new `.deb` over the old one. Your folders stay. The database is copied before every start; ten copies are kept in `backups` in the projects folder.

## Remove

```bash
sudo apt remove openavatar-studio
```

Your two folders are not touched. The app remembers them in `~/.config/openavatar-studio/storage.json`. To remove everything:

```bash
cat ~/.config/openavatar-studio/storage.json    # the two folders; delete them yourself if you no longer need them
rm -r ~/.config/openavatar-studio "$HOME/.config/OpenAvatar Studio"
```

## Problems

| What you see | What to do |
|---|---|
| "No microphone was found" | `wpctl status` lists sound devices; `wpctl set-default NUMBER` chooses one. The display notices a new microphone by itself. The message leaves the display after a few seconds; the Home page of the Studio goes on naming the display that cannot hear. |
| The avatar answers itself or stops in the middle of a sentence | The microphone hears the speaker. Turn the sound down, move the microphone away from it, or set Interrupting to "By tapping". |
| Answers take many seconds | Run `openavatar doctor --speed`. If the graphics memory is full, choose a smaller model. |
| "The engine did not start" | The dialog shows the reason. The log is in `logs/engine.log` in the projects folder. |
| A PDF is "not read" | It may be protected or damaged. Print it to a new PDF and add that. For scans, check that Tesseract is installed. |
| The picture is jerky | `glxinfo -B` should name your graphics card, not "llvmpipe". Otherwise reinstall the driver. The robot and the illustrated avatar need the least. |
