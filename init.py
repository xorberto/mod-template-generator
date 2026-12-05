#!/usr/bin/env python3
"""Interactive and non-interactive initializer for the Minecraft mod template.

Supports:
- In-place mode when run inside a cloned template repository.
- Remote fetch mode (--remote or standalone) fetching branches from GitHub.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import types
import urllib.error
import urllib.parse
import urllib.request
import uuid

DEFAULT_TEMPLATE_REPO = "xorberto/mod-template"
DEFAULT_REPO = DEFAULT_TEMPLATE_REPO
DEFAULT_GENERATOR_REPO = "xorberto/mod-template-generator"
DEFAULT_GENERATOR_BRANCH = "main"

_SKIP_DIRS = frozenset(
    {
        ".git",
        ".gradle",
        ".idea",
        "build",
        "run",
        "runs",
        "out",
        "__pycache__",
        "release-artifacts",
    }
)


def _load_local_core():
    """Load generator.core from beside init.py if present, else return None."""
    script_dir = Path(__file__).resolve().parent
    core_file = script_dir / "generator" / "core.py"
    if not core_file.is_file():
        return None
    if str(script_dir) not in sys.path:
        sys.path.insert(0, str(script_dir))
    from generator import core  # type: ignore

    return core


def _load_core_from_bytes(core_bytes: bytes):
    """Dynamically load generator/core.py from bytes (for standalone --remote)."""
    module = types.ModuleType("generator.core")
    module.__file__ = "<remote>/generator/core.py"
    sys.modules["generator.core"] = module
    exec(compile(core_bytes.decode("utf-8"), module.__file__, "exec"), module.__dict__)
    return module


def _fetch_remote_core(generator_repo: str, generator_branch: str):
    """Fetch generator/core.py from the generator repository when run standalone."""
    encoded_branch = urllib.parse.quote(generator_branch, safe="/")
    url = f"https://raw.githubusercontent.com/{generator_repo}/{encoded_branch}/generator/core.py"
    return _load_core_from_bytes(_http_get_bytes(url, timeout=30))


def _load_core_with_fallback(generator_repo: str, generator_branch: str):
    core = _load_local_core()
    if core is not None:
        return core
    return _fetch_remote_core(generator_repo, generator_branch)


def _github_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "mod-template-init/1.0",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _http_get_bytes(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers=_github_headers())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} fetching {url}: {body[:240]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error fetching {url}: {exc.reason}") from exc


def _version_sort_key(branch_name: str) -> tuple[int, tuple[int, ...], str]:
    parts = re.findall(r"\d+", branch_name)
    if parts:
        return (1, tuple(int(p) for p in parts), branch_name)
    return (0, (), branch_name)


def fetch_github_branches(repo: str) -> list[str]:
    """Fetch and sort non-pages branch names from GitHub."""
    url = f"https://api.github.com/repos/{repo}/branches?per_page=100"
    try:
        raw = _http_get_bytes(url)
    except RuntimeError as exc:
        if "HTTP 403" in str(exc) or "HTTP 429" in str(exc):
            raise RuntimeError(
                f"{exc}\nTip: pass --branch <version> (e.g. --branch 26.3) to bypass the GitHub API, or set GITHUB_TOKEN."
            ) from exc
        raise
    data = json.loads(raw.decode("utf-8"))
    branches = [
        item["name"]
        for item in data
        if isinstance(item, dict)
        and isinstance(item.get("name"), str)
        and item["name"] != "gh-pages"
    ]
    branches.sort(key=_version_sort_key, reverse=True)
    return branches


def download_branch_zip(repo: str, branch: str) -> bytes:
    """Download a GitHub branch archive as zip bytes."""
    encoded_branch = urllib.parse.quote(branch, safe="/")
    url = f"https://codeload.github.com/{repo}/zip/refs/heads/{encoded_branch}"
    return _http_get_bytes(url, timeout=60)


def _is_template_repo(cwd: Path) -> bool:
    return (cwd / "gradle.properties").is_file() and (
        (cwd / "settings.gradle").is_file() or (cwd / "settings.gradle.kts").is_file()
    )


def _collect_local_files(root: Path) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        current = Path(dirpath)
        for filename in sorted(filenames):
            if filename.endswith((".pyc", ".pyo")):
                continue
            full_path = current / filename
            rel = full_path.relative_to(root).as_posix()
            files[rel] = full_path.read_bytes()
    return files


def _infer_git_urls(root: Path) -> tuple[str, str, str]:
    """Infer (homepage, sources, issues) from origin remote if not xorberto/mod-template."""
    if not (root / ".git").exists():
        return ("", "", "")
    try:
        proc = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            return ("", "", "")
        remote = proc.stdout.strip()
    except OSError:
        return ("", "", "")

    m = re.match(
        r"^(?:https?://github\.com/|git@github\.com:)([^/]+/[^/]+?)(?:\.git)?/?$",
        remote,
    )
    if not m:
        return ("", "", "")
    slug = m.group(1)
    if slug.lower() == DEFAULT_REPO.lower():
        return ("", "", "")
    repo_url = f"https://github.com/{slug}"
    return (repo_url, repo_url, f"{repo_url}/issues")


def _prompt_text(
    label: str,
    default: str = "",
    validator=None,
    required: bool = False,
) -> str:
    while True:
        suffix = f" [{default}]" if default else ""
        raw = input(f"{label}{suffix}: ").strip()
        value = raw if raw else default
        if required and not value:
            print("  Error: a value is required.")
            continue
        if validator is not None:
            err = validator(value)
            if err:
                print(f"  Error: {err}")
                continue
        return value


def _prompt_yes_no(label: str, default: bool = True) -> bool:
    hint = "Y/n" if default else "y/N"
    while True:
        raw = input(f"{label} [{hint}]: ").strip().lower()
        if not raw:
            return default
        if raw in ("y", "yes"):
            return True
        if raw in ("n", "no"):
            return False
        print("  Please enter 'y' or 'n'.")


def _prompt_choice(label: str, options: list[str], default_index: int = 0) -> str:
    print(f"\n{label}:")
    for idx, option in enumerate(options, start=1):
        marker = " (default)" if idx - 1 == default_index else ""
        print(f"  {idx}. {option}{marker}")
    while True:
        raw = input(f"Select [1-{len(options)}] (default {default_index + 1}): ").strip()
        if not raw:
            return options[default_index]
        if raw.isdigit():
            num = int(raw)
            if 1 <= num <= len(options):
                return options[num - 1]
        if raw in options:
            return raw
        print(f"  Invalid choice. Enter a number between 1 and {len(options)}.")


def _prompt_multi_choice(
    label: str,
    options: list[tuple[str, str]],
    default_values: list[str],
) -> list[str]:
    print(f"\n{label} (comma-separated numbers or names):")
    for idx, (val, display) in enumerate(options, start=1):
        marker = " [default]" if val in default_values else ""
        print(f"  {idx}. {display}{marker}")
    default_nums = ",".join(
        str(idx) for idx, (val, _) in enumerate(options, start=1) if val in default_values
    )
    by_name = {val.lower(): val for val, _ in options}
    by_display = {display.lower(): val for val, display in options}
    while True:
        raw = input(f"Select [{default_nums}]: ").strip()
        if not raw:
            return list(default_values)
        selected: list[str] = []
        invalid: list[str] = []
        for token in raw.split(","):
            tok = token.strip()
            if not tok:
                continue
            if tok.isdigit():
                num = int(tok)
                if 1 <= num <= len(options):
                    val = options[num - 1][0]
                    if val not in selected:
                        selected.append(val)
                    continue
            low = tok.lower()
            if low in by_name:
                val = by_name[low]
                if val not in selected:
                    selected.append(val)
                continue
            if low in by_display:
                val = by_display[low]
                if val not in selected:
                    selected.append(val)
                continue
            invalid.append(tok)
        if invalid:
            print(f"  Invalid selection(s): {', '.join(invalid)}.")
            continue
        if not selected:
            print("  Please select at least one option.")
            continue
        return selected


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Initialize a multi-loader Minecraft mod from mod-template."
    )
    parser.add_argument(
        "--remote",
        action="store_true",
        help="Fetch template from GitHub branches instead of transforming the current directory.",
    )
    parser.add_argument(
        "--local-template",
        default="",
        help="Path to a local template directory to read from without modifying it.",
    )
    parser.add_argument(
        "--repo",
        default=DEFAULT_TEMPLATE_REPO,
        help=f"GitHub template repository in owner/name format (default: {DEFAULT_TEMPLATE_REPO}).",
    )
    parser.add_argument(
        "--generator-repo",
        default=DEFAULT_GENERATOR_REPO,
        help=f"GitHub generator repository for standalone remote core.py (default: {DEFAULT_GENERATOR_REPO}).",
    )
    parser.add_argument(
        "--generator-branch",
        default=DEFAULT_GENERATOR_BRANCH,
        help=f"Branch of generator repository for standalone remote core.py (default: {DEFAULT_GENERATOR_BRANCH}).",
    )
    parser.add_argument(
        "--branch",
        default="",
        help="Branch / Minecraft version to fetch in --remote mode.",
    )
    parser.add_argument(
        "--output",
        "-o",
        default="",
        help="Output directory for --remote mode (default: ./<mod_id>).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview all changes and run leftover-placeholder audit without writing files.",
    )
    parser.add_argument(
        "--non-interactive",
        "-y",
        action="store_true",
        help="Run without interactive prompts using CLI flags and derived defaults.",
    )

    parser.add_argument("--mod-name", default="", help="Mod display name (e.g. 'ExampleMod').")
    parser.add_argument("--mod-id", default="", help="Mod ID (lowercase).")
    parser.add_argument("--authors", default="", help="Comma-separated mod author(s) (e.g. 'Author').")
    parser.add_argument("--maven-group", default="", help="Maven group (e.g. com.example.examplemod).")
    parser.add_argument("--main-class", default="", help="PascalCase entrypoint class prefix (auto-derived from Mod Name).")
    parser.add_argument("--description", default="", help="Mod description.")
    parser.add_argument("--credits", default="", help="Credits.")
    parser.add_argument(
        "--version-schema",
        default="",
        choices=["zerover", "semver", "calver", "custom"],
        help="Versioning schema (default: zerover).",
    )
    parser.add_argument("--initial-version", default="", help="Initial version for zerover/semver.")
    parser.add_argument("--calver-format", default="", help="CalVer format pattern (default: YYYY.0M.0D).")
    parser.add_argument("--custom-version", default="", help="Version string when schema=custom.")
    parser.add_argument(
        "--license",
        dest="license_id",
        default="",
        help="License: MIT, CC0-1.0, Apache-2.0, LGPL-3.0-only, GPL-3.0-only, ARR, Custom.",
    )
    parser.add_argument("--custom-license-spdx", default="", help="SPDX ID when license=Custom.")
    parser.add_argument("--custom-license-text", default="", help="License text when license=Custom.")
    parser.add_argument("--custom-license-file", default="", help="Path to custom license file.")
    parser.add_argument("--homepage", default="", help="Optional homepage URL.")
    parser.add_argument("--sources", default="", help="Optional sources/GitHub URL.")
    parser.add_argument("--issues", default="", help="Optional issues URL.")
    parser.add_argument("--update-json-url", default="", help="Optional NeoForge/Forge update checker JSON URL.")
    parser.add_argument(
        "--loaders",
        default="",
        help="Comma-separated mod loaders to include: neoforge, forge, fabric (default: neoforge,fabric).",
    )
    cb_group = parser.add_mutually_exclusive_group()
    cb_group.add_argument(
        "--config-builder",
        dest="use_config_builder",
        action="store_true",
        help="Include xorberto/config-builder for commented .properties configs.",
    )
    cb_group.add_argument(
        "--no-config-builder",
        dest="no_config_builder",
        action="store_true",
        help="Exclude xorberto/config-builder (default).",
    )
    parser.add_argument("--kotlin", dest="use_kotlin", action="store_true", help="Use Kotlin programming language.")
    parser.add_argument("--no-kotlin", dest="no_kotlin", action="store_true", help="Use Java programming language.")
    parser.add_argument("--kotlin-dsl", dest="use_kotlin_dsl", action="store_true", help="Use Kotlin DSL (.gradle.kts) build scripts.")
    parser.add_argument("--no-kotlin-dsl", dest="no_kotlin_dsl", action="store_true", help="Use Groovy (.gradle) build scripts.")

    gen_group = parser.add_mutually_exclusive_group()
    gen_group.add_argument(
        "--delete-generator",
        action="store_true",
        help="Delete init.py, generator/, and docs/ after in-place transformation.",
    )
    gen_group.add_argument(
        "--keep-generator",
        action="store_true",
        help="Keep init.py, generator/, and docs/ after in-place transformation.",
    )

    git_group = parser.add_mutually_exclusive_group()
    git_group.add_argument(
        "--reset-git",
        action="store_true",
        help="Reset .git history and initialize a fresh 'main' branch.",
    )
    git_group.add_argument(
        "--no-reset-git",
        action="store_true",
        help="Do not touch .git.",
    )
    return parser


def _gather_config(
    args: argparse.Namespace,
    core,
    inferred_urls: tuple[str, str, str],
) -> object:
    non_interactive = args.non_interactive

    if non_interactive:
        mod_name = args.mod_name.strip()
        if not mod_name:
            raise ValueError("--mod-name is required in non-interactive mode.")
        mod_id = args.mod_id.strip() or core.derive_mod_id(mod_name)
        authors = core.parse_authors(args.authors)
        if not authors:
            raise ValueError("--authors is required in non-interactive mode.")
        maven_group = args.maven_group.strip() or f"com.example.{mod_id}"
        main_class = args.main_class.strip() or core.derive_main_class(mod_name)
        description = args.description
        credits_val = args.credits.strip()
        version_schema = args.version_schema or "zerover"
        initial_version = args.initial_version.strip()
        calver_format = args.calver_format.strip() or "YYYY.0M.0D"
        custom_version = args.custom_version.strip()
        license_id = args.license_id or "MIT"
        custom_spdx = args.custom_license_spdx.strip()
        custom_text = args.custom_license_text
        if args.custom_license_file:
            custom_text = Path(args.custom_license_file).read_text(encoding="utf-8")
        homepage = args.homepage.strip() or inferred_urls[0]
        sources = args.sources.strip() or inferred_urls[1]
        issues = args.issues.strip() or inferred_urls[2]
        update_json_url = args.update_json_url.strip()
        loaders = (
            core.parse_loaders(args.loaders)
            if args.loaders.strip()
            else list(core.DEFAULT_LOADERS)
        )
        use_config_builder = bool(args.use_config_builder and not args.no_config_builder)
        use_kotlin = bool(args.use_kotlin and not args.no_kotlin)
        use_kotlin_dsl = bool(args.use_kotlin_dsl and not args.no_kotlin_dsl)
    else:
        print("\n=== Mod Configuration ===")
        if args.loaders.strip():
            loaders = core.parse_loaders(args.loaders)
            loader_err = core.validate_loaders(loaders)
            if loader_err:
                raise ValueError(loader_err)
        else:
            loaders = core.parse_loaders(
                _prompt_multi_choice(
                    "Mod Loaders",
                    [("neoforge", "NeoForge"), ("forge", "Forge"), ("fabric", "Fabric")],
                    list(core.DEFAULT_LOADERS),
                )
            )
        mod_name = (
            args.mod_name.strip()
            if args.mod_name.strip() and not core.validate_mod_name(args.mod_name)
            else _prompt_text("Mod Name (e.g. ExampleMod)", validator=core.validate_mod_name, required=True)
        )
        default_mod_id = args.mod_id.strip() or core.derive_mod_id(mod_name)
        mod_id = _prompt_text(
            "Mod ID",
            default=default_mod_id,
            validator=core.validate_mod_id,
            required=True,
        )
        authors_raw = _prompt_text(
            "Mod Author(s) (comma-separated)",
            default=args.authors.strip(),
            validator=lambda v: core.validate_authors(core.parse_authors(v)),
            required=True,
        )
        authors = core.parse_authors(authors_raw)

        default_group = args.maven_group.strip() or f"com.example.{mod_id}"
        maven_group = _prompt_text(
            "Maven Group",
            default=default_group,
            validator=core.validate_maven_group,
            required=True,
        )

        main_class = args.main_class.strip() or core.derive_main_class(mod_name)

        description = args.description or _prompt_text("Description", default="")
        credits_val = args.credits or _prompt_text("Credits", default="")

        if args.version_schema:
            version_schema = args.version_schema
        else:
            version_schema = _prompt_choice(
                "Versioning Schema",
                list(core.SUPPORTED_VERSION_SCHEMAS),
                default_index=0,
            )

        initial_version = args.initial_version.strip()
        calver_format = args.calver_format.strip() or "YYYY.0M.0D"
        custom_version = args.custom_version.strip()

        if version_schema == "zerover" and not initial_version:
            initial_version = _prompt_text(
                "Initial Version",
                default="0.1.0",
                validator=core.validate_zerover,
                required=True,
            )
        elif version_schema == "semver" and not initial_version:
            initial_version = _prompt_text(
                "Initial Version",
                default="1.0.0",
                validator=core.validate_semver,
                required=True,
            )
        elif version_schema == "calver" and not args.calver_format.strip():
            calver_choice = _prompt_choice(
                "CalVer Format",
                [*core.CALVER_PRESETS, "Custom"],
                default_index=0,
            )
            if calver_choice == "Custom":
                calver_format = _prompt_text(
                    "CalVer Pattern",
                    default="YY.0M.MICRO",
                    validator=core.validate_calver_pattern,
                    required=True,
                )
            else:
                calver_format = calver_choice
        elif version_schema == "custom" and not custom_version:
            custom_version = _prompt_text("Custom Version", required=True)

        if args.license_id:
            license_id = core.normalize_license_id(args.license_id)
        else:
            license_labels = [
                "All Rights Reserved" if item == "ARR" else item
                for item in core.SUPPORTED_LICENSES
            ]
            license_id = core.normalize_license_id(
                _prompt_choice("License", license_labels, default_index=0)
            )

        custom_spdx = args.custom_license_spdx.strip()
        custom_text = args.custom_license_text
        if args.custom_license_file:
            custom_text = Path(args.custom_license_file).read_text(encoding="utf-8")
        if core.normalize_license_id(license_id) == "Custom":
            if not custom_spdx:
                custom_spdx = _prompt_text("Custom License SPDX ID", default="LicenseRef-Custom", required=True)
            if not custom_text:
                file_path = _prompt_text("Path to custom license text file (optional, leave blank for stub)", default="")
                if file_path:
                    custom_text = Path(file_path).read_text(encoding="utf-8")

        homepage = args.homepage.strip() or _prompt_text(
            "Homepage URL",
            default=inferred_urls[0],
            validator=lambda v: core.validate_url(v, "Homepage URL"),
        )
        sources = args.sources.strip() or _prompt_text(
            "Sources / GitHub URL",
            default=inferred_urls[1],
            validator=lambda v: core.validate_url(v, "Sources URL"),
        )
        issues = args.issues.strip() or _prompt_text(
            "Issues URL",
            default=inferred_urls[2],
            validator=lambda v: core.validate_url(v, "Issues URL"),
        )
        update_json_url = args.update_json_url.strip() or _prompt_text(
            "Update JSON URL",
            default="",
            validator=lambda v: core.validate_url(v, "Update JSON URL"),
        )
        if args.use_config_builder:
            use_config_builder = True
        elif args.no_config_builder:
            use_config_builder = False
        else:
            use_config_builder = _prompt_yes_no(
                "Include Config Builder (commented .properties config library)?",
                default=False,
            )

        if args.use_kotlin:
            use_kotlin = True
        elif args.no_kotlin:
            use_kotlin = False
        else:
            use_kotlin = _prompt_yes_no("Use Kotlin programming language?", default=False)

        if args.use_kotlin_dsl:
            use_kotlin_dsl = True
        elif args.no_kotlin_dsl:
            use_kotlin_dsl = False
        else:
            use_kotlin_dsl = _prompt_yes_no("Use Kotlin Build Script (.gradle.kts)?", default=False)

    config = core.TemplateConfig(
        mod_name=mod_name,
        mod_id=mod_id,
        authors=authors,
        maven_group=maven_group,
        main_class=main_class,
        description=description,
        credits=credits_val,
        version_schema=version_schema,
        custom_version=custom_version,
        calver_format=calver_format,
        initial_version=initial_version,
        license_id=license_id,
        custom_license_spdx=custom_spdx,
        custom_license_text=custom_text,
        homepage=homepage,
        sources=sources,
        issues=issues,
        update_json_url=update_json_url,
        loaders=loaders,
        use_config_builder=use_config_builder,
        use_kotlin=use_kotlin,
        use_kotlin_dsl=use_kotlin_dsl,
        exclude_generator_files=True,
    )
    errors = config.validate()
    if errors:
        raise ValueError("Configuration validation failed:\n- " + "\n- ".join(errors))
    return config


def _print_preview(result, audit_findings: list[str], config) -> None:
    print("\n=== Transformation Preview ===")
    print(f"  Mod Name:      {config.mod_name}")
    print(f"  Mod ID:        {config.mod_id}")
    print(f"  Version:       {result.resolved_version}")
    print(f"  Minecraft:     {result.minecraft_version}")
    layout_mode = "Single-loader" if len(config.loaders) == 1 else "Multi-loader"
    print(f"  Mod Loaders:   {', '.join(config.loaders)} ({layout_mode})")
    print(f"  ConfigBuilder: {'Enabled' if config.use_config_builder else 'Disabled'}")
    print(f"  Maven Group:   {config.maven_group}")
    print(f"  Main Class:    {config.main_class}")
    print(f"  Authors:       {', '.join(config.authors)}")
    print(f"  License:       {result.resolved_license_spdx}")
    print(f"  Total Output:  {len(result.files)} files")
    print(f"  Renamed Paths: {len(result.renamed_paths)}")
    for old_p, new_p in result.renamed_paths:
        print(f"    {old_p} -> {new_p}")
    print(f"  Modified:      {len(result.modified_paths)} files")
    print(f"  Created:       {len(result.created_paths)} files ({', '.join(result.created_paths) or 'none'})")
    print(f"  Excluded Gen:  {len(result.removed_paths)} files")
    if audit_findings:
        print("\n  [WARNING] Leftover template references detected:")
        for item in audit_findings:
            print(f"    - {item}")
    else:
        print("  Audit:         0 leftover template references")


def _prune_empty_dirs(root: Path) -> None:
    for dirpath, _, _ in os.walk(root, topdown=False):
        p = Path(dirpath)
        if p == root or ".git" in p.parts:
            continue
        try:
            if not any(p.iterdir()):
                p.rmdir()
        except OSError:
            pass


def _make_executable(path: Path) -> None:
    if os.name == "nt" or not path.exists():
        return
    mode = path.stat().st_mode
    path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _apply_in_place(root: Path, orig_files: dict[str, bytes], result, delete_generator: bool) -> None:
    # Remove renamed source files via temporary staging to stay safe on case-insensitive FS
    stage_dir = root / f".init_stage_{uuid.uuid4().hex[:8]}"
    stage_dir.mkdir(parents=True, exist_ok=True)
    try:
        for old_rel, _ in result.renamed_paths:
            old_path = root / old_rel
            if old_path.exists():
                staged = stage_dir / old_rel
                staged.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(old_path), str(staged))

        for orig_rel in orig_files:
            if orig_rel in result.files:
                continue
            if not delete_generator and (
                orig_rel == "init.py" or orig_rel.startswith(("generator/", "docs/", "__pycache__/"))
            ):
                continue
            orig_path = root / orig_rel
            if orig_path.is_file() or orig_path.is_symlink():
                orig_path.unlink()

        for rel_path, content in result.files.items():
            dest = root / rel_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
            if rel_path == "gradlew" or rel_path.endswith(".sh"):
                _make_executable(dest)
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)

    if delete_generator:
        for rel in ("init.py",):
            p = root / rel
            if p.is_file():
                p.unlink()
        for folder in ("generator", "docs"):
            d = root / folder
            if d.is_dir():
                shutil.rmtree(d)

    _prune_empty_dirs(root)


def _write_new_directory(target_dir: Path, result) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    for rel_path, content in result.files.items():
        dest = target_dir / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
        if rel_path == "gradlew" or rel_path.endswith(".sh"):
            _make_executable(dest)


def _reset_git_repo(root: Path) -> None:
    git_dir = root / ".git"
    if git_dir.exists():
        shutil.rmtree(git_dir)
    subprocess.run(["git", "init", "-b", "main"], cwd=root, check=True)


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    cwd = Path.cwd()

    local_template_dir = Path(args.local_template).resolve() if args.local_template else None
    remote_mode = (local_template_dir is None) and (args.remote or not _is_template_repo(cwd))

    try:
        if local_template_dir is not None:
            if not _is_template_repo(local_template_dir):
                raise RuntimeError(f"'{local_template_dir}' does not look like a mod-template directory.")
            core = _load_core_with_fallback(args.generator_repo, args.generator_branch)
            print(f"Local template mode: reading {local_template_dir}...")
            input_files = _collect_local_files(local_template_dir)
            config = _gather_config(args, core, ("", "", ""))
            result = core.transform_project(input_files, config)
            audit = core.audit_leftover_placeholders(result.files, result.template_metadata, config)
            _print_preview(result, audit, config)

            if args.dry_run:
                print("\nDry run complete. No files were written.")
                return 0

            out_dir = Path(args.output) if args.output else cwd / config.mod_id
            if out_dir.exists() and any(out_dir.iterdir()):
                if args.non_interactive:
                    raise RuntimeError(f"Output directory '{out_dir}' already exists and is not empty.")
                if not _prompt_yes_no(f"Output directory '{out_dir}' is not empty. Continue?", default=False):
                    print("Aborted.")
                    return 1

            if not args.non_interactive and not _prompt_yes_no(f"\nWrite initialized project to '{out_dir}'?", default=True):
                print("Aborted.")
                return 0

            _write_new_directory(out_dir, result)
            print(f"\nProject created at: {out_dir}")

            do_git = False
            if args.reset_git:
                do_git = True
            elif not args.no_reset_git and not args.non_interactive:
                do_git = _prompt_yes_no("Initialize a fresh git repository (branch 'main')?", default=True)

            if do_git:
                _reset_git_repo(out_dir)

            print("Done! Next step: cd into the directory and run './gradlew build'.")
            return 0

        if remote_mode:
            if args.branch:
                branch = args.branch
                print(f"Remote mode: using branch '{branch}' from {args.repo}...")
            else:
                print(f"Remote mode: fetching branches from {args.repo}...")
                branches = fetch_github_branches(args.repo)
                if not branches:
                    raise RuntimeError(f"No branches found in {args.repo}.")
                if args.non_interactive:
                    branch = branches[0]
                else:
                    branch = _prompt_choice("Select Minecraft Version / Branch", branches, default_index=0)

            print(f"Downloading branch '{branch}'...")
            zip_bytes = download_branch_zip(args.repo, branch)
            core = _load_core_with_fallback(args.generator_repo, args.generator_branch)

            input_files = core.zip_bytes_to_files(zip_bytes, strip_top_dir=True)
            config = _gather_config(args, core, ("", "", ""))
            result = core.transform_project(input_files, config)
            audit = core.audit_leftover_placeholders(result.files, result.template_metadata, config)
            _print_preview(result, audit, config)

            if args.dry_run:
                print("\nDry run complete. No files were written.")
                return 0

            out_dir = Path(args.output) if args.output else cwd / config.mod_id
            if out_dir.exists() and any(out_dir.iterdir()):
                if args.non_interactive:
                    raise RuntimeError(f"Output directory '{out_dir}' already exists and is not empty.")
                if not _prompt_yes_no(f"Output directory '{out_dir}' is not empty. Continue?", default=False):
                    print("Aborted.")
                    return 1

            if not args.non_interactive and not _prompt_yes_no(f"\nWrite initialized project to '{out_dir}'?", default=True):
                print("Aborted.")
                return 0

            _write_new_directory(out_dir, result)
            print(f"\nProject created at: {out_dir}")

            do_git = False
            if args.reset_git:
                do_git = True
            elif not args.no_reset_git and not args.non_interactive:
                do_git = _prompt_yes_no("Initialize a fresh git repository (branch 'main')?", default=True)

            if do_git:
                _reset_git_repo(out_dir)

            print("Done! Next step: cd into the directory and run './gradlew build'.")
            return 0

        # In-place mode
        core = _load_local_core()
        if core is None:
            raise RuntimeError("Could not find generator/core.py beside init.py.")

        print(f"In-place mode: scanning {cwd}...")
        input_files = _collect_local_files(cwd)
        inferred_urls = _infer_git_urls(cwd)
        config = _gather_config(args, core, inferred_urls)
        result = core.transform_project(input_files, config)
        audit = core.audit_leftover_placeholders(result.files, result.template_metadata, config)
        _print_preview(result, audit, config)

        if args.dry_run:
            print("\nDry run complete. No files were modified.")
            return 0

        if not args.non_interactive and not _prompt_yes_no("\nApply these changes to the current directory?", default=True):
            print("Aborted.")
            return 0

        if args.delete_generator:
            delete_gen = True
        elif args.keep_generator:
            delete_gen = False
        elif args.non_interactive:
            delete_gen = True
        else:
            delete_gen = _prompt_yes_no("Delete template generator files (init.py, generator/, docs/)?", default=True)

        _apply_in_place(cwd, input_files, result, delete_generator=delete_gen)
        print("\nTemplate initialized in-place.")

        if args.reset_git:
            do_reset_git = True
        elif args.no_reset_git or args.non_interactive:
            do_reset_git = bool(args.reset_git)
        else:
            do_reset_git = _prompt_yes_no("Reset .git history and initialize a fresh 'main' branch?", default=True)

        if do_reset_git:
            _reset_git_repo(cwd)

        print("Done! Run './gradlew build' to verify your new mod.")
        return 0

    except KeyboardInterrupt:
        print("\nCancelled by user.")
        return 130
    except Exception as exc:
        print(f"\nError: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
