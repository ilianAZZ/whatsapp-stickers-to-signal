<div align="center">

<img src="assets/icon.svg" alt="" width="112" height="112">

# WhatsApp stickers to Signal

**Move your WhatsApp stickers to Signal in one go: export them, pick the ones you want on a local page, and send them as a Signal sticker pack.**

![macOS, Windows, Linux](https://img.shields.io/badge/macOS%20%7C%20Windows%20%7C%20Linux-1b1d1c)
[![Tests](https://github.com/ilianAZZ/whatsapp-stickers-to-signal/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/ilianAZZ/whatsapp-stickers-to-signal/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-1faa59)](LICENSE)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/picker-dark.png">
  <img src="assets/picker-light.png" alt="The picker page: stickers grouped by favorites, recent, installed packs and chats, with an emoji under each selected one" width="800">
</picture>

</div>

## What it does

- **Finds your stickers** in the WhatsApp app you already use, on Mac and Windows: favorites, recent ones, and those received in your chats. There is no QR code to scan, and no need to forward them one by one to a group.
- **Converts them** to what Signal accepts, animated stickers included.
- **Lets you choose** on a page that runs on your computer, with an emoji for each sticker.
- **Uploads the pack** to Signal and opens it in Signal Desktop, ready to install.

## Requirements

- [Signal Desktop](https://signal.org/download/), linked to your phone
- [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs Python and the dependencies by itself
- WhatsApp, read in one of these ways:

| | macOS | Windows | Linux |
| --- | --- | --- | --- |
| The [WhatsApp app](https://www.whatsapp.com/download), linked to your phone | Default | Default | Does not exist |
| WhatsApp Web, in Chrome, Chromium, Edge, Brave or Vivaldi: links a new device with a QR code | Yes | Yes | Default |
| A folder of stickers, or a chat exported as `.zip` | Yes | Yes | Yes |

> [!NOTE]
> The Mac route has been used for real. The Windows app and WhatsApp Web routes are new: they were tested with the real app and the real page, but with made-up stickers and no linked account. Please [open an issue](https://github.com/ilianAZZ/whatsapp-stickers-to-signal/issues) if it does not find your stickers.

## Usage

```bash
git clone https://github.com/ilianAZZ/whatsapp-stickers-to-signal.git
cd whatsapp-stickers-to-signal
uv run stickers.py
```

1. The script reads WhatsApp:
   - **Mac:** nothing to do.
   - **Windows:** WhatsApp closes, reopens for about a minute, then comes back as it was. Leave it alone until then.
   - **Linux:** WhatsApp Web opens in its own window. The first time, scan the QR code: **WhatsApp > Linked devices > Link a device**.
2. The stickers are exported and converted. This can take a few minutes when there are many animated ones.
3. The picker opens in your browser. Click the stickers you want, then set their emoji, the pack title and the author.
4. Click **Send to Signal** and confirm. Signal Desktop closes, reopens and closes again during the upload: leave it alone for about a minute.
5. Signal comes back on your new pack. Click **Install**.

<img src="assets/confirm.png" alt="The confirmation shown before the pack is sent to Signal" width="640">

> [!IMPORTANT]
> A Signal pack can not be edited or deleted once it is uploaded. Check your selection first.

### Options

| Option | What it does |
| --- | --- |
| `--resume` | Reopen the last conversion, with your last selection ticked |
| `--dry-run` | Same picker, but **Send to Signal** only checks the stickers |
| `--source app` or `web` | Read the WhatsApp app, or WhatsApp Web. By default, the app if it is installed |
| `--stickers PATH` | Use a folder of stickers, or a chat exported as `.zip`, instead of WhatsApp |
| `--whatsapp PATH` | On a Mac, the data folder of WhatsApp. On Windows, its program, if it is not found |
| `--browser PATH` | Browser used for WhatsApp Web |
| `--browser-profile PATH` | Where the WhatsApp Web session is kept |
| `--signal PATH` | Signal Desktop, if it is not found: a program, a `.app`, an AppImage, or `flatpak` |
| `--signal-profile PATH` | Data folder of Signal Desktop, if you moved it |
| `--output PATH` | Where to keep the converted stickers and your selections |
| `--title`, `--author`, `--default-emoji` | What the picker proposes for the pack |

For example:

```bash
uv run stickers.py --stickers "WhatsApp Chat.zip" --signal ~/Apps/signal-desktop.AppImage
```

To keep your settings, copy `config.example.toml` to `config.toml` and edit it. An option given on the command line wins over the file.

**Folder only** in the picker saves your selection to a `selection-*` folder without touching Signal. You can then add the images by hand in Signal Desktop (**File > Create/upload sticker pack**), or upload the folder later:

```bash
uv run upload_signal.py selection-20260101-120000 --title "My stickers" --author "Me"
```

To only get the original files out of WhatsApp:

```bash
uv run export_whatsapp.py my-stickers
```

## A sticker is missing

WhatsApp deletes the files from its servers after about 30 days. After that, the script depends on what is still on your computer, or on what WhatsApp can get back from your phone. Try one of these, then run the script again:

- send the sticker to yourself, or add it to your favorites on your phone;
- on a Mac, open the chat that contains it in WhatsApp, and open the sticker panel to download the installed packs;
- on Windows and with WhatsApp Web, keep your phone on and connected during the export;
- export a chat with its media from your phone, and use `--stickers` with the `.zip` file. On Android, you can also copy the `WhatsApp Stickers` folder from `Android/media/com.whatsapp/WhatsApp/Media`.

## Privacy

- **WhatsApp data is only read**, never changed. Missing stickers are downloaded from WhatsApp's own servers.
- **On Windows, WhatsApp runs with a local debugging port** while it is read, which other programs of your computer could use during that time. It is then restarted without it, and no setting is changed.
- **The WhatsApp Web session**, if you use that route, stays on your computer, in the `.whatsapp-web` folder, so that you only scan the QR code once. Whoever has this folder can read your chats. To end it, remove the device in **WhatsApp > Linked devices** and delete the folder.
- **Your Signal credentials** are needed to upload a pack. The script reads them from your own Signal Desktop, keeps them in memory, and sends them to `chat.signal.org` only. They are never printed or saved.
- **The picker** listens on `127.0.0.1` only, and stops with Ctrl+C.
- **Anyone who has the link of a pack can see all of it**, and so can people you send one of its stickers to. The link is kept in `signal-link.txt`, in your selection folder. Think twice before you upload stickers showing people you know.

## How it works

| Step | Script | Result |
| --- | --- | --- |
| 1. Export | `export_whatsapp.py` | Your stickers as WebP and Lottie files |
| 2. Convert | `sticker-convert` | PNG and APNG files that Signal accepts |
| 3. Pick | `stickers.py` | A `selection-*` folder |
| 4. Upload | `upload_signal.py` | A pack to install in Signal |

`stickers.py` runs all four.

**Export.** All the ways of reading WhatsApp give the same thing: files, or a link and the key to decrypt them (HKDF-SHA256, then AES-256-CBC with an HMAC check).

| Stickers | WhatsApp for Mac, in `~/Library/Group Containers/group.net.whatsapp.WhatsApp.shared` | WhatsApp for Windows and WhatsApp Web, tables of the page |
| --- | --- | --- |
| Favorites | `AppState/*/AppState.sqlite`, `favoriteSticker` entries (protobuf) | `favorite-stickers` |
| Recent ones | `Sticker.sqlite`, files in `stickers/` | `recent-stickers` |
| Installed packs | `Sticker.sqlite`, files in `stickers/` | Not read |
| Received in chats | `ChatStorage.sqlite`, files in `Message/Media/` | `message` |

WhatsApp for Windows encrypts its files, but its window is the WhatsApp Web page, shown by WebView2. The script starts the app with `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=...`, [a setting documented by Microsoft](https://learn.microsoft.com/en-us/microsoft-edge/webview2/how-to/debug-visual-studio-code), and the page's own code reads the tables. WhatsApp Web is read the same way, in a browser. WhatsApp's animated `.was` stickers are zipped Lottie animations, exported as `.tgs`.

**Convert.** [sticker-convert](https://github.com/laggykiller/sticker-convert) brings each sticker within Signal's limits: 512 x 512 pixels, 300 KB, and 3 seconds for animations. Long or detailed animations lose some sharpness to fit.

**Upload.** Signal Desktop is started with a local debugging port, just long enough to read the account id and password from its state. The pack is then encrypted and uploaded with [signalstickers-client](https://github.com/signalstickers/signalstickers-client).

## Troubleshooting

| Message | What to do |
| --- | --- |
| `No WhatsApp data in ...` | On a Mac, install WhatsApp, link your phone, and open the sticker panel once. Or use `--source web` |
| `Operation not permitted` or `unable to open database file` | On a Mac, allow your terminal in System Settings > Privacy & Security > Full Disk Access |
| `Windows does not allow this from an administrator terminal` | Open a normal terminal: WebView2 ignores the debugging port of apps started as administrator |
| `WhatsApp does not let the script read its page` | Update WhatsApp from the Microsoft Store. Or use `--source web` |
| `WhatsApp is still running` | On Windows, right-click the WhatsApp icon near the clock, then **Quit** |
| `Signal Desktop not found`, `No Chrome, Chromium...` | Give the path with `--signal` or `--browser` |
| `Credentials not found` | Open Signal Desktop and check that it is linked to your phone |
| `Signal is still running` | Quit Signal: File > Exit, or Cmd+Q on a Mac. It may still be in the system tray |
| `WhatsApp changed` | Look for a newer version of this script, or open an issue |

The script relies on how WhatsApp and Signal store their data, so an update can break it. If that happens, please [open an issue](https://github.com/ilianAZZ/whatsapp-stickers-to-signal/issues) with the message and your app versions. Do not attach your stickers, your databases or your pack link.

## Tests

The tests run on macOS, Windows and Linux, and start the real Signal Desktop on an empty profile. On Windows, they also read made-up stickers from the real WhatsApp app. No account is used. The command is at the top of `tests/test_stickers.py`.

## Credits and license

Built on [sticker-convert](https://github.com/laggykiller/sticker-convert) by laggykiller and [signalstickers-client](https://github.com/signalstickers/signalstickers-client) by Romain Ricard. They are downloaded when you run the script and keep their own licenses.

The code of this repository is under the [MIT license](LICENSE). The stickers in the screenshots were drawn for this project.

This is an independent project, not affiliated with or endorsed by WhatsApp, Meta or Signal. Only share stickers you have the right to share.
