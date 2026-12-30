<div align="center">

<img src="assets/logo_120.png" alt="Luminous Hub logo" width="120">

# Luminous Hub

**All-in-one PSP `EBOOT.PBP` updater & health checker for all 11 Luminous Series visual novels.**

![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20CLI-informational)
![Language](https://img.shields.io/badge/language-Python%203-3776AB)
![Version](https://img.shields.io/badge/version-v0.2.6-blue)
![Assets](https://img.shields.io/badge/game%20files-not%20included-green)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

</div>

> [!CAUTION]
> **18+ / NSFW & Sensitive Content Notice**
>
> **Luminous Hub** only checks and updates open-source homebrew `EBOOT.PBP` files — it contains **zero copyrighted or NSFW content**. However, most supported titles in the *Luminous Series* are adult visual novels (**18+ / NSFW**) or contain sensitive psychological/horror/occult themes. Check each project's own warning before installing.

---

## Download

Grab the latest release from **[GitHub Releases](https://github.com/nikita-crt/LuminousHub/releases/latest)**:

- **Windows:** `LuminousHub-Windows.zip` (extract and run `LuminousHub\LuminousHub.exe`).
  - *Note:* If Windows Defender flags the unsigned PyInstaller executable as a false positive, you can run `python luminous_hub.py` directly from source instead.
- **Linux:** `LuminousHub-x86_64.AppImage` (`chmod +x LuminousHub-x86_64.AppImage`)

## Features

- **Auto-detects PSP** on Windows & Linux (hardened for SD cards whose volume label is `PSP`).
- **Scans all 11 ports** (`EBOOT.PBP`, scene counts, `voice.pak` cue counts).
- **Live update status badges:** shows **`✓ Up to date`** (green) vs **`↑ Update available`** (gold) per installed game.
- **One-click updates** directly from GitHub Releases — verifies the `\x00PBP` header before replacing `EBOOT.PBP`.
- **Self-update button (`Update Hub`)** to update Luminous Hub itself from inside the app.
- **Safe by design:** never touches your `data/` packs or save files.

## CLI Usage (zero `tkinter` required)

```bash
python3 luminous_hub.py --list
python3 luminous_hub.py --scan /run/media/$USER/PSP
python3 luminous_hub.py --update-all /run/media/$USER/PSP
```

---

## Luminous Series

| Project | Target | Themes | Latest |
| --- | --- | --- | --- |
| **[Luminous Rabbit](https://github.com/nikita-crt/LuminousRabbit)** | *Yosuga no Sora* (KiriKiri 2) | Sora Summer / Twilight Haruka | `v1.9.34` |
| **[Luminous Rabbits](https://github.com/nikita-crt/LuminousRabbits)** | *Haruka na Sora* (Entis GLS) | Sora Summer / Twilight Haruka | `v0.1.31` |
| **[Luminous Song](https://github.com/nikita-crt/LuminousSong)** | *Saya no Uta* (Nitroplus NPA) | Crimson Song / Saya Mist | `v0.1.27` |
| **[Luminous Milk](https://github.com/nikita-crt/LuminousMilk)** | *Milk inside a bag of milk* (Ren'Py) | Milk Void / Milk Static | `v0.1.23` |
| **[Luminous Prohibited](https://github.com/nikita-crt/LuminousProhibited)** | *euphoria* (YU-RIS v474) | Prohibited Slate / Clinical White | `v0.1.27` |
| **[Luminous Black](https://github.com/nikita-crt/LuminousBlack)** | *Bible Black* (ActiveSoft A98) | Obsidian Gold / Crimson Ritual | `v0.1.29` |
| **[Luminous Agape](https://github.com/nikita-crt/LuminousAgape)** | *Maggot Baits* (YU-RIS v481) | Agape Amber / Amber Parchment | `v0.1.28` |
| **[Luminous Dead](https://github.com/nikita-crt/LuminousDead)** | *Dead Days* (YU-RIS v500) | Dead Ash / Overcast Mist | `v0.1.28` |
| **[You Me and Luminous](https://github.com/nikita-crt/YouMeAndLuminous)** | *You and Me and Her* (Nitroplus NPK3) | Miyuki Rose / Sakura Daylight | `v0.3.22` |
| **[Luminous Muramasa](https://github.com/nikita-crt/LuminousMuramasa)** | *Full Metal Daemon Muramasa* (Nitroplus NPK3) | Forged Crimson / Ivory Washi | `v0.1.30` |
| **[Luminous Clown](https://github.com/nikita-crt/LuminousClown](https://github.com/nikita-crt/LuminousClown)** | *Gore Screaming Show* (Black Cyc GPK/SPT) | Carnival Crimson / Porcelain Big-Top | `v0.1.32` |
| **[Luminous Hub](https://github.com/nikita-crt/LuminousHub)** | All-in-one PSP `EBOOT.PBP` Updater | Detects PSP, update status & self-update | `v0.2.6` |

---

## License

MIT License. Zero copyrighted game assets are included, bundled, or uploaded.
