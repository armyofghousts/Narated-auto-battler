const TRAIT_LABELS = {
  sword_infantry: "Sword infantry",
  spear_infantry: "Spear infantry",
  ranged_infantry: "Ranged infantry",
  cavalry: "Cavalry",
  artillery: "Artillery",
  monster: "Monster",
  mage: "Mage",
  shielded: "Shielded",
  armored: "Armored",
  armor_piercing: "Armor piercing",
  fanaticism: "Fanaticism",
  flying: "Flying",
  regeneration: "Regeneration",
  flame_rebirth: "Flame rebirth",
};

const setup = storageGet("wh.setup") || {
  budget: 1000,
  armyA: { faction: "", mode: "manual", allowEnemyInfo: false },
  armyB: { faction: "", mode: "manual", allowEnemyInfo: false },
};
setup.armyA = {
  faction: setup.armyA && setup.armyA.faction ? setup.armyA.faction : "",
  mode: setup.armyA && setup.armyA.mode === "ai" ? "ai" : "manual",
  allowEnemyInfo: Boolean(setup.armyA && setup.armyA.allowEnemyInfo),
};
setup.armyB = {
  faction: setup.armyB && setup.armyB.faction ? setup.armyB.faction : "",
  mode: setup.armyB && setup.armyB.mode === "ai" ? "ai" : "manual",
  allowEnemyInfo: Boolean(setup.armyB && setup.armyB.allowEnemyInfo),
};
if (!Number.isInteger(setup.budget) || setup.budget < 1 || setup.budget > 1000000) {
  setup.budget = 1000;
}

const units = { A: [], B: [] };
const spells = { A: [], B: [] };
const validation = {
  A: { valid: false, errors: [] },
  B: { valid: false, errors: [] },
};
const timers = { A: null, B: null };
const catalogToken = { A: 0, B: 0 };
const bound = { A: false, B: false };

function sideInfo(side) {
  return side === "A" ? setup.armyA : setup.armyB;
}

function other(side) {
  return side === "A" ? "B" : "A";
}

function saveSetup() {
  storageSet("wh.setup", setup);
}

function sanitizeWholeNumber(raw) {
  const digits = String(raw).replace(/\D+/g, "");
  if (digits === "") {
    return "";
  }
  return digits.replace(/^0+(?=\d)/, "");
}

function selectOnFocus(input) {
  const selectAll = () => input.select();
  input.addEventListener("focus", () => {
    window.setTimeout(selectAll, 0);
  });
  input.addEventListener("click", selectAll);
}

function readBudget() {
  const raw = document.getElementById("budget").value.trim();
  if (!/^\d+$/.test(raw)) {
    return null;
  }
  const budget = Number(raw);
  if (budget < 1 || budget > 1000000) {
    return null;
  }
  return budget;
}

function renderShell(side) {
  const panel = document.getElementById(side === "A" ? "panel-a" : "panel-b");
  panel.innerHTML = `
    <div class="panel-head">
      <h2>Army ${side}</h2>
      <label>Faction
        <select id="faction-${side}"></select>
      </label>
    </div>
    <fieldset class="mode-choice">
      <legend>Creation</legend>
      <label><input type="radio" name="mode-${side}" value="manual" checked> Manual creation</label>
      <label><input type="radio" name="mode-${side}" value="ai"> AI-assisted creation</label>
    </fieldset>
    <div class="meter-block">
      <p id="cost-${side}" class="cost-line"></p>
      <div class="points-meter" aria-hidden="true"><span id="meter-${side}"></span></div>
      <p id="status-${side}" class="status-line"></p>
    </div>
    <p id="note-${side}" class="note"></p>
    <label>Spell
      <select id="spell-${side}"><option value="">No spell</option></select>
    </label>
    <div class="table-wrap">
      <table class="unit-table">
        <colgroup>
          <col class="col-portrait">
          <col class="col-name">
          <col class="col-cost">
          <col class="col-attack">
          <col class="col-defense">
          <col class="col-health">
          <col class="col-line">
          <col class="col-traits">
          <col class="col-qty">
        </colgroup>
        <thead>
          <tr>
            <th></th>
            <th>Unit</th>
            <th class="num">Cost</th>
            <th class="num">Attack</th>
            <th class="num">Defense</th>
            <th class="num">Health</th>
            <th class="num">Line</th>
            <th>Traits</th>
            <th class="num">Quantity</th>
          </tr>
        </thead>
        <tbody id="rows-${side}"></tbody>
      </table>
    </div>
    <label>Strategy instructions
      <textarea id="strategy-${side}" maxlength="2000" placeholder="Optional instructions for the AI."></textarea>
    </label>
    <div class="panel-actions">
      <button type="button" id="generate-${side}">AI Generate Army</button>
      <button type="button" id="optimize-${side}" disabled>AI Optimize Army</button>
    </div>
    <label class="check"><input id="permit-${side}" type="checkbox"> Permit AI to view the opposing army</label>
    <div id="preview-${side}" class="preview" hidden></div>
  `;
}

function traitText(types) {
  return types.map((type) => TRAIT_LABELS[type] || type).join(", ");
}

function initials(name) {
  return name.replace(/[^A-Za-z]/g, "").slice(0, 2).toUpperCase() || "UN";
}

function addCell(row, value, className) {
  const cell = document.createElement("td");
  if (className) {
    cell.className = className;
  }
  cell.textContent = value;
  row.appendChild(cell);
}

function fillRows(side) {
  const body = document.getElementById(`rows-${side}`);
  units[side].forEach((unit) => {
    const row = document.createElement("tr");
    const portrait = document.createElement("td");
    if (unit.image) {
      const image = document.createElement("img");
      image.src = unit.image;
      image.alt = "";
      image.className = "unit-image";
      image.width = 30;
      image.height = 30;
      portrait.appendChild(image);
    } else {
      const placeholder = document.createElement("div");
      placeholder.className = "portrait";
      placeholder.textContent = initials(unit.name);
      portrait.appendChild(placeholder);
    }
    row.appendChild(portrait);
    addCell(row, unit.name, "unit-name");
    addCell(row, unit.cost, "num");
    addCell(row, unit.attack, "num");
    addCell(row, unit.defense, "num");
    addCell(row, unit.health, "num");
    addCell(row, `Line ${unit.line}`, "num");
    addCell(row, traitText(unit.types), "traits");
    const quantityCell = document.createElement("td");
    const input = document.createElement("input");
    input.className = "quantity";
    input.type = "text";
    input.inputMode = "numeric";
    input.autocomplete = "off";
    input.spellcheck = false;
    input.value = "0";
    input.dataset.unitId = unit.id;
    input.setAttribute("aria-label", `${unit.name} quantity`);
    quantityCell.appendChild(input);
    row.appendChild(quantityCell);
    body.appendChild(row);
  });
}

function fillSpells(side) {
  const select = document.getElementById(`spell-${side}`);
  spells[side].forEach((spell) => {
    const option = document.createElement("option");
    option.value = spell.id;
    option.textContent = spell.name;
    option.title = spell.description;
    select.appendChild(option);
  });
}

function fillFactionSelect(side, factions) {
  const select = document.getElementById(`faction-${side}`);
  select.replaceChildren();
  factions.forEach((faction) => {
    const option = document.createElement("option");
    option.value = faction;
    option.textContent = faction;
    select.appendChild(option);
  });
}

function quantityInputs(side) {
  return [...document.querySelectorAll(`#rows-${side} input`)];
}

function readQuantity(input) {
  const raw = input.value.trim();
  if (raw === "") {
    return 0;
  }
  if (!/^\d+$/.test(raw)) {
    return 0;
  }
  return Number(raw);
}

function displayQuantity(value) {
  const number = Number(value);
  if (!Number.isInteger(number) || number < 0) {
    return "0";
  }
  return String(number);
}

function magePresent(side) {
  return quantityInputs(side).some((input) => {
    const unit = units[side].find((entry) => entry.id === input.dataset.unitId);
    return unit && unit.mage && readQuantity(input) >= 1;
  });
}

function syncSpell(side) {
  const select = document.getElementById(`spell-${side}`);
  const enabled = magePresent(side);
  select.disabled = !enabled;
  if (!enabled) {
    select.value = "";
  }
}

function readArmy(side) {
  return {
    faction: sideInfo(side).faction,
    units: quantityInputs(side).map((input) => ({
      unitId: input.dataset.unitId,
      quantity: readQuantity(input),
    })).filter((unit) => unit.quantity !== 0),
    spellId: document.getElementById(`spell-${side}`).value || null,
    strategy: document.getElementById(`strategy-${side}`).value,
  };
}

function applyComposition(side, army, explanation) {
  const byId = new Map((army.units || []).map((unit) => [unit.unitId, unit.quantity]));
  quantityInputs(side).forEach((input) => {
    input.value = byId.has(input.dataset.unitId) ? displayQuantity(byId.get(input.dataset.unitId)) : "0";
  });
  syncSpell(side);
  const select = document.getElementById(`spell-${side}`);
  select.value = !select.disabled && army.spellId ? army.spellId : "";
  if (explanation) {
    document.getElementById(`note-${side}`).textContent = explanation;
  }
}

function restore(side) {
  const saved = storageGet(side === "A" ? "wh.armyA" : "wh.armyB");
  if (!saved || saved.faction !== sideInfo(side).faction) {
    syncSpell(side);
    return;
  }
  applyComposition(side, saved);
  document.getElementById(`strategy-${side}`).value = saved.strategy || "";
}

function saveArmy(side) {
  storageSet(side === "A" ? "wh.armyA" : "wh.armyB", readArmy(side));
  saveSetup();
}

function saveArmies() {
  saveArmy("A");
  saveArmy("B");
}

function localCost(side) {
  return quantityInputs(side).reduce((total, input) => {
    const unit = units[side].find((entry) => entry.id === input.dataset.unitId);
    const quantity = readQuantity(input);
    if (!unit || !Number.isInteger(quantity) || quantity < 0) {
      return total;
    }
    return total + unit.cost * quantity;
  }, 0);
}

function showCost(side, spentValue, remainingValue, budgetValue) {
  const spent = spentValue === undefined ? localCost(side) : spentValue;
  const budget = budgetValue === undefined ? setup.budget : budgetValue;
  const remaining = remainingValue === undefined ? budget - spent : remainingValue;
  const costLine = document.getElementById(`cost-${side}`);
  costLine.textContent = `Cost ${spent}. Remaining ${remaining}. Budget ${budget}.`;
  costLine.classList.toggle("error", spent > budget);
  const meter = document.getElementById(`meter-${side}`);
  if (meter) {
    const ratio = budget > 0 ? Math.min(100, (spent / budget) * 100) : 0;
    meter.style.width = `${ratio}%`;
    meter.classList.toggle("over", spent > budget);
  }
}

async function validate(side) {
  showCost(side);
  syncSpell(side);
  const army = readArmy(side);
  try {
    const result = await api("/api/army/validate", {
      faction: army.faction,
      units: army.units,
      spellId: army.spellId,
      budget: setup.budget,
      name: `Army ${side}`,
    });
    validation[side] = result;
    const status = document.getElementById(`status-${side}`);
    status.textContent = result.valid ? "Army is valid." : result.errors.join(" ");
    status.className = result.valid ? "ok" : "error";
    showCost(side, result.totalPoints, result.remainingPoints, result.maximumBudget);
  } catch (error) {
    validation[side] = { valid: false, errors: [errorText(error)] };
    const status = document.getElementById(`status-${side}`);
    status.textContent = errorText(error);
    status.className = "error";
  }
  saveArmy(side);
  updateButtons();
}

function scheduleValidate(side) {
  clearTimeout(timers[side]);
  showCost(side);
  syncSpell(side);
  timers[side] = setTimeout(() => validate(side), 200);
}

function updateButtons() {
  const bothValid = Boolean(validation.A.valid && validation.B.valid);
  const budgetOk = readBudget() !== null;
  document.getElementById("start-battle").disabled = !(bothValid && budgetOk);
  const readiness = document.getElementById("battle-readiness");
  if (bothValid && budgetOk) {
    readiness.textContent = "Both armies are valid.";
    readiness.className = "ok";
  } else {
    readiness.textContent = "Both armies must be valid before the battle can start.";
    readiness.className = "";
  }
  ["A", "B"].forEach((side) => {
    const optimize = document.getElementById(`optimize-${side}`);
    if (!optimize) {
      return;
    }
    const permitted = document.getElementById(`permit-${side}`).checked;
    const generating = document.getElementById(`generate-${side}`).classList.contains("is-busy");
    optimize.disabled = !(bothValid && permitted) || generating;
  });
}

function hasUnits(side) {
  return quantityInputs(side).some((input) => readQuantity(input) > 0);
}

function showTrace(side, trace) {
  if (!trace || !trace.steps) {
    return;
  }
  const note = document.getElementById(`note-${side}`);
  const names = trace.steps.map((step) => {
    const calls = (step.toolCalls || []).map((call) => call.name).join(", ");
    return `Step ${step.step}: ${calls || "final answer"}`;
  });
  note.textContent = `${note.textContent} ${names.join(". ")}`.trim();
}

function renderPreview(side, data) {
  const box = document.getElementById(`preview-${side}`);
  box.hidden = false;
  box.innerHTML = "";
  const heading = document.createElement("h3");
  heading.textContent = "Optimized army";
  box.appendChild(heading);
  const summary = document.createElement("p");
  summary.textContent =
    `${data.explanation} Simulations performed: ${data.simulationsPerformed}. Selected candidate: ${data.selectedIndex}.`;
  box.appendChild(summary);
  const composition = document.createElement("ul");
  (data.army.units || []).forEach((unit) => {
    const known = units[side].find((entry) => entry.id === unit.unitId);
    const item = document.createElement("li");
    item.textContent = `${known ? known.name : unit.unitId}: ${unit.quantity}`;
    composition.appendChild(item);
  });
  box.appendChild(composition);
  const candidates = document.createElement("ul");
  (data.candidates || []).forEach((candidate) => {
    const item = document.createElement("li");
    item.textContent =
      `Candidate ${candidate.index}: ${candidate.winner}, ${candidate.rounds} rounds, surviving ${candidate.survivingValuePercentage}%${candidate.selected ? " (selected)" : ""}`;
    candidates.appendChild(item);
  });
  box.appendChild(candidates);
  const actions = document.createElement("div");
  actions.className = "panel-actions";
  const accept = document.createElement("button");
  accept.type = "button";
  accept.textContent = "Accept";
  accept.addEventListener("click", () => {
    applyComposition(side, data.army, data.explanation);
    box.hidden = true;
    validate(side);
  });
  const reject = document.createElement("button");
  reject.type = "button";
  reject.textContent = "Reject";
  reject.addEventListener("click", () => {
    box.hidden = true;
  });
  actions.appendChild(accept);
  actions.appendChild(reject);
  box.appendChild(actions);
}

function wireQuantities(side) {
  quantityInputs(side).forEach((input) => {
    selectOnFocus(input);
    input.addEventListener("input", () => {
      const next = sanitizeWholeNumber(input.value);
      if (input.value !== next) {
        input.value = next;
      }
      scheduleValidate(side);
    });
    input.addEventListener("blur", () => {
      if (input.value.trim() === "") {
        input.value = "0";
      }
      scheduleValidate(side);
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        input.blur();
      }
    });
  });
}

function applyMode(side) {
  const modeInput = document.querySelector(`input[name="mode-${side}"][value="${sideInfo(side).mode}"]`);
  if (modeInput) {
    modeInput.checked = true;
  }
  document.getElementById(`permit-${side}`).checked = sideInfo(side).allowEnemyInfo;
  const faction = document.getElementById(`faction-${side}`);
  if (sideInfo(side).faction) {
    faction.value = sideInfo(side).faction;
  }
}

async function loadCatalog(side, restoreArmy) {
  const requestId = ++catalogToken[side];
  const faction = sideInfo(side).faction;
  const unitData = await api(`/api/units?faction=${encodeURIComponent(faction)}`);
  if (requestId !== catalogToken[side]) {
    return;
  }
  const spellData = await api(`/api/spells?faction=${encodeURIComponent(faction)}`);
  if (requestId !== catalogToken[side]) {
    return;
  }
  units[side] = unitData.units;
  spells[side] = spellData.spells;
  document.getElementById(`rows-${side}`).replaceChildren();
  const select = document.getElementById(`spell-${side}`);
  select.replaceChildren();
  const empty = document.createElement("option");
  empty.value = "";
  empty.textContent = "No spell";
  select.appendChild(empty);
  select.disabled = false;
  fillRows(side);
  fillSpells(side);
  wireQuantities(side);
  if (restoreArmy) {
    restore(side);
  } else {
    syncSpell(side);
  }
  showCost(side);
}

function setGenerating(side, busy) {
  const button = document.getElementById(`generate-${side}`);
  button.disabled = busy;
  button.classList.toggle("is-busy", busy);
  button.setAttribute("aria-busy", busy ? "true" : "false");
  document.getElementById(`faction-${side}`).disabled = busy;
  if (busy) {
    document.getElementById(`optimize-${side}`).disabled = true;
  }
}

function bind(side) {
  if (bound[side]) {
    return;
  }
  bound[side] = true;
  document.getElementById(`faction-${side}`).addEventListener("change", async () => {
    const select = document.getElementById(`faction-${side}`);
    const nextFaction = select.value;
    const previous = sideInfo(side).faction;
    if (nextFaction === previous) {
      return;
    }
    if (hasUnits(side) && !window.confirm(`Change Army ${side} to ${nextFaction}? Current units and the selected spell will be cleared.`)) {
      select.value = previous;
      return;
    }
    sideInfo(side).faction = nextFaction;
    saveSetup();
    try {
      await loadCatalog(side, false);
      await validate(side);
    } catch (error) {
      document.getElementById("builder-error").textContent = errorText(error);
    }
  });
  document.querySelectorAll(`input[name="mode-${side}"]`).forEach((input) => {
    input.addEventListener("change", () => {
      if (!input.checked) {
        return;
      }
      sideInfo(side).mode = input.value;
      saveSetup();
    });
  });
  document.getElementById(`spell-${side}`).addEventListener("change", () => validate(side));
  document.getElementById(`strategy-${side}`).addEventListener("input", () => saveArmy(side));
  document.getElementById(`permit-${side}`).addEventListener("change", () => {
    sideInfo(side).allowEnemyInfo = document.getElementById(`permit-${side}`).checked;
    saveSetup();
    updateButtons();
  });
  document.getElementById(`generate-${side}`).addEventListener("click", () => generateArmy(side));
  document.getElementById(`optimize-${side}`).addEventListener("click", () => optimizeArmy(side));
}

async function generateArmy(side) {
  if (hasUnits(side) && !window.confirm(`Replace the current Army ${side} with an AI-generated army?`)) {
    return;
  }
  setGenerating(side, true);
  const status = document.getElementById(`status-${side}`);
  status.className = "";
  status.textContent = "The agent is building the army. This can take several minutes.";
  try {
    const body = {
      faction: sideInfo(side).faction,
      budget: setup.budget,
      strategy: document.getElementById(`strategy-${side}`).value,
      allowEnemyInfo: document.getElementById(`permit-${side}`).checked,
    };
    if (body.allowEnemyInfo) {
      const enemy = readArmy(other(side));
      body.enemy = { faction: enemy.faction, units: enemy.units, spellId: enemy.spellId };
    }
    const data = await api("/api/army/generate", body);
    applyComposition(side, data.army, data.army.strategy);
    showTrace(side, data.trace);
    await validate(side);
  } catch (error) {
    status.className = "error";
    status.textContent = errorText(error);
  } finally {
    setGenerating(side, false);
    updateButtons();
  }
}

async function optimizeArmy(side) {
  const button = document.getElementById(`optimize-${side}`);
  button.disabled = true;
  button.classList.add("is-busy");
  const status = document.getElementById(`status-${side}`);
  status.className = "";
  status.textContent = "The agent is comparing candidates. This can take several minutes.";
  try {
    const friendly = readArmy(side);
    const enemy = readArmy(other(side));
    const data = await api("/api/army/optimize", {
      budget: setup.budget,
      strategy: friendly.strategy,
      allowEnemyInfo: true,
      army: { faction: friendly.faction, units: friendly.units, spellId: friendly.spellId },
      enemy: { faction: enemy.faction, units: enemy.units, spellId: enemy.spellId },
    });
    renderPreview(side, data);
    status.textContent = "Review the optimized army, then accept or reject it.";
    status.className = "ok";
  } catch (error) {
    status.className = "error";
    status.textContent = errorText(error);
  } finally {
    button.classList.remove("is-busy");
    updateButtons();
  }
}

document.getElementById("start-battle").addEventListener("click", async () => {
  const button = document.getElementById("start-battle");
  const errorBox = document.getElementById("builder-error");
  const status = document.getElementById("builder-status");
  button.disabled = true;
  button.classList.add("is-busy");
  errorBox.textContent = "";
  status.classList.add("is-loading");
  status.textContent = "Simulating the battle.";
  try {
    const budget = readBudget();
    if (budget === null) {
      errorBox.textContent = "The points budget must be a whole number from 1 to 1000000.";
      return;
    }
    setup.budget = budget;
    saveSetup();
    await validate("A");
    await validate("B");
    if (!validation.A.valid || !validation.B.valid) {
      errorBox.textContent = "Both armies must be valid before the battle can start.";
      return;
    }
    saveArmies();
    const armyA = readArmy("A");
    const armyB = readArmy("B");
    const result = await api("/api/battle/simulate", {
      budget: setup.budget,
      armyA: { faction: armyA.faction, units: armyA.units, spellId: armyA.spellId },
      armyB: { faction: armyB.faction, units: armyB.units, spellId: armyB.spellId },
    });
    storageSet("wh.battleToken", `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`);
    sessionStorage.removeItem("wh.narration");
    storageSet("wh.battle", result);
    window.location.href = "/battle";
  } catch (error) {
    errorBox.textContent = errorText(error);
  } finally {
    button.classList.remove("is-busy");
    status.classList.remove("is-loading");
    if (status.textContent === "Simulating the battle.") {
      status.textContent = "";
    }
    updateButtons();
  }
});

["A", "B"].forEach(renderShell);

const budgetInput = document.getElementById("budget");
budgetInput.value = String(setup.budget);
selectOnFocus(budgetInput);
budgetInput.addEventListener("input", () => {
  const next = sanitizeWholeNumber(budgetInput.value);
  if (budgetInput.value !== next) {
    budgetInput.value = next;
  }
  const budget = readBudget();
  const errorBox = document.getElementById("builder-error");
  if (budget === null) {
    document.getElementById("start-battle").disabled = true;
    if (budgetInput.value !== "") {
      errorBox.textContent = "The points budget must be a whole number from 1 to 1000000.";
    }
    return;
  }
  errorBox.textContent = "";
  setup.budget = budget;
  saveSetup();
  scheduleValidate("A");
  scheduleValidate("B");
});
budgetInput.addEventListener("blur", () => {
  if (readBudget() === null) {
    budgetInput.value = String(setup.budget);
    document.getElementById("builder-error").textContent = "";
    scheduleValidate("A");
    scheduleValidate("B");
  }
});

const builderStatus = document.getElementById("builder-status");
builderStatus.classList.add("is-loading");
builderStatus.textContent = "Loading factions and units.";

api("/api/factions")
  .then((data) => {
    const factions = data.factions || [];
    ["A", "B"].forEach((side) => fillFactionSelect(side, factions));
    if (!factions.includes(setup.armyA.faction)) {
      setup.armyA.faction = factions[0] || "";
    }
    if (!factions.includes(setup.armyB.faction)) {
      setup.armyB.faction = factions[1] || factions[0] || "";
    }
    ["A", "B"].forEach(applyMode);
    saveSetup();
    return Promise.all(["A", "B"].map(async (side) => {
      await loadCatalog(side, true);
      bind(side);
      await validate(side);
    }));
  })
  .catch((error) => {
    document.getElementById("builder-error").textContent = errorText(error);
  })
  .finally(() => {
    builderStatus.classList.remove("is-loading");
    if (builderStatus.textContent === "Loading factions and units.") {
      builderStatus.textContent = "";
    }
  });
