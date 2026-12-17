/* Elden Ring Character Appearance & Slider Studio UI (Player-Friendly, Zero Dev Jargon) */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);

  const CATEGORIES = [
    { id: "template", label: "Face Template" },
    { id: "structure", label: "Face Structure" },
    { id: "hair", label: "Hair & Beard" },
    { id: "eyes", label: "Eyes" },
    { id: "cosmetics", label: "Skin & Makeup" },
    { id: "tattoo", label: "Tattoo & Eyepatch" },
    { id: "body", label: "Body" },
  ];

  const CATEGORY_GROUPS = {
    template: [
      {
        title: "Face Template",
        fields: [
          { sec: "face_template", key: "structure", label: "Bone Structure", type: "select", min: 1, max: 6 },
          { sec: "face_template", key: "emphasis", label: "Form Emphasis", type: "range" },
          { sec: "face_template", key: "age", label: "Apparent Age", type: "range" },
          { sec: "face_template", key: "aesthetic", label: "Facial Aesthetic", type: "range" },
        ],
      },
      {
        title: "Skin Color",
        fields: [
          { sec: "skin_color", rk: "skin_r", gk: "skin_g", bk: "skin_b", label: "Skin Color", type: "color" },
        ],
      },
    ],
    structure: [
      {
        title: "Facial Balance",
        fields: [
          { sec: "face_balance", key: "size", label: "Nose Size", type: "range" },
          { sec: "face_balance", key: "ratio", label: "Nose / Forehead Ratio", type: "range" },
          { sec: "face_balance", key: "protrusion", label: "Face Protrusion", type: "range" },
          { sec: "face_balance", key: "vert", label: "Vertical Face Ratio", type: "range" },
          { sec: "face_balance", key: "slant", label: "Facial Feature Slant", type: "range" },
          { sec: "face_balance", key: "horiz", label: "Horizontal Face Ratio", type: "range" },
        ],
      },
      {
        title: "Forehead / Glabella",
        fields: [
          { sec: "forehead", key: "depth", label: "Forehead Depth", type: "range" },
          { sec: "forehead", key: "protrusion", label: "Forehead Protrusion", type: "range" },
          { sec: "forehead", key: "height", label: "Nose Bridge Height", type: "range" },
          { sec: "forehead", key: "prot1", label: "Bridge Protrusion 1", type: "range" },
          { sec: "forehead", key: "prot2", label: "Bridge Protrusion 2", type: "range" },
          { sec: "forehead", key: "width", label: "Nose Bridge Width", type: "range" },
        ],
      },
      {
        title: "Brow Ridge & Eyes",
        fields: [
          { sec: "brow_ridge", key: "height", label: "Brow Ridge Height", type: "range" },
          { sec: "brow_ridge", key: "inner", label: "Inner Brow Ridge", type: "range" },
          { sec: "brow_ridge", key: "outer", label: "Outer Brow Ridge", type: "range" },
          { sec: "eyes", key: "position", label: "Eye Position", type: "range" },
          { sec: "eyes", key: "size", label: "Eye Size", type: "range" },
          { sec: "eyes", key: "slant", label: "Eye Slant", type: "range" },
          { sec: "eyes", key: "spacing", label: "Eye Spacing", type: "range" },
        ],
      },
      {
        title: "Nose Ridge & Nostrils",
        fields: [
          { sec: "nose_ridge", key: "depth", label: "Nose Ridge Depth", type: "range" },
          { sec: "nose_ridge", key: "length", label: "Nose Ridge Length", type: "range" },
          { sec: "nose_ridge", key: "position", label: "Nose Position", type: "range" },
          { sec: "nose_ridge", key: "tip_height", label: "Nose Tip Height", type: "range" },
          { sec: "nose_ridge", key: "protrusion", label: "Nose Protrusion", type: "range" },
          { sec: "nose_ridge", key: "height", label: "Nose Height", type: "range" },
          { sec: "nose_ridge", key: "slant", label: "Nose Slant", type: "range" },
          { sec: "nostrils", key: "slant", label: "Nostril Slant", type: "range" },
          { sec: "nostrils", key: "size", label: "Nostril Size", type: "range" },
          { sec: "nostrils", key: "width", label: "Nostril Width", type: "range" },
        ],
      },
      {
        title: "Cheeks & Lips",
        fields: [
          { sec: "cheeks", key: "height", label: "Cheekbone Height", type: "range" },
          { sec: "cheeks", key: "depth", label: "Cheekbone Depth", type: "range" },
          { sec: "cheeks", key: "width", label: "Cheekbone Width", type: "range" },
          { sec: "cheeks", key: "protrusion", label: "Cheekbone Protrusion", type: "range" },
          { sec: "cheeks", key: "cheeks", label: "Cheeks", type: "range" },
          { sec: "lips", key: "shape", label: "Lip Shape", type: "range" },
          { sec: "lips", key: "expression", label: "Mouth Expression", type: "range" },
          { sec: "lips", key: "fullness", label: "Lip Fullness", type: "range" },
          { sec: "lips", key: "size", label: "Lip Size", type: "range" },
          { sec: "lips", key: "protrusion", label: "Lip Protrusion", type: "range" },
          { sec: "lips", key: "thickness", label: "Lip Thickness", type: "range" },
        ],
      },
      {
        title: "Mouth, Chin & Jaw",
        fields: [
          { sec: "mouth", key: "protrusion", label: "Mouth Protrusion", type: "range" },
          { sec: "mouth", key: "slant", label: "Mouth Slant", type: "range" },
          { sec: "mouth", key: "occlusion", label: "Occlusion", type: "range" },
          { sec: "mouth", key: "position", label: "Mouth Position", type: "range" },
          { sec: "mouth", key: "width", label: "Mouth Width", type: "range" },
          { sec: "mouth", key: "distance", label: "Mouth-Chin Distance", type: "range" },
          { sec: "chin", key: "tip", label: "Chin Tip Position", type: "range" },
          { sec: "chin", key: "length", label: "Chin Length", type: "range" },
          { sec: "chin", key: "protrusion", label: "Chin Protrusion", type: "range" },
          { sec: "chin", key: "depth", label: "Chin Depth", type: "range" },
          { sec: "chin", key: "size", label: "Chin Size", type: "range" },
          { sec: "chin", key: "height", label: "Chin Height", type: "range" },
          { sec: "chin", key: "width", label: "Chin Width", type: "range" },
          { sec: "jaw", key: "protrusion", label: "Jaw Protrusion", type: "range" },
          { sec: "jaw", key: "width", label: "Jaw Width", type: "range" },
          { sec: "jaw", key: "lower", label: "Lower Jaw", type: "range" },
          { sec: "jaw", key: "contour", label: "Jaw Contour", type: "range" },
        ],
      },
    ],
    hair: [
      {
        title: "Hair",
        fields: [
          { sec: "hair", key: "hair", label: "Hair Style", type: "select", min: 1, max: 37 },
          { sec: "hair", rk: "hair_r", gk: "hair_g", bk: "hair_b", label: "Hair Color", type: "color" },
          { sec: "hair", key: "luster", label: "Luster", type: "range" },
          { sec: "hair", key: "roots", label: "Root Darkness", type: "range" },
          { sec: "hair", key: "white", label: "White Hairs", type: "range" },
        ],
      },
      {
        title: "Eyebrows",
        fields: [
          { sec: "eyebrows", key: "brow", label: "Brow Style", type: "select", min: 1, max: 17 },
          { sec: "eyebrows", rk: "brow_r", gk: "brow_g", bk: "brow_b", label: "Brow Color", type: "color" },
          { sec: "eyebrows", key: "luster", label: "Luster", type: "range" },
          { sec: "eyebrows", key: "roots", label: "Root Darkness", type: "range" },
          { sec: "eyebrows", key: "white", label: "White Hairs", type: "range" },
        ],
      },
      {
        title: "Facial Hair",
        fields: [
          { sec: "facial_hair", key: "beard", label: "Beard Style", type: "select", min: 1, max: 12 },
          { sec: "facial_hair", rk: "beard_r", gk: "beard_g", bk: "beard_b", label: "Beard Color", type: "color" },
          { sec: "facial_hair", key: "luster", label: "Luster", type: "range" },
          { sec: "facial_hair", key: "roots", label: "Root Darkness", type: "range" },
          { sec: "facial_hair", key: "white", label: "White Hairs", type: "range" },
          { sec: "facial_hair", key: "stubble", label: "Stubble", type: "range" },
        ],
      },
      {
        title: "Eyelashes",
        fields: [
          { sec: "eyelashes", key: "lashes", label: "Eyelash Style", type: "select", min: 1, max: 4 },
          { sec: "eyelashes", rk: "lashes_r", gk: "lashes_g", bk: "lashes_b", label: "Eyelash Color", type: "color" },
        ],
      },
    ],
    eyes: [
      {
        title: "Right Eye",
        fields: [
          { sec: "right_eye", key: "iris_size", label: "Right Iris Size", type: "range" },
          { sec: "right_eye", rk: "iris_r", gk: "iris_g", bk: "iris_b", label: "Right Iris Color", type: "color" },
          { sec: "right_eye", key: "clouding", label: "Eye Clouding", type: "range" },
          { sec: "right_eye", rk: "clouding_r", gk: "clouding_g", bk: "clouding_b", label: "Clouding Color", type: "color" },
          { sec: "right_eye", rk: "white_r", gk: "white_g", bk: "white_b", label: "Eye White Color", type: "color" },
          { sec: "right_eye", key: "position", label: "Right Eye Position", type: "range" },
        ],
      },
      {
        title: "Left Eye",
        fields: [
          { sec: "left_eye", key: "iris_size", label: "Left Iris Size", type: "range" },
          { sec: "left_eye", rk: "iris_r", gk: "iris_g", bk: "iris_b", label: "Left Iris Color", type: "color" },
          { sec: "left_eye", key: "clouding", label: "Eye Clouding", type: "range" },
          { sec: "left_eye", rk: "clouding_r", gk: "clouding_g", bk: "clouding_b", label: "Clouding Color", type: "color" },
          { sec: "left_eye", rk: "white_r", gk: "white_g", bk: "white_b", label: "Eye White Color", type: "color" },
          { sec: "left_eye", key: "position", label: "Left Eye Position", type: "range" },
        ],
      },
    ],
    cosmetics: [
      {
        title: "Skin Features",
        fields: [
          { sec: "skin_features", key: "pores", label: "Pores", type: "range" },
          { sec: "skin_features", key: "luster", label: "Skin Luster", type: "range" },
          { sec: "skin_features", key: "dark_circles", label: "Dark Circles", type: "range" },
          { sec: "skin_features", rk: "dark_circles_r", gk: "dark_circles_g", bk: "dark_circles_b", label: "Dark Circles Color", type: "color" },
        ],
      },
      {
        title: "Cosmetics",
        fields: [
          { sec: "cosmetics", key: "eyeliner", label: "Eyeliner", type: "range" },
          { sec: "cosmetics", rk: "eyeliner_r", gk: "eyeliner_g", bk: "eyeliner_b", label: "Eyeliner Color", type: "color" },
          { sec: "cosmetics", key: "upper", label: "Eyeshadow (Upper)", type: "range" },
          { sec: "cosmetics", rk: "upper_r", gk: "upper_g", bk: "upper_b", label: "Upper Shadow Color", type: "color" },
          { sec: "cosmetics", key: "lower", label: "Eyeshadow (Lower)", type: "range" },
          { sec: "cosmetics", rk: "lower_r", gk: "lower_g", bk: "lower_b", label: "Lower Shadow Color", type: "color" },
          { sec: "cosmetics", key: "cheeks", label: "Cheeks", type: "range" },
          { sec: "cosmetics", rk: "cheeks_r", gk: "cheeks_g", bk: "cheeks_b", label: "Cheek Color", type: "color" },
          { sec: "cosmetics", key: "lipstick", label: "Lipstick", type: "range" },
          { sec: "cosmetics", rk: "lipstick_r", gk: "lipstick_g", bk: "lipstick_b", label: "Lipstick Color", type: "color" },
        ],
      },
    ],
    tattoo: [
      {
        title: "Tattoo / Mark",
        fields: [
          { sec: "tattoo_mark_eyepatch", key: "tattoo", label: "Tattoo / Mark Style", type: "select", min: 1, max: 38 },
          { sec: "tattoo_mark_eyepatch", rk: "tattoo_r", gk: "tattoo_g", bk: "tattoo_b", label: "Tattoo Color", type: "color" },
          { sec: "tattoo_mark_eyepatch", key: "vert", label: "Position (Vert.)", type: "range" },
          { sec: "tattoo_mark_eyepatch", key: "horiz", label: "Position (Horiz.)", type: "range" },
          { sec: "tattoo_mark_eyepatch", key: "angle", label: "Angle", type: "range" },
          { sec: "tattoo_mark_eyepatch", key: "expansion", label: "Expansion", type: "range" },
          { sec: "tattoo_mark_eyepatch", key: "flip", label: "Flip", type: "toggle" },
        ],
      },
      {
        title: "Eyepatch",
        fields: [
          { sec: "tattoo_mark_eyepatch", key: "eyepatch", label: "Eyepatch Style", type: "select", min: 1, max: 4 },
          { sec: "tattoo_mark_eyepatch", rk: "eyepatch_r", gk: "eyepatch_g", bk: "eyepatch_b", label: "Eyepatch Color", type: "color" },
        ],
      },
    ],
    body: [
      {
        title: "Body Proportions",
        fields: [
          { sec: "body", key: "head", label: "Head", type: "range" },
          { sec: "body", key: "chest", label: "Chest", type: "range" },
          { sec: "body", key: "abdomen", label: "Abdomen", type: "range" },
          { sec: "body", key: "arms", label: "Arms", type: "range" },
          { sec: "body", key: "legs", label: "Legs", type: "range" },
          { sec: "body", key: "body_hair", label: "Body Hair", type: "range" },
          { sec: "body", rk: "body_hair_r", gk: "body_hair_g", bk: "body_hair_b", label: "Body Hair Color", type: "color" },
        ],
      },
    ],
  };

  const apState = {
    inited: false,
    npcPresets: [],
    npcPortraits: {},
    userLibrary: [],
    saveChars: [],
    saveFavs: [],
    liveActive: null,
    liveFavs: [],
    sourceTab: "npcs", // npcs | library | game
    npcCategory: "ALL",
    search: "",
    activeCategory: "template",
    selectedId: null,
    selectedMeta: null,
    sliders: null,
    applyMode: "live", // live | save
    portraitDataUrl: null,
    livePreviewOn: false,
    originalLiveSliders: null,
    originalLiveName: "",
  };

  function rgbToHex(r, g, b) {
    const h = (n) => Math.max(0, Math.min(255, Number(n) || 0)).toString(16).padStart(2, "0");
    return `#${h(r)}${h(g)}${h(b)}`;
  }

  function hexToRgb(hex) {
    const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex || "");
    if (!m) return [128, 128, 128];
    return [parseInt(m[1], 16), parseInt(m[2], 16), parseInt(m[3], 16)];
  }

  function clone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function setStatus(msg, kind) {
    const el = $("apApplyStatus");
    if (!el) return;
    el.textContent = msg || "";
    el.className = "ap-status" + (kind ? ` ap-status-${kind}` : "");
    el.classList.toggle("hidden", !msg);
  }

  function getApi() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  async function initAppearanceStudio() {
    if (!apState.inited) {
      apState.inited = true;
      wireControls();
      renderCategoryBar();
    }
    const api = getApi();
    if (!api) return;

    if (!apState.npcPresets.length) {
      const [res, portRes] = await Promise.all([api.get_npc_presets(), api.get_npc_portraits()]);
      if (res && res.ok) apState.npcPresets = res.presets || [];
      if (portRes && portRes.ok) apState.npcPortraits = portRes.portraits || {};
    }
    const lib = await api.get_appearance_library();
    if (lib && lib.ok) apState.userLibrary = lib.presets || [];

    if (!apState.sliders && apState.npcPresets.length) {
      loadPresetIntoEditor(apState.npcPresets[0]);
    }
    await refreshSaveSlots(true);
    renderPresetList();
    renderTargetDropdown();
  }

  function renderPreviewCard() {
    const sl = apState.sliders;
    if (!sl) return;
    const base = sl.base || {};
    if ($("apPreviewName")) $("apPreviewName").textContent = base.name || "Character";
    const catTxt = (apState.selectedMeta && apState.selectedMeta.category) ? `${apState.selectedMeta.category} · ` : "";
    if ($("apPreviewSub")) {
      $("apPreviewSub").textContent = `${catTxt}Type ${base.body_type || "A"} · ${base.age || "Young"} · Hair ${sl.hair?.hair ?? 1}`;
    }

    const skinHex = rgbToHex(sl.skin_color?.skin_r, sl.skin_color?.skin_g, sl.skin_color?.skin_b);
    const hairHex = rgbToHex(sl.hair?.hair_r, sl.hair?.hair_g, sl.hair?.hair_b);
    const eyeHex = rgbToHex(sl.right_eye?.iris_r, sl.right_eye?.iris_g, sl.right_eye?.iris_b);
    ["apDotSkin", "apSwSkin"].forEach((id) => { if ($(id)) $(id).style.backgroundColor = skinHex; });
    ["apDotHair", "apSwHair"].forEach((id) => { if ($(id)) $(id).style.backgroundColor = hairHex; });
    ["apDotEye", "apSwEye"].forEach((id) => { if ($(id)) $(id).style.backgroundColor = eyeHex; });

    const imgUrl = (apState.selectedId && apState.npcPortraits[apState.selectedId])
      || (apState.selectedMeta && apState.selectedMeta.portrait)
      || apState.portraitDataUrl
      || null;
    const imgEl = $("apPreviewImg");
    const phEl = $("apPreviewPlaceholder");
    if (imgEl && phEl) {
      if (imgUrl) {
        imgEl.src = imgUrl;
        imgEl.classList.remove("hidden");
        phEl.classList.add("hidden");
      } else {
        imgEl.src = "";
        imgEl.classList.add("hidden");
        phEl.classList.remove("hidden");
      }
    }
  }

  async function applyLivePreviewIfEnabled() {
    if (!apState.livePreviewOn || !apState.sliders) return;
    const api = getApi();
    if (!api) return;
    const onlineSafe = $("apOnlineSafeCb") ? $("apOnlineSafeCb").checked : true;
    const parts = getSelectedPartialGroups();
    if (parts && parts.length === 0) return;
    const res = await api.apply_appearance_live("character", 0, apState.sliders, onlineSafe, parts);
    if (res && res.ok) {
      setStatus(`Previewing "${apState.sliders.base?.name || "Look"}" in-game! Touch any slider at the Clouded Mirror to refresh.`, "ok");
    } else if (res && res.error) {
      setStatus(res.error, "err");
    }
  }

  function loadPresetIntoEditor(preset) {
    if (!preset || !preset.sliders) return;
    apState.selectedId = preset.id || null;
    apState.selectedMeta = preset;
    apState.sliders = clone(preset.sliders);
    syncEditorHeader();
    renderEditorFields();
    renderPreviewCard();
    renderSafetyNotice();
    renderPresetList();
    if (apState.livePreviewOn) {
      applyLivePreviewIfEnabled();
    }
  }

  function syncEditorHeader() {
    if (!apState.sliders) return;
    const base = apState.sliders.base || {};
    if ($("apNameInput")) $("apNameInput").value = base.name || "Character";
    if ($("apBodyTypeSel")) $("apBodyTypeSel").value = base.body_type === "B" ? "B" : "A";
    if ($("apAgeSel")) $("apAgeSel").value = base.age || "Young";
  }

  function renderSafetyNotice() {
    const box = $("apSafetyNotice");
    if (!box) return;
    const notes = (apState.selectedMeta && apState.selectedMeta.safetyNotes) || [];
    const safeOn = $("apOnlineSafeCb") ? $("apOnlineSafeCb").checked : true;
    if (!notes.length) {
      box.classList.add("hidden");
      return;
    }
    box.classList.remove("hidden");
    box.textContent = safeOn
      ? "Note: This character uses a unique NPC-only style. Safe for Online Play will automatically match it to the closest playable style."
      : "Note: Safe for Online Play is off — exact NPC styles will be used (recommended for offline play only).";
  }

  function renderCategoryBar() {
    const host = $("apCatBar");
    if (!host) return;
    host.innerHTML = "";
    CATEGORIES.forEach((c) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "ap-cat-pill" + (apState.activeCategory === c.id ? " active" : "");
      b.textContent = c.label;
      b.addEventListener("click", () => {
        apState.activeCategory = c.id;
        renderCategoryBar();
        renderEditorFields();
      });
      host.appendChild(b);
    });
  }

  function renderEditorFields() {
    const host = $("apSliderHost");
    if (!host || !apState.sliders) return;
    host.innerHTML = "";
    const groups = CATEGORY_GROUPS[apState.activeCategory] || [];

    groups.forEach((grp) => {
      const card = document.createElement("div");
      card.className = "ap-group-card";
      const hdr = document.createElement("div");
      hdr.className = "ap-group-hdr";
      hdr.textContent = grp.title;
      card.appendChild(hdr);

      grp.fields.forEach((f) => {
        const secObj = apState.sliders[f.sec] || (apState.sliders[f.sec] = {});
        const row = document.createElement("div");
        row.className = "ap-field-row";

        const lbl = document.createElement("span");
        lbl.className = "ap-field-lbl";
        lbl.textContent = f.label;
        row.appendChild(lbl);

        if (f.type === "range") {
          const val = Number(secObj[f.key] ?? 128);
          const rng = document.createElement("input");
          rng.type = "range";
          rng.min = "0";
          rng.max = "255";
          rng.value = String(val);
          rng.className = "ap-range";

          const num = document.createElement("input");
          num.type = "number";
          num.min = "0";
          num.max = "255";
          num.value = String(val);
          num.className = "ap-num";

          const update = (v) => {
            const c = Math.max(0, Math.min(255, Math.round(Number(v) || 0)));
            secObj[f.key] = c;
            rng.value = String(c);
            num.value = String(c);
          };
          rng.addEventListener("input", () => update(rng.value));
          num.addEventListener("change", () => update(num.value));
          row.appendChild(rng);
          row.appendChild(num);
        } else if (f.type === "select") {
          const sel = document.createElement("select");
          sel.className = "er-sel ap-sel-sm";
          const cur = Number(secObj[f.key] ?? f.min);
          for (let i = f.min; i <= f.max; i++) {
            const opt = document.createElement("option");
            opt.value = String(i);
            opt.textContent = f.key === "structure" ? `Bone Structure ${i}` : `Style ${i}`;
            if (i === cur) opt.selected = true;
            sel.appendChild(opt);
          }
          sel.addEventListener("change", () => {
            secObj[f.key] = Number(sel.value);
          });
          row.appendChild(sel);
        } else if (f.type === "toggle") {
          const sel = document.createElement("select");
          sel.className = "er-sel ap-sel-sm";
          const cur = String(secObj[f.key] || "OFF").toUpperCase() === "ON" ? "ON" : "OFF";
          ["OFF", "ON"].forEach((v) => {
            const opt = document.createElement("option");
            opt.value = v;
            opt.textContent = v === "ON" ? "On" : "Off";
            if (v === cur) opt.selected = true;
            sel.appendChild(opt);
          });
          sel.addEventListener("change", () => {
            secObj[f.key] = sel.value;
          });
          row.appendChild(sel);
        } else if (f.type === "color") {
          const wrap = document.createElement("div");
          wrap.className = "ap-color-wrap";
          const picker = document.createElement("input");
          picker.type = "color";
          picker.className = "ap-color-swatch";
          picker.value = rgbToHex(secObj[f.rk], secObj[f.gk], secObj[f.bk]);

          const makeCh = (chKey, tag) => {
            const sp = document.createElement("span");
            sp.className = "ap-rgb-lbl";
            sp.textContent = tag;
            const inp = document.createElement("input");
            inp.type = "number";
            inp.min = "0";
            inp.max = "255";
            inp.className = "ap-num ap-rgb-num";
            inp.value = String(Number(secObj[chKey] ?? 0));
            return { sp, inp };
          };
          const chR = makeCh(f.rk, "R");
          const chG = makeCh(f.gk, "G");
          const chB = makeCh(f.bk, "B");

          const syncFromNums = () => {
            secObj[f.rk] = Math.max(0, Math.min(255, Number(chR.inp.value) || 0));
            secObj[f.gk] = Math.max(0, Math.min(255, Number(chG.inp.value) || 0));
            secObj[f.bk] = Math.max(0, Math.min(255, Number(chB.inp.value) || 0));
            picker.value = rgbToHex(secObj[f.rk], secObj[f.gk], secObj[f.bk]);
          };
          picker.addEventListener("input", () => {
            const [r, g, b] = hexToRgb(picker.value);
            secObj[f.rk] = r;
            secObj[f.gk] = g;
            secObj[f.bk] = b;
            chR.inp.value = String(r);
            chG.inp.value = String(g);
            chB.inp.value = String(b);
          });
          chR.inp.addEventListener("change", syncFromNums);
          chG.inp.addEventListener("change", syncFromNums);
          chB.inp.addEventListener("change", syncFromNums);

          wrap.appendChild(picker);
          wrap.appendChild(chR.sp); wrap.appendChild(chR.inp);
          wrap.appendChild(chG.sp); wrap.appendChild(chG.inp);
          wrap.appendChild(chB.sp); wrap.appendChild(chB.inp);
          row.appendChild(wrap);
        }

        card.appendChild(row);
      });
      host.appendChild(card);
    });
  }

  function renderPresetList() {
    const host = $("apPresetList");
    if (!host) return;
    host.innerHTML = "";
    const q = (apState.search || "").trim().toLowerCase();

    if ($("apNpcCatRow")) {
      $("apNpcCatRow").classList.toggle("hidden", apState.sourceTab !== "npcs");
    }

    let items = [];
    if (apState.sourceTab === "npcs") {
      items = apState.npcPresets.filter((p) => {
        if (apState.npcCategory !== "ALL" && p.category !== apState.npcCategory) return false;
        if (q && !p.name.toLowerCase().includes(q) && !p.category.toLowerCase().includes(q)) return false;
        return true;
      });
    } else if (apState.sourceTab === "library") {
      items = apState.userLibrary.filter((p) => !q || (p.name || "").toLowerCase().includes(q));
    } else {
      if (apState.liveActive) {
        items.push({
          id: "live_active",
          name: `${apState.liveActive.base?.name || "Active Character"} (In-Game)`,
          category: "Currently Playing",
          bodyType: apState.liveActive.base?.body_type || "A",
          age: apState.liveActive.base?.age || "Young",
          sliders: apState.liveActive,
        });
      }
      apState.saveChars.forEach((c) => {
        items.push({
          id: `save_char_${c.slot}`,
          name: `${c.name} (Lv. ${c.level})`,
          category: `Save Slot ${c.slot + 1}`,
          bodyType: c.sliders?.base?.body_type || "A",
          age: c.sliders?.base?.age || "Young",
          sliders: c.sliders,
        });
      });
      apState.saveFavs.forEach((f) => {
        if (!f.occupied || !f.sliders) return;
        items.push({
          id: `save_fav_${f.slot}`,
          name: f.label,
          category: "Saved Favorite",
          bodyType: f.sliders?.base?.body_type || "A",
          age: f.sliders?.base?.age || "Young",
          sliders: f.sliders,
        });
      });
      if (q) items = items.filter((p) => p.name.toLowerCase().includes(q));
    }

    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "ap-empty";
      empty.textContent = apState.sourceTab === "library"
        ? "No saved looks yet. Pick an NPC or import a share code, then click Save to My Library."
        : (apState.sourceTab === "game"
          ? "Click Read From Game or Read From Save above to load your existing characters and favorites."
          : "No matching NPC presets found.");
      host.appendChild(empty);
      return;
    }

    items.forEach((p) => {
      const row = document.createElement("div");
      row.className = "ap-preset-row" + (apState.selectedId === p.id ? " active" : "");

      const main = document.createElement("div");
      main.className = "ap-preset-main";
      const nm = document.createElement("div");
      nm.className = "ap-preset-name";
      nm.textContent = p.name;
      const sub = document.createElement("div");
      sub.className = "ap-preset-sub";
      sub.textContent = `${p.category || "Saved Look"} · Type ${p.bodyType || "A"} · ${p.age || "Young"}`;
      main.appendChild(nm);
      main.appendChild(sub);
      row.appendChild(main);

      if (apState.sourceTab === "library") {
        const del = document.createElement("button");
        del.type = "button";
        del.className = "banner-close";
        del.title = "Delete saved look";
        del.textContent = "\u00d7";
        del.addEventListener("click", async (ev) => {
          ev.stopPropagation();
          const api = getApi();
          if (!api) return;
          const res = await api.delete_appearance_preset(p.id);
          if (res && res.ok) {
            apState.userLibrary = res.presets || [];
            renderPresetList();
          }
        });
        row.appendChild(del);
      }

      row.addEventListener("click", () => loadPresetIntoEditor(p));
      host.appendChild(row);
    });
  }

  async function refreshSaveSlots(silent) {
    const api = getApi();
    if (!api) return;
    const res = await api.read_save_appearances(null);
    if (res && res.ok) {
      apState.saveChars = res.characters || [];
      apState.saveFavs = res.favorites || [];
      renderTargetDropdown();
      if (!silent) {
        apState.sourceTab = "game";
        syncSourceTabs();
        renderPresetList();
        setStatus(`Loaded ${apState.saveChars.length} character(s) and ${apState.saveFavs.filter((f) => f.occupied).length} favorite(s) from your save file.`, "ok");
      }
    } else if (!silent) {
      setStatus((res && res.error) || "Could not read your save file.", "err");
    }
  }

  async function refreshLiveFromGame() {
    const api = getApi();
    if (!api) return;
    const res = await api.read_live_appearances();
    if (res && res.ok) {
      apState.liveActive = res.activeSliders;
      apState.liveFavs = res.favorites || [];
      loadPresetIntoEditor({
        id: "live_active",
        name: res.characterName || "Active Character",
        category: "Currently Playing",
        sliders: res.activeSliders,
      });
      apState.sourceTab = "game";
      syncSourceTabs();
      renderPresetList();
      setStatus(`Loaded "${res.characterName}" from your running game.`, "ok");
    } else {
      setStatus((res && res.error) || "Could not read from the running game.", "err");
    }
  }

  function renderTargetDropdown() {
    const sel = $("apTargetSel");
    if (!sel) return;
    const prev = sel.value;
    sel.innerHTML = "";

    if (apState.applyMode === "live") {
      const optActive = document.createElement("option");
      optActive.value = "character:0";
      optActive.textContent = "Active Character (Currently Playing)";
      sel.appendChild(optActive);
    } else {
      if (apState.saveChars.length) {
        const og = document.createElement("optgroup");
        og.label = "Characters in Save File";
        apState.saveChars.forEach((c) => {
          const o = document.createElement("option");
          o.value = `character:${c.slot}`;
          o.textContent = `${c.name} (Lv. ${c.level} · Slot ${c.slot + 1})`;
          og.appendChild(o);
        });
        sel.appendChild(og);
      } else {
        const o = document.createElement("option");
        o.value = "character:0";
        o.textContent = "Character Slot 1";
        sel.appendChild(o);
      }
    }

    const favGroup = document.createElement("optgroup");
    favGroup.label = "Favorites Slots (1 – 15)";
    for (let i = 0; i < 15; i++) {
      const occ = apState.applyMode === "save" && apState.saveFavs[i] && apState.saveFavs[i].occupied;
      const o = document.createElement("option");
      o.value = `favorite:${i}`;
      o.textContent = `Favorite Slot ${i + 1}${occ ? " (In Use)" : " (Empty)"}`;
      favGroup.appendChild(o);
    }
    sel.appendChild(favGroup);

    if (prev && Array.from(sel.options).some((o) => o.value === prev)) {
      sel.value = prev;
    }

    if ($("apApplyHint")) {
      $("apApplyHint").textContent = apState.applyMode === "live"
        ? "Applies instantly while playing offline. Stand at the Clouded Mirror or fast travel to refresh your character's face, then save normally."
        : "Edits your save file directly (works even if the game is closed or you play online). A backup copy is created automatically before every change.";
    }
  }

  function getSelectedPartialGroups() {
    const ids = [
      ["apPartFace", "face"],
      ["apPartHair", "hair"],
      ["apPartEyes", "eyes"],
      ["apPartCosmetics", "cosmetics"],
      ["apPartBody", "body"],
      ["apPartColors", "colors"],
    ];
    const picked = ids.filter(([elId]) => $(elId) && $(elId).checked).map(([, g]) => g);
    return picked.length === ids.length ? null : picked;
  }

  function syncSourceTabs() {
    document.querySelectorAll(".ap-src-tab").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.src === apState.sourceTab);
    });
  }

  function wireControls() {
    document.querySelectorAll(".ap-src-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        apState.sourceTab = btn.dataset.src;
        syncSourceTabs();
        renderPresetList();
      });
    });

    $("apSearchInput")?.addEventListener("input", (e) => {
      apState.search = e.target.value || "";
      renderPresetList();
    });

    $("apNpcCatSel")?.addEventListener("change", (e) => {
      apState.npcCategory = e.target.value || "ALL";
      renderPresetList();
    });

    $("apNameInput")?.addEventListener("input", (e) => {
      if (apState.sliders) {
        apState.sliders.base.name = e.target.value;
        renderPreviewCard();
      }
    });
    $("apBodyTypeSel")?.addEventListener("change", (e) => {
      if (apState.sliders) {
        apState.sliders.base.body_type = e.target.value;
        renderPreviewCard();
      }
    });
    $("apAgeSel")?.addEventListener("change", (e) => {
      if (apState.sliders) {
        apState.sliders.base.age = e.target.value;
        renderPreviewCard();
      }
    });

    // Live Mirror Preview toggle + 1-click Restore Original Look
    $("apLivePreviewCb")?.addEventListener("change", async (e) => {
      const wantOn = Boolean(e.target.checked);
      const api = getApi();
      const hint = $("apLivePreviewHint");
      const restoreBtn = $("apRestoreOrigBtn");
      if (!wantOn) {
        apState.livePreviewOn = false;
        if (hint) hint.classList.add("hidden");
        return;
      }
      if (!api) {
        e.target.checked = false;
        return;
      }
      setStatus("Saving a backup of your current in-game look...", "");
      const live = await api.read_live_appearances();
      if (!live || !live.ok || !live.activeSliders) {
        e.target.checked = false;
        apState.livePreviewOn = false;
        setStatus((live && live.error) || "Load into your character offline first to use Live Mirror Preview.", "err");
        return;
      }
      apState.originalLiveSliders = clone(live.activeSliders);
      apState.originalLiveName = live.characterName || "Your Character";
      apState.livePreviewOn = true;
      if (restoreBtn) restoreBtn.classList.remove("hidden");
      if (hint) {
        hint.textContent = `Backed up "${apState.originalLiveName}". Click any NPC to preview live in-game, or click Restore Original Look anytime.`;
        hint.classList.remove("hidden");
      }
      await applyLivePreviewIfEnabled();
    });

    $("apRestoreOrigBtn")?.addEventListener("click", async () => {
      const api = getApi();
      if (!api || !apState.originalLiveSliders) return;
      const res = await api.apply_appearance_live("character", 0, apState.originalLiveSliders, false, null);
      if (res && res.ok) {
        setStatus(`Restored "${apState.originalLiveName}" back to their original look!`, "ok");
      } else {
        setStatus((res && res.error) || "Could not restore original look.", "err");
      }
    });

    $("apOnlineSafeCb")?.addEventListener("change", () => renderSafetyNotice());

    document.querySelectorAll(".ap-mode-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        apState.applyMode = btn.dataset.mode;
        document.querySelectorAll(".ap-mode-btn").forEach((b) => b.classList.toggle("active", b.dataset.mode === apState.applyMode));
        renderTargetDropdown();
      });
    });

    // Quick partial-apply presets
    const setParts = (list) => {
      const map = { face: "apPartFace", hair: "apPartHair", eyes: "apPartEyes", cosmetics: "apPartCosmetics", body: "apPartBody", colors: "apPartColors" };
      Object.entries(map).forEach(([k, id]) => {
        if ($(id)) $(id).checked = list.includes(k);
      });
    };
    $("apPartsAllBtn")?.addEventListener("click", () => setParts(["face", "hair", "eyes", "cosmetics", "body", "colors"]));
    $("apPartsFaceBtn")?.addEventListener("click", () => setParts(["face"]));
    $("apPartsHairBtn")?.addEventListener("click", () => setParts(["hair"]));
    $("apPartsBodyBtn")?.addEventListener("click", () => setParts(["body"]));

    $("apReadLiveBtn")?.addEventListener("click", () => refreshLiveFromGame());
    $("apReadSaveBtn")?.addEventListener("click", () => refreshSaveSlots(false));

    $("apSaveLibBtn")?.addEventListener("click", async () => {
      const api = getApi();
      if (!api || !apState.sliders) return;
      const name = ($("apNameInput")?.value || "Saved Look").trim() || "Saved Look";
      const res = await api.save_appearance_preset({ name, sliders: apState.sliders });
      if (res && res.ok) {
        apState.userLibrary = res.presets || [];
        setStatus(`Saved "${name}" to My Library.`, "ok");
        if (apState.sourceTab === "library") renderPresetList();
      } else {
        setStatus((res && res.error) || "Could not save preset.", "err");
      }
    });

    $("apApplyBtn")?.addEventListener("click", async () => {
      const api = getApi();
      if (!api || !apState.sliders) return;
      const [kind, idxStr] = ($("apTargetSel")?.value || "character:0").split(":");
      const idx = Number(idxStr) || 0;
      const onlineSafe = $("apOnlineSafeCb") ? $("apOnlineSafeCb").checked : true;
      const parts = getSelectedPartialGroups();
      if (parts && parts.length === 0) {
        setStatus("Select at least one part to apply (Face, Hair, Eyes, etc.).", "err");
        return;
      }

      setStatus("Applying appearance...", "");
      let res;
      if (apState.applyMode === "live") {
        res = await api.apply_appearance_live(kind, idx, apState.sliders, onlineSafe, parts);
        if (res && res.ok) {
          const tip = kind === "favorite"
            ? `Applied to ${res.targetLabel}! Open the Clouded Mirror -> Favorites to view it.`
            : `Applied to ${res.targetLabel}! Touch any slider at the Clouded Mirror or fast travel to refresh your character's face.`;
          setStatus(tip, "ok");
        } else {
          setStatus((res && res.error) || "Could not apply to the running game.", "err");
        }
      } else {
        res = await api.apply_appearance_to_save(null, kind, idx, apState.sliders, onlineSafe, parts);
        if (res && res.ok) {
          await refreshSaveSlots(true);
          setStatus(`Saved to ${res.targetLabel}! An automatic backup of your save was created.`, "ok");
        } else {
          setStatus((res && res.error) || "Could not update your save file.", "err");
        }
      }
    });

    // Import Share Code / File
    $("apImportCodeBtn")?.addEventListener("click", async () => {
      const api = getApi();
      const code = ($("apCodeInput")?.value || "").trim();
      if (!api || !code) {
        setStatus("Paste an EldenBlingSliders share code or link first.", "err");
        return;
      }
      setStatus("Loading share code...", "");
      const res = await api.import_slider_code(code);
      if (res && res.ok && res.sliders) {
        loadPresetIntoEditor({ id: null, name: res.sliders.base?.name || "Imported Look", sliders: res.sliders });
        setStatus(`Loaded "${res.sliders.base?.name || "Imported Look"}"!`, "ok");
      } else {
        setStatus((res && res.error) || "Could not load that share code.", "err");
      }
    });

    $("apImportFileBtn")?.addEventListener("click", async () => {
      const api = getApi();
      if (!api) return;
      const res = await api.import_slider_file();
      if (res && res.ok && res.sliders) {
        loadPresetIntoEditor({ id: null, name: res.sliders.base?.name || "Imported File", sliders: res.sliders });
        setStatus(`Imported "${res.sliders.base?.name || "Slider File"}"!`, "ok");
      } else if (res && !res.cancelled) {
        setStatus(res.error || "Could not read slider file.", "err");
      }
    });

    $("apCopyCodeBtn")?.addEventListener("click", async () => {
      const api = getApi();
      if (!api || !apState.sliders) return;
      const res = await api.export_slider_code(apState.sliders);
      if (res && res.ok) {
        setStatus("Share code copied to your clipboard!", "ok");
      } else {
        setStatus((res && res.error) || "Could not create share code.", "err");
      }
    });

    $("apExportJsonBtn")?.addEventListener("click", async () => {
      const api = getApi();
      if (!api || !apState.sliders) return;
      const res = await api.export_slider_json_file(apState.sliders);
      if (res && res.ok) {
        setStatus("Saved EldenBlingSliders-compatible slider file!", "ok");
      } else if (res && !res.cancelled) {
        setStatus(res.error || "Could not export slider file.", "err");
      }
    });

    $("apAttachImgBtn")?.addEventListener("click", async () => {
      const api = getApi();
      if (!api) return;
      const res = await api.browse_appearance_portrait();
      if (res && res.ok && res.dataUrl) {
        apState.portraitDataUrl = res.dataUrl;
        if ($("apPortraitThumb")) {
          $("apPortraitThumb").src = res.dataUrl;
          $("apPortraitThumb").classList.remove("hidden");
        }
        if ($("apClearImgBtn")) $("apClearImgBtn").classList.remove("hidden");
      }
    });

    $("apClearImgBtn")?.addEventListener("click", () => {
      apState.portraitDataUrl = null;
      if ($("apPortraitThumb")) {
        $("apPortraitThumb").src = "";
        $("apPortraitThumb").classList.add("hidden");
      }
      if ($("apClearImgBtn")) $("apClearImgBtn").classList.add("hidden");
    });

    $("apExportCardBtn")?.addEventListener("click", async () => {
      const api = getApi();
      if (!api || !apState.sliders) return;
      const creator = ($("apCreatorInput")?.value || "").trim();
      setStatus("Generating slider card image...", "");
      const res = await api.export_slider_card_png(apState.sliders, apState.portraitDataUrl, creator, true);
      if (res && res.ok) {
        setStatus("Saved slider card image (PNG)!", "ok");
      } else if (res && !res.cancelled) {
        setStatus(res.error || "Could not save slider card image.", "err");
      } else {
        setStatus("", "");
      }
    });
  }

  window.__initAppearanceStudio = initAppearanceStudio;
})();
