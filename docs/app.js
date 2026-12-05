(() => {
  "use strict";

  const DEFAULT_TEMPLATE_OWNER = "xorberto";
  const DEFAULT_TEMPLATE_REPO = "mod-template";
  const DEFAULT_BRANCH = "26.3";
  const DEFAULT_GENERATOR_OWNER = "xorberto";
  const DEFAULT_GENERATOR_REPO = "mod-template-generator";
  const DEFAULT_GENERATOR_BRANCH = "main";

  const JAVA_KEYWORDS = new Set([
    "abstract", "assert", "boolean", "break", "byte", "case", "catch", "char",
    "class", "const", "continue", "default", "do", "double", "else", "enum",
    "extends", "final", "finally", "float", "for", "goto", "if", "implements",
    "import", "instanceof", "int", "interface", "long", "native", "new",
    "package", "private", "protected", "public", "return", "short", "static",
    "strictfp", "super", "switch", "synchronized", "this", "throw", "throws",
    "transient", "try", "void", "volatile", "while", "true", "false", "null", "_"
  ]);

  const ZEROVER_RE = /^0\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$/;
  const SEMVER_RE = /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$/;
  const CALVER_TOKEN_RE = /YYYY|0Y|YY|0M|MM|0W|WW|0D|DD|MAJOR|MINOR|MICRO|PATCH/g;
  const CALVER_DATE_TOKEN_RE = /YYYY|0Y|YY|0M|MM|0W|WW|0D|DD/;
  const CALVER_OUTPUT_RE = /^[0-9A-Za-z][0-9A-Za-z._+-]*$/;

  const $ = (id) => document.getElementById(id);

  const els = {
    branchSelect: $("branchSelect"),
    branchHint: $("branchHint"),
    loaderOptions: $("loaderOptions"),
    loaderNeoforge: $("loaderNeoforge"),
    loaderForge: $("loaderForge"),
    loaderFabric: $("loaderFabric"),
    modName: $("modName"),
    modId: $("modId"),
    mavenGroup: $("mavenGroup"),
    authors: $("authors"),
    description: $("description"),
    credits: $("credits"),
    versionSchema: $("versionSchema"),
    initialVersionField: $("initialVersionField"),
    initialVersion: $("initialVersion"),
    calverFormatField: $("calverFormatField"),
    calverFormat: $("calverFormat"),
    customCalverField: $("customCalverField"),
    customCalverPattern: $("customCalverPattern"),
    customVersionField: $("customVersionField"),
    customVersion: $("customVersion"),
    licenseId: $("licenseId"),
    customSpdxField: $("customSpdxField"),
    customLicenseSpdx: $("customLicenseSpdx"),
    customLicenseTextField: $("customLicenseTextField"),
    customLicenseText: $("customLicenseText"),
    homepage: $("homepage"),
    updateJsonUrl: $("updateJsonUrl"),
    sources: $("sources"),
    issues: $("issues"),
    useConfigBuilder: $("useConfigBuilder"),
    useKotlin: $("useKotlin"),
    useKotlinDsl: $("useKotlinDsl"),
    prevArchive: $("prevArchive"),
    prevVersion: $("prevVersion"),
    prevLoaders: $("prevLoaders"),
    prevPackagePath: $("prevPackagePath"),
    prevEntrypoint: $("prevEntrypoint"),
    prevMixins: $("prevMixins"),
    prevFabricAuthorsRow: $("prevFabricAuthorsRow"),
    prevFabricAuthors: $("prevFabricAuthors"),
    prevNeoforgeAuthorsRow: $("prevNeoforgeAuthorsRow"),
    prevNeoforgeAuthorsLabel: $("prevNeoforgeAuthorsLabel"),
    prevNeoforgeAuthors: $("prevNeoforgeAuthors"),
    prevDescription: $("prevDescription"),
    prevCredits: $("prevCredits"),
    prevLicense: $("prevLicense"),
    prevConfigBuilder: $("prevConfigBuilder"),
    prevLanguage: $("prevLanguage"),
    prevBuildScript: $("prevBuildScript"),
    progressBox: $("progressBox"),
    progressFill: $("progressFill"),
    progressText: $("progressText"),
    generateBtn: $("generateBtn"),
    actionMessage: $("actionMessage"),
  };

  let pyodideInstance = null;
  let coreLoaded = false;
  let fatalError = "";
  let modIdManuallyEdited = false;
  let mavenGroupManuallyEdited = false;
  let initialVersionManuallyEdited = false;
  let branchMetadata = {};

  function isDefaultTemplateRepo() {
    return repoInfo.owner === DEFAULT_TEMPLATE_OWNER && repoInfo.repo === DEFAULT_TEMPLATE_REPO;
  }

  function detectRepos() {
    const params = new URLSearchParams(window.location.search);
    let tplOwner = params.get("owner") || DEFAULT_TEMPLATE_OWNER;
    let tplRepo = params.get("repo") || DEFAULT_TEMPLATE_REPO;
    let genOwner = params.get("gen_owner") || DEFAULT_GENERATOR_OWNER;
    let genRepo = params.get("gen_repo") || DEFAULT_GENERATOR_REPO;
    const genBranch = params.get("gen_branch") || DEFAULT_GENERATOR_BRANCH;

    const host = window.location.hostname;
    if (host.endsWith(".github.io")) {
      const ghOwner = host.slice(0, -".github.io".length);
      const pathParts = window.location.pathname.split("/").filter(Boolean);
      if (ghOwner) {
        if (!params.get("gen_owner")) genOwner = ghOwner;
        if (!params.get("gen_repo") && pathParts[0]) genRepo = pathParts[0];
        if (!params.get("owner")) tplOwner = ghOwner;
      }
    }

    return {
      templateRepo: { owner: tplOwner, repo: tplRepo },
      generatorRepo: { owner: genOwner, repo: genRepo, branch: genBranch },
    };
  }

  const { templateRepo: repoInfo, generatorRepo } = detectRepos();

  function deriveModId(name) {
    let cleaned = name.trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
    if (!cleaned) return "";
    if (/^\d/.test(cleaned)) cleaned = `m_${cleaned}`;
    return cleaned.slice(0, 64).replace(/_+$/, "");
  }

  function deriveMainClass(name) {
    const tokens = name.trim().split(/[^A-Za-z0-9]+/).filter(Boolean);
    if (!tokens.length) return "";
    let joined = tokens.map((t) => t[0].toUpperCase() + t.slice(1)).join("");
    if (/^\d/.test(joined)) joined = `Mod${joined}`;
    if (JAVA_KEYWORDS.has(joined)) joined = `${joined}Mod`;
    return joined;
  }

  function parseAuthors(raw) {
    return raw.split(",").map((s) => s.trim()).filter(Boolean);
  }

  function getIsoWeek(date) {
    const d = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()));
    const dayNum = d.getUTCDay() || 7;
    d.setUTCDate(d.getUTCDate() + 4 - dayNum);
    const yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
    return Math.ceil((((d - yearStart) / 86400000) + 1) / 7);
  }

  function formatCalVer(pattern, date = new Date()) {
    const year = date.getFullYear();
    const month = date.getMonth() + 1;
    const day = date.getDate();
    const isoWeek = getIsoWeek(date);
    const mapping = {
      YYYY: String(year).padStart(4, "0"),
      "0Y": String(year % 100).padStart(2, "0"),
      YY: String(year % 100),
      "0M": String(month).padStart(2, "0"),
      MM: String(month),
      "0W": String(isoWeek).padStart(2, "0"),
      WW: String(isoWeek),
      "0D": String(day).padStart(2, "0"),
      DD: String(day),
      MAJOR: "1",
      MINOR: "1",
      MICRO: "0",
      PATCH: "0",
    };
    return pattern.trim().replace(CALVER_TOKEN_RE, (tok) => mapping[tok]);
  }

  function activeCalVerPattern() {
    if (els.calverFormat.value === "custom") {
      return els.customCalverPattern.value.trim();
    }
    return els.calverFormat.value;
  }

  function computeVersionPreview() {
    const schema = els.versionSchema.value;
    if (schema === "zerover") {
      return els.initialVersion.value.trim() || "0.1.0";
    }
    if (schema === "semver") {
      return els.initialVersion.value.trim() || "1.0.0";
    }
    if (schema === "calver") {
      const pattern = activeCalVerPattern() || "YYYY.0M.0D";
      return formatCalVer(pattern);
    }
    return els.customVersion.value.trim() || "0.1.0";
  }

  function activeBranch() {
    return els.branchSelect.value || DEFAULT_BRANCH;
  }

  function setActionError(msg) {
    els.generateBtn.classList.add("btn-error");
    els.actionMessage.textContent = msg;
    els.actionMessage.className = "action-message error";
    els.actionMessage.classList.remove("hidden");
  }

  function setActionSuccess(msg) {
    els.generateBtn.classList.remove("btn-error");
    els.actionMessage.textContent = msg;
    els.actionMessage.className = "action-message success";
    els.actionMessage.classList.remove("hidden");
  }

  function clearActionState() {
    if (fatalError) {
      setActionError(fatalError);
      return;
    }
    els.generateBtn.classList.remove("btn-error");
    els.actionMessage.textContent = "";
    els.actionMessage.classList.add("hidden");
  }

  function validateField(inputEl, errorId, message) {
    const errEl = $(errorId);
    if (message) {
      inputEl.classList.add("invalid");
      errEl.textContent = message;
      return false;
    }
    inputEl.classList.remove("invalid");
    errEl.textContent = "";
    return true;
  }

  function selectedLoaders() {
    const loaders = [];
    if (els.loaderNeoforge.checked) loaders.push("neoforge");
    if (els.loaderForge.checked) loaders.push("forge");
    if (els.loaderFabric.checked) loaders.push("fabric");
    return loaders;
  }

  function validateForm() {
    let ok = true;
    const loaders = selectedLoaders();
    const loadersErrEl = $("loadersError");
    if (!loaders.length) {
      els.loaderOptions.classList.add("invalid");
      loadersErrEl.textContent = "Select at least one mod loader.";
      ok = false;
    } else {
      els.loaderOptions.classList.remove("invalid");
      loadersErrEl.textContent = "";
    }

    const modName = els.modName.value.trim();
    ok = validateField(els.modName, "modNameError", modName ? "" : "Mod Name is required.") && ok;

    const modId = els.modId.value.trim();
    const modIdValid = /^[a-z][a-z0-9_]{1,63}$/.test(modId);
    ok = validateField(
      els.modId,
      "modIdError",
      modIdValid ? "" : "Mod ID must be 2–64 lowercase letters, digits, or underscores, starting with a letter."
    ) && ok;

    const mavenGroup = els.mavenGroup.value.trim();
    const segs = mavenGroup.split(".");
    let groupErr = "";
    if (segs.length < 2) {
      groupErr = "Maven Group needs at least two segments (e.g. com.example.examplemod).";
    } else {
      for (const seg of segs) {
        if (!/^[a-z_][a-z0-9_]*$/.test(seg)) {
          groupErr = `Invalid segment '${seg}'.`;
          break;
        }
        if (JAVA_KEYWORDS.has(seg)) {
          groupErr = `Segment '${seg}' is a Java keyword.`;
          break;
        }
      }
    }
    ok = validateField(els.mavenGroup, "mavenGroupError", groupErr) && ok;

    const authors = parseAuthors(els.authors.value);
    ok = validateField(
      els.authors,
      "authorsError",
      authors.length ? "" : "At least one author is required."
    ) && ok;

    const schema = els.versionSchema.value;
    if (schema === "zerover") {
      const val = els.initialVersion.value.trim();
      ok = validateField(
        els.initialVersion,
        "initialVersionError",
        ZEROVER_RE.test(val) ? "" : "ZeroVer must start with 0.MINOR.MICRO (e.g. 0.1.0)."
      ) && ok;
    } else if (schema === "semver") {
      const val = els.initialVersion.value.trim();
      ok = validateField(
        els.initialVersion,
        "initialVersionError",
        SEMVER_RE.test(val) ? "" : "SemVer must follow MAJOR.MINOR.PATCH (e.g. 1.0.0)."
      ) && ok;
    } else {
      validateField(els.initialVersion, "initialVersionError", "");
    }

    if (schema === "calver" && els.calverFormat.value === "custom") {
      const pattern = els.customCalverPattern.value.trim();
      let calErr = "";
      if (!pattern) {
        calErr = "CalVer pattern is required.";
      } else if (!CALVER_DATE_TOKEN_RE.test(pattern)) {
        calErr = "Include a calendar token (e.g. YYYY, YY, 0M, 0D, 0W).";
      } else if (!CALVER_OUTPUT_RE.test(formatCalVer(pattern))) {
        calErr = "CalVer pattern produces invalid version characters.";
      }
      ok = validateField(els.customCalverPattern, "customCalverError", calErr) && ok;
    } else {
      validateField(els.customCalverPattern, "customCalverError", "");
    }

    if (schema === "custom") {
      ok = validateField(
        els.customVersion,
        "customVersionError",
        els.customVersion.value.trim() ? "" : "Custom version is required."
      ) && ok;
    } else {
      validateField(els.customVersion, "customVersionError", "");
    }

    if (els.licenseId.value === "Custom") {
      ok = validateField(
        els.customLicenseSpdx,
        "customSpdxError",
        els.customLicenseSpdx.value.trim() ? "" : "Custom SPDX ID is required."
      ) && ok;
    } else {
      validateField(els.customLicenseSpdx, "customSpdxError", "");
    }

    for (const [el, errId] of [
      [els.homepage, "homepageError"],
      [els.updateJsonUrl, "updateJsonUrlError"],
      [els.sources, "sourcesError"],
      [els.issues, "issuesError"],
    ]) {
      const val = el.value.trim();
      const urlErr = !val || /^https?:\/\//i.test(val) ? "" : "Must start with https:// or http://.";
      ok = validateField(el, errId, urlErr) && ok;
    }

    return ok;
  }

  function updatePreview() {
    const branch = activeBranch();
    const modName = els.modName.value.trim() || "ExampleMod";
    const modId = els.modId.value.trim() || "examplemod";
    const group = els.mavenGroup.value.trim() || `com.example.${modId}`;
    const mainClass = deriveMainClass(modName) || "ExampleMod";
    const authors = parseAuthors(els.authors.value);
    const effectiveAuthors = authors.length ? authors : ["Author"];
    const desc = els.description.value.trim();
    const creds = els.credits.value.trim();

    const loaders = selectedLoaders();
    const loaderLabels = { neoforge: "NeoForge", forge: "Forge", fabric: "Fabric" };
    const isSingle = loaders.length === 1;
    const hasFabric = loaders.includes("fabric");
    const hasNeoforge = loaders.includes("neoforge");
    const hasForge = loaders.includes("forge");

    const langDir = els.useKotlin.checked ? "kotlin" : "java";
    els.prevArchive.textContent = `${modId}-${branch}.zip`;
    els.prevVersion.textContent = computeVersionPreview();
    if (!loaders.length) {
      els.prevLoaders.textContent = "None selected";
    } else {
      els.prevLoaders.textContent = loaders.map((l) => loaderLabels[l]).join(", ");
    }
    els.prevPackagePath.textContent = `src/main/${langDir}/${group.replace(/\./g, "/")}/`;
    els.prevEntrypoint.textContent = `${group}.${mainClass}`;
    if (isSingle || !loaders.length) {
      els.prevMixins.textContent = `${modId}.mixins.json`;
    } else {
      els.prevMixins.textContent = [`${modId}.mixins.json`, ...loaders.map((l) => `${modId}.${l}.mixins.json`)].join(", ");
    }
    els.prevFabricAuthorsRow.classList.toggle("hidden", !hasFabric);
    els.prevFabricAuthors.textContent = JSON.stringify(effectiveAuthors);
    els.prevNeoforgeAuthorsRow.classList.toggle("hidden", !(hasNeoforge || hasForge));
    if (hasNeoforge && hasForge) {
      els.prevNeoforgeAuthorsLabel.textContent = "NeoForge / Forge Authors";
    } else if (hasForge) {
      els.prevNeoforgeAuthorsLabel.textContent = "Forge Authors";
    } else {
      els.prevNeoforgeAuthorsLabel.textContent = "NeoForge Authors";
    }
    els.prevNeoforgeAuthors.textContent = effectiveAuthors.join(", ");
    els.prevDescription.textContent = desc || "—";
    els.prevCredits.textContent = creds || "—";
    els.prevConfigBuilder.textContent = els.useConfigBuilder.checked ? "Enabled" : "Disabled";
    els.prevLanguage.textContent = els.useKotlin.checked ? "Kotlin" : "Java";
    els.prevBuildScript.textContent = els.useKotlinDsl.checked ? "Kotlin DSL" : "Groovy";

    const lic = els.licenseId.value;
    if (lic === "ARR") {
      els.prevLicense.textContent = "All Rights Reserved";
    } else if (lic === "Custom") {
      els.prevLicense.textContent = els.customLicenseSpdx.value.trim() || "LicenseRef-Custom";
    } else {
      els.prevLicense.textContent = lic;
    }
  }

  function updateVersionFieldVisibility() {
    const schema = els.versionSchema.value;
    const isInitial = schema === "zerover" || schema === "semver";
    const isCalver = schema === "calver";
    const isCustom = schema === "custom";

    els.initialVersionField.classList.toggle("hidden", !isInitial);
    els.calverFormatField.classList.toggle("hidden", !isCalver);
    els.customVersionField.classList.toggle("hidden", !isCustom);
    els.customCalverField.classList.toggle(
      "hidden",
      !(isCalver && els.calverFormat.value === "custom")
    );

    if (schema === "zerover") {
      els.initialVersion.placeholder = "0.1.0";
      if (!initialVersionManuallyEdited || !ZEROVER_RE.test(els.initialVersion.value.trim())) {
        els.initialVersion.value = "0.1.0";
      }
    } else if (schema === "semver") {
      els.initialVersion.placeholder = "1.0.0";
      if (!initialVersionManuallyEdited || els.initialVersion.value.trim() === "0.1.0") {
        els.initialVersion.value = "1.0.0";
      }
    }
  }

  function sortBranchesDesc(branches) {
    const keyFn = (name) => {
      const nums = name.match(/\d+/g);
      return nums ? nums.map((n) => parseInt(n, 10)) : [];
    };
    return [...branches].sort((a, b) => {
      const ka = keyFn(a);
      const kb = keyFn(b);
      const len = Math.max(ka.length, kb.length);
      for (let i = 0; i < len; i += 1) {
        const diff = (kb[i] ?? -1) - (ka[i] ?? -1);
        if (diff !== 0) return diff;
      }
      return b.localeCompare(a);
    });
  }

  const BRANCH_CACHE_TTL_MS = 10 * 60 * 1000;

  function branchCacheKey() {
    return `mtg_branches_${repoInfo.owner}/${repoInfo.repo}`;
  }

  function readCachedBranches() {
    try {
      const raw = window.localStorage.getItem(branchCacheKey());
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (parsed && Array.isArray(parsed.names) && typeof parsed.ts === "number") {
        return parsed;
      }
    } catch (_) {
      // Ignore storage errors
    }
    return null;
  }

  function writeCachedBranches(names) {
    try {
      window.localStorage.setItem(
        branchCacheKey(),
        JSON.stringify({ ts: Date.now(), names })
      );
    } catch (_) {
      // Ignore storage errors
    }
  }

  function populateBranchSelect(names) {
    if (!names || !names.length) return;
    const current = els.branchSelect.value;
    els.branchSelect.innerHTML = "";
    for (const name of names) {
      const opt = document.createElement("option");
      opt.value = name;
      opt.textContent = name;
      els.branchSelect.appendChild(opt);
    }
    if (names.includes(current)) {
      els.branchSelect.value = current;
    }
  }

  function updateLoaderAvailability() {
    const meta = branchMetadata[activeBranch()];
    const available = Array.isArray(meta?.loaders) ? meta.loaders : null;
    const mapping = [
      ["neoforge", els.loaderNeoforge],
      ["forge", els.loaderForge],
      ["fabric", els.loaderFabric],
    ];
    for (const [name, inputEl] of mapping) {
      if (available) {
        const supported = available.includes(name);
        inputEl.disabled = !supported;
        if (!supported) {
          inputEl.checked = false;
        }
      } else {
        inputEl.disabled = false;
      }
    }
  }

  async function loadBranchesFromStaticManifest() {
    const resp = await fetch(`./branches.json?t=${Date.now()}`);
    if (!resp.ok) return null;
    const data = await resp.json();
    const list = Array.isArray(data?.branches) ? data.branches : [];
    const cleaned = sortBranchesDesc(list.filter((n) => typeof n === "string" && n && n !== "gh-pages"));
    if (!cleaned.length) return null;
    const metadata = data && typeof data.metadata === "object" && data.metadata ? data.metadata : {};
    return { branches: cleaned, metadata };
  }

  async function loadBranches() {
    els.branchHint.textContent = "";
    const isDefaultRepo = isDefaultTemplateRepo();
    const cached = readCachedBranches();

    if (isDefaultRepo) {
      try {
        const manifest = await loadBranchesFromStaticManifest();
        if (manifest) {
          branchMetadata = manifest.metadata;
          populateBranchSelect(manifest.branches);
          writeCachedBranches(manifest.branches);
          updateLoaderAvailability();
          updatePreview();
          return;
        }
      } catch (_) {
        // Fall through to cache / default
      }
      if (cached && cached.names.length) {
        populateBranchSelect(cached.names);
      }
      updateLoaderAvailability();
      updatePreview();
      return;
    }

    if (cached && Date.now() - cached.ts < BRANCH_CACHE_TTL_MS && cached.names.length) {
      populateBranchSelect(cached.names);
      updatePreview();
      return;
    }

    try {
      const url = `https://api.github.com/repos/${repoInfo.owner}/${repoInfo.repo}/branches?per_page=100`;
      const resp = await fetch(url, { headers: { Accept: "application/vnd.github+json" } });
      if (!resp.ok) {
        throw new Error(`GitHub API HTTP ${resp.status}`);
      }
      const data = await resp.json();
      const names = sortBranchesDesc(
        data.map((b) => b.name).filter((n) => n && n !== "gh-pages")
      );
      if (names.length) {
        populateBranchSelect(names);
        writeCachedBranches(names);
      }
    } catch (_) {
      if (cached && cached.names.length) {
        populateBranchSelect(cached.names);
      }
    }
    updatePreview();
  }

  async function initPyodideRuntime() {
    try {
      if (typeof window.loadPyodide !== "function") {
        throw new Error("Pyodide script failed to load.");
      }
      pyodideInstance = await window.loadPyodide();
    } catch (err) {
      fatalError = `Failed to initialize Pyodide: ${err.message}`;
      setActionError(fatalError);
    }
  }

  async function ensureCoreModuleLoaded() {
    if (fatalError) {
      throw new Error(fatalError);
    }
    if (!pyodideInstance) {
      throw new Error("Pyodide is still loading. Please wait a moment and try again.");
    }
    if (coreLoaded) return;

    let coreSource = null;
    try {
      const localResp = await fetch("../generator/core.py");
      if (localResp.ok) {
        coreSource = await localResp.text();
      }
    } catch (_) {
      // Expected on GitHub Pages where /docs is the HTTP root
    }

    if (!coreSource) {
      const rawUrl = `https://raw.githubusercontent.com/${generatorRepo.owner}/${generatorRepo.repo}/${encodeURIComponent(generatorRepo.branch)}/generator/core.py`;
      const rawResp = await fetch(rawUrl);
      if (!rawResp.ok) {
        throw new Error(
          `Failed to fetch generator/core.py from ${generatorRepo.owner}/${generatorRepo.repo}@${generatorRepo.branch} (HTTP ${rawResp.status}).`
        );
      }
      coreSource = await rawResp.text();
    }

    pyodideInstance.FS.writeFile("/core.py", coreSource, { encoding: "utf8" });
    await pyodideInstance.runPythonAsync("import importlib, sys\nsys.path.insert(0, '/')\nimport core\nimportlib.reload(core)");
    coreLoaded = true;
  }

  function setProgress(percent, text) {
    els.progressBox.classList.remove("hidden");
    els.progressFill.style.width = `${Math.max(0, Math.min(100, percent))}%`;
    els.progressText.textContent = text;
  }

  async function fetchBranchPaths(branch) {
    let jsdStatus = null;
    try {
      const jsdUrl = `https://data.jsdelivr.com/v1/packages/gh/${repoInfo.owner}/${repoInfo.repo}@${encodeURIComponent(branch)}?structure=flat`;
      const jsdResp = await fetch(jsdUrl);
      if (jsdResp.ok) {
        const jsdData = await jsdResp.json();
        const jsdPaths = (jsdData.files || [])
          .map((f) => (f && f.name ? String(f.name).replace(/^\/+/, "") : ""))
          .filter(Boolean);
        if (jsdPaths.length) {
          return jsdPaths;
        }
      }
      jsdStatus = jsdResp.status;
    } catch (_) {
      jsdStatus = "network error";
    }

    const treeUrl = `https://api.github.com/repos/${repoInfo.owner}/${repoInfo.repo}/git/trees/${encodeURIComponent(branch)}?recursive=1`;
    const treeResp = await fetch(treeUrl, { headers: { Accept: "application/vnd.github+json" } });
    if (treeResp.ok) {
      const treeData = await treeResp.json();
      return (treeData.tree || [])
        .filter((item) => item.type === "blob" && item.path)
        .map((item) => item.path);
    }

    const rateNote = treeResp.status === 403 || treeResp.status === 429 ? " (GitHub API rate limit exceeded)" : "";
    throw new Error(
      `Failed to fetch file list for '${branch}' (jsDelivr HTTP ${jsdStatus}; GitHub HTTP ${treeResp.status}${rateNote}).`
    );
  }

  async function fetchBranchFiles(branch) {
    setProgress(8, `Fetching repository tree for '${branch}'…`);
    const allPaths = await fetchBranchPaths(branch);
    const paths = allPaths.filter(
      (p) => p !== "init.py" && !p.startsWith("docs/") && !p.startsWith("generator/")
    );
    if (!paths.length) {
      throw new Error(`No template files found for branch '${branch}'.`);
    }

    const filesMap = new Map();
    let completed = 0;
    const concurrency = 8;
    let cursor = 0;

    async function worker() {
      while (cursor < paths.length) {
        const idx = cursor;
        cursor += 1;
        const filePath = paths[idx];
        const encodedPath = filePath.split("/").map(encodeURIComponent).join("/");
        const rawUrl = `https://raw.githubusercontent.com/${repoInfo.owner}/${repoInfo.repo}/${encodeURIComponent(branch)}/${encodedPath}`;
        let resp = await fetch(rawUrl);
        if (!resp.ok) {
          const cdnUrl = `https://cdn.jsdelivr.net/gh/${repoInfo.owner}/${repoInfo.repo}@${encodeURIComponent(branch)}/${encodedPath}`;
          resp = await fetch(cdnUrl);
        }
        if (!resp.ok) {
          throw new Error(`Failed to download ${filePath} (HTTP ${resp.status}).`);
        }
        const buf = new Uint8Array(await resp.arrayBuffer());
        filesMap.set(filePath, buf);
        completed += 1;
        const pct = 10 + Math.round((completed / paths.length) * 70);
        setProgress(pct, `Downloaded ${completed}/${paths.length} template files…`);
      }
    }

    await Promise.all(Array.from({ length: Math.min(concurrency, paths.length) }, worker));
    return filesMap;
  }

  async function fetchLocalTemplateZip(branch) {
    if (!isDefaultTemplateRepo()) return null;
    const meta = branchMetadata[branch];
    const safeName = branch.replace(/\//g, "__");
    const archiveRel = (meta && typeof meta.archive === "string" && meta.archive) ? meta.archive : `templates/${safeName}.zip`;
    const cacheTag = encodeURIComponent((meta && meta.sha) ? meta.sha : String(Date.now()));
    setProgress(20, `Downloading template archive for '${branch}'…`);
    try {
      const resp = await fetch(`./${archiveRel}?v=${cacheTag}`);
      if (!resp.ok) return null;
      const buf = new Uint8Array(await resp.arrayBuffer());
      setProgress(75, `Downloaded template archive for '${branch}'.`);
      return buf;
    } catch (_) {
      return null;
    }
  }

  async function handleGenerate() {
    if (fatalError) {
      setActionError(fatalError);
      return;
    }
    clearActionState();

    if (!validateForm()) {
      setActionError("Please fix the highlighted validation errors before generating.");
      return;
    }

    const branch = activeBranch();
    const modName = els.modName.value.trim();
    const modId = els.modId.value.trim();
    const mainClass = deriveMainClass(modName) || "ExampleMod";
    els.generateBtn.disabled = true;

    try {
      setProgress(4, "Loading transformation engine…");
      await ensureCoreModuleLoaded();
      const cachedZipBytes = await fetchLocalTemplateZip(branch);
      const filesMap = cachedZipBytes ? null : await fetchBranchFiles(branch);

      setProgress(85, "Transforming template files…");
      const configPayload = {
        mod_name: modName,
        mod_id: modId,
        authors: els.authors.value,
        maven_group: els.mavenGroup.value.trim(),
        main_class: mainClass,
        description: els.description.value,
        credits: els.credits.value.trim(),
        version_schema: els.versionSchema.value,
        initial_version: els.initialVersion.value.trim(),
        calver_format: activeCalVerPattern() || "YYYY.0M.0D",
        custom_version: els.customVersion.value.trim(),
        license_id: els.licenseId.value,
        custom_license_spdx: els.customLicenseSpdx.value.trim(),
        custom_license_text: els.customLicenseText.value,
        homepage: els.homepage.value.trim(),
        update_json_url: els.updateJsonUrl.value.trim(),
        sources: els.sources.value.trim(),
        issues: els.issues.value.trim(),
        loaders: selectedLoaders(),
        use_config_builder: els.useConfigBuilder.checked,
        use_kotlin: els.useKotlin.checked,
        use_kotlin_dsl: els.useKotlinDsl.checked,
        exclude_generator_files: true,
      };

      let pyResult;
      pyodideInstance.globals.set("_config_json", JSON.stringify(configPayload));
      pyodideInstance.globals.set("_root_dir", modId);

      if (cachedZipBytes) {
        pyodideInstance.globals.set("_template_zip", pyodideInstance.toPy(cachedZipBytes));
        pyResult = await pyodideInstance.runPythonAsync(`
import json
import core

_cfg = json.loads(_config_json)
_files = core.zip_bytes_to_files(bytes(_template_zip), strip_top_dir=True)
_zip_bytes, _summary = core.transform_and_zip(_files, _cfg, root_dir=_root_dir)
(_zip_bytes, json.dumps(_summary))
`);
      } else {
        const pyFiles = pyodideInstance.globals.get("dict")();
        for (const [path, bytes] of filesMap.entries()) {
          pyFiles.set(path, pyodideInstance.toPy(bytes));
        }
        pyodideInstance.globals.set("_input_files", pyFiles);
        pyResult = await pyodideInstance.runPythonAsync(`
import json
import core

_cfg = json.loads(_config_json)
_files = {k: bytes(v) for k, v in _input_files.items()}
_zip_bytes, _summary = core.transform_and_zip(_files, _cfg, root_dir=_root_dir)
(_zip_bytes, json.dumps(_summary))
`);
      }

      const [zipPyProxy, summaryJson] = pyResult.toJs();
      const zipUint8 = new Uint8Array(zipPyProxy);
      pyResult.destroy();

      const summary = JSON.parse(summaryJson);
      const archiveName = `${modId}-${branch}.zip`;
      const blob = new Blob([zipUint8], { type: "application/zip" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = archiveName;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);

      setProgress(100, `Done! Downloaded ${archiveName}.`);
      setActionSuccess(
        `Generated ${archiveName} (${summary.total_files} files, version ${summary.resolved_version}, license ${summary.resolved_license_spdx}).`
      );
    } catch (err) {
      setActionError(`Generation failed: ${err.message}`);
    } finally {
      els.generateBtn.disabled = false;
    }
  }

  // Event wiring
  els.modName.addEventListener("input", () => {
    const name = els.modName.value;
    if (!modIdManuallyEdited) {
      els.modId.value = deriveModId(name);
    }
    if (!mavenGroupManuallyEdited) {
      const id = els.modId.value.trim();
      els.mavenGroup.value = id ? `com.example.${id}` : "";
    }
    clearActionState();
    validateForm();
    updatePreview();
  });

  els.modId.addEventListener("input", () => {
    modIdManuallyEdited = els.modId.value.trim().length > 0;
    if (!mavenGroupManuallyEdited) {
      const id = els.modId.value.trim();
      els.mavenGroup.value = id ? `com.example.${id}` : "";
    }
    clearActionState();
    validateForm();
    updatePreview();
  });

  els.mavenGroup.addEventListener("input", () => {
    mavenGroupManuallyEdited = els.mavenGroup.value.trim().length > 0;
    clearActionState();
    validateForm();
    updatePreview();
  });

  els.initialVersion.addEventListener("input", () => {
    initialVersionManuallyEdited = els.initialVersion.value.trim().length > 0;
    clearActionState();
    validateForm();
    updatePreview();
  });

  els.versionSchema.addEventListener("change", () => {
    updateVersionFieldVisibility();
    clearActionState();
    validateForm();
    updatePreview();
  });

  els.calverFormat.addEventListener("change", () => {
    updateVersionFieldVisibility();
    clearActionState();
    validateForm();
    updatePreview();
  });

  els.licenseId.addEventListener("change", () => {
    const isCustom = els.licenseId.value === "Custom";
    els.customSpdxField.classList.toggle("hidden", !isCustom);
    els.customLicenseTextField.classList.toggle("hidden", !isCustom);
    clearActionState();
    validateForm();
    updatePreview();
  });

  els.branchSelect.addEventListener("change", () => {
    updateLoaderAvailability();
    clearActionState();
    validateForm();
    updatePreview();
  });

  for (const inputEl of [
    els.loaderNeoforge,
    els.loaderForge,
    els.loaderFabric,
    els.authors,
    els.description,
    els.credits,
    els.customCalverPattern,
    els.customVersion,
    els.customLicenseSpdx,
    els.homepage,
    els.updateJsonUrl,
    els.sources,
    els.issues,
    els.useConfigBuilder,
    els.useKotlin,
    els.useKotlinDsl,
  ]) {
    inputEl.addEventListener("input", () => {
      clearActionState();
      validateForm();
      updatePreview();
    });
    inputEl.addEventListener("change", () => {
      clearActionState();
      validateForm();
      updatePreview();
    });
  }

  els.generateBtn.addEventListener("click", handleGenerate);

  updateVersionFieldVisibility();
  updatePreview();
  loadBranches();
  initPyodideRuntime();
})();
