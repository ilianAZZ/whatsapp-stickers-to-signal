<div align="center">

<img src="assets/icon.svg" alt="" width="112" height="112">

# WhatsApp stickers to Signal

**Move your WhatsApp stickers to Signal in one go: export them, pick the ones you want on a local page, and send them as a Signal sticker pack.**

![macOS](https://img.shields.io/badge/macOS-only-1b1d1c)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3a5bd9)
[![License: MIT](https://img.shields.io/badge/License-MIT-1faa59)](LICENSE)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/picker-dark.png">
  <img src="assets/picker-light.png" alt="The picker page: stickers grouped by favorites, recent, installed packs and chats, with an emoji under each selected one" width="800">
</picture>

</div>

## What it does

- **Finds your stickers** in the WhatsApp Mac app: favorites, recent ones, installed packs, and those received in your chats. You do not have to forward them to a group or open WhatsApp Web.
- **Converts them** to what Signal accepts, animated stickers included.
- **Lets you choose** on a page that runs on your Mac, with an emoji for each sticker.
- **Uploads the pack** to Signal and opens it in Signal Desktop, ready to install.

## Requirements

- macOS
- [WhatsApp for Mac](https://www.whatsapp.com/download), linked to your phone
- [Signal Desktop](https://signal.org/download/) in `/Applications`, linked to your phone
- [uv](https://docs.astral.sh/uv/), which installs Python and the dependencies by itself: `brew install uv`

Last tested with WhatsApp 27.1.19 and Signal Desktop 8.39.3.

## Usage

```bash
git clone https://github.com/ilianAZZ/whatsapp-stickers-to-signal.git
cd whatsapp-stickers-to-signal
uv run stickers.py
```

1. The stickers are exported and converted. This can take a few minutes when there are many animated ones.
2. The picker opens in your browser. Click the stickers you want, then set their emoji, the pack title and the author.
3. Click **Send to Signal** and confirm. Signal Desktop closes, reopens and closes again during the upload: leave it alone for about a minute.
4. Signal comes back on your new pack. Click **Install**.

<img src="assets/confirm.png" alt="The confirmation shown before the pack is sent to Signal" width="640">

> [!IMPORTANT]
> A Signal pack can not be edited or deleted once it is uploaded. Check your selection first.

### Options

| Command | What it does |
| --- | --- |
| `uv run stickers.py` | Export, convert, then open the picker |
| `uv run stickers.py --resume` | Reopen the last conversion, with your last selection ticked |
| `uv run stickers.py --dry-run` | Same picker, but **Send to Signal** only checks the stickers |

**Folder only** in the picker saves your selection to a `selection-*` folder without touching Signal. You can then add the images by hand in Signal Desktop (**File > Create/upload sticker pack**), or upload the folder later:

```bash
uv run upload_signal.py selection-20260101-120000 --title "My stickers" --author "Me"
```

To only get the original files out of WhatsApp:

```bash
uv run export_whatsapp.py my-stickers --packs --chats
```

## A sticker is missing

The script sees what WhatsApp has on your Mac, so a sticker that is only on your phone does not show up. Try one of these, then run `uv run stickers.py` again:

- add it to your favorites on your phone, since favorites sync to the Mac;
- open the chat that contains it in WhatsApp for Mac, so that it gets downloaded;
- open the sticker panel in WhatsApp for Mac, which downloads the installed packs.

`not recovered (link expired on WhatsApp's side)` means the sticker was seen in an old chat, but WhatsApp no longer serves the file and it is not on your Mac.

## Privacy

- **WhatsApp data is only read**, never changed. Stickers missing from your Mac are downloaded from WhatsApp's own servers.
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

**Export.** WhatsApp for Mac keeps its data in `~/Library/Group Containers/group.net.whatsapp.WhatsApp.shared`:

| Stickers | Where |
| --- | --- |
| Favorites | `AppState/*/AppState.sqlite`, `favoriteSticker` entries (protobuf) |
| Recent ones and installed packs | `Sticker.sqlite`, files in `stickers/` |
| Received in chats | `ChatStorage.sqlite`, files in `Message/Media/` |

When a file is not on the Mac, it is downloaded and decrypted with the media key stored next to it (HKDF-SHA256, then AES-256-CBC with an HMAC check). WhatsApp's animated `.was` stickers are zipped Lottie animations, exported as `.tgs`.

**Convert.** [sticker-convert](https://github.com/laggykiller/sticker-convert) brings each sticker within Signal's limits: 512 x 512 pixels, 300 KB, and 3 seconds for animations. Long or detailed animations lose some sharpness to fit.

**Upload.** Signal Desktop is started with a local debugging port, just long enough to read the account id and password from its state. The pack is then encrypted and uploaded with [signalstickers-client](https://github.com/signalstickers/signalstickers-client).

## Troubleshooting

| Message | What to do |
| --- | --- |
| `No WhatsApp data found` | Install WhatsApp for Mac, link your phone, and open the sticker panel once |
| `Operation not permitted` or `unable to open database file` | Allow your terminal in System Settings > Privacy & Security > Full Disk Access |
| `Credentials not found` | Open Signal Desktop and check that it is linked to your phone |
| `Signal does not close` | Quit Signal with Cmd+Q, then try again |

The script relies on how both apps store their data, so an update can break it. If that happens, please [open an issue](https://github.com/ilianAZZ/whatsapp-stickers-to-signal/issues) with the message and your app versions. Do not attach your stickers, your databases or your pack link.

## Credits and license

Built on [sticker-convert](https://github.com/laggykiller/sticker-convert) by laggykiller and [signalstickers-client](https://github.com/signalstickers/signalstickers-client) by Romain Ricard. They are downloaded when you run the script and keep their own licenses.

The code of this repository is under the [MIT license](LICENSE). The stickers in the screenshots were drawn for this project.

This is an independent project, not affiliated with or endorsed by WhatsApp, Meta or Signal. Only share stickers you have the right to share.
