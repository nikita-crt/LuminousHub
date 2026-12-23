<div align="center">
  <img src="assets/logo_120.png" width="110" alt="Luminous Hub logo">

  # Luminous Hub

  **All-in-one PSP `EBOOT.PBP` updater & health checker for all 6 Luminous Series visual novels.**

  Detects your PSP, checks GitHub Releases for the latest builds, and updates installed `EBOOT.PBP` files in one click — **never touches your `data/` packs or save files**.
</div>

---

## Download

Grab the latest binary from [GitHub Releases](https://github.com/nikita-crt/LuminousHub/releases):

- **Windows:** `LuminousHub.exe`
- **Linux:** `LuminousHub-x86_64.AppImage` (`chmod +x LuminousHub-x86_64.AppImage`)

## Supported Ports

| Project | Game |
| --- | --- |
| **Luminous Rabbit** | *Yosuga no Sora* |
| **Luminous Rabbits** | *Haruka na Sora* |
| **Luminous Song** | *Saya no Uta* |
| **Luminous Milk** | *Milk inside a bag of milk* |
| **Luminous Prohibited** | *euphoria* |
| **Luminous Black** | *Bible Black* |

## Usage

### GUI
Run `LuminousHub.exe`, `LuminousHub-x86_64.AppImage`, or:
```bash
python3 luminous_hub.py
```

### CLI (zero `tkinter` required)
```bash
python3 luminous_hub.py --list
python3 luminous_hub.py --scan /run/media/$USER/PSP
python3 luminous_hub.py --update-all /run/media/$USER/PSP
```

## License

MIT License. Zero copyrighted game assets are included, bundled, or uploaded.
