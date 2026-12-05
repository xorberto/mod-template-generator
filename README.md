# Minecraft Mod Template Generator

[![Web Generator](https://img.shields.io/badge/Web%20Generator-GitHub%20Pages-3fb950?style=for-the-badge)](https://xorberto.github.io/mod-template-generator/)

Interactive template generator for [`xorberto/mod-template`](https://github.com/xorberto/mod-template), with a Web version and a CLI version.

---

## Architecture

- **Template Repository (`xorberto/mod-template`)**: Contains the clean Minecraft multi-loader template.
- **Generator Repository (`xorberto/mod-template-generator`)**: Hosts the shared transformation engine (`generator/core.py`), local CLI (`init.py`), and GitHub Pages web app (`docs/`).

---

## Option 1: Web Generator

Use the live GitHub Pages generator in your browser:

👉 **[https://xorberto.github.io/mod-template-generator/](https://xorberto.github.io/mod-template-generator/)**

1. Pick your target **Minecraft Version** and **Mod Loaders** (any combination of NeoForge, Forge, and Fabric; single-loader selections generate a flattened standalone project).
2. Enter your Mod Name, Author(s), Maven Group, License, Versioning Schema, and optional features (Config Builder, Kotlin, Kotlin DSL).
3. Click **Download** to download a clean, ready-to-build `<mod-id>-<mc-version>.zip`.

---

## Option 2: Local CLI

Requires **Python 3.10+**

### Remote mode (fetches versions directly from `xorberto/mod-template`)

```bash
python3 init.py
```

Preview without writing files:

```bash
python3 init.py --dry-run
```

### Local template mode (reads a local `mod-template` checkout without modifying it)

```bash
python3 init.py --local-template ../mod-template --output ./my-mod
```

### In-place mode (run inside a cloned `mod-template` branch)

```bash
git clone -b 26.3 https://github.com/xorberto/mod-template.git my-mod
cd my-mod
python3 /path/to/mod-template-generator/init.py
```

### Non-interactive mode

```bash
python3 init.py --non-interactive \
  --branch 26.3 \
  --loaders neoforge,forge,fabric \
  --mod-name "ExampleMod" \
  --authors "Author" \
  --maven-group "com.example.examplemod" \
  --version-schema zerover \
  --license MIT
```

---

## Building the Generated Mod

```bash
./gradlew build
```

Built jars are output to `<loader>/build/libs/` for multi-loader projects (`neoforge/`, `forge/`, `fabric/`), or `build/libs/` for single-loader projects.
