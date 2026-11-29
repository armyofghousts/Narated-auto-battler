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

const setup = storageGet("wh.setup");
if (!setup) {
  window.location.href = "/";
  throw new Error("Battle setup is missing.");
}

const units = { A: [], B: [] };
const spells = { A: [], B: [] };
const validation = {
  A: { valid: false, errors: [] },
  B: { valid: false, errors: [] },
};
const timers = { A: null, B: null };

document.getElementById("budget-line").textContent = `Shared points budget: ${setup.budget}`;

function sideInfo(side) {
  return side === "A" ? setup.armyA : setup.armyB;
}

function other(side) {
  return side === "A" ? "B" : "A";
}

function renderShell(side) {
  const info = sideInfo(side);
  const panel = document.getElementById(side === "A" ? "panel-a" : "panel-b");
  const generate = info.mode === "ai"
    ? `<button type="button" id="generate-${side}">AI Generate Army</button>`
    : "";
  panel.innerHTML = `
    <h2>Army ${side}</h2>
    <p>${info.faction} · ${info.mode === "ai" ? "AI-assisted creation" : "Manual creation"}</p>
    <p id="cost-${side}"></p>
    <p id="status-${side}"></p>
    <p id="note-${side}"></p>
    <label>Spell
      <select id="spell-${side}"><option value="">No spell</option></select>
    </label>
    <table>
      <thead>
        <tr>
          <th></th><th>Unit</th><th>Cost</th><th>Attack</th><th>Defense</th><th>Health</th><th>Line</th><th>Traits</th><th>Quantity</th>
        </tr>
      </thead>
      <tbody id="rows-${side}"></tbody>
    </table>
    <label>Strategy instructions
      <textarea id="strategy-${side}" maxlength="2000" placeholder="Optional instructions for the AI."></textarea>
    </label>
    ${generate}
    <label><input id="permit-${side}" type="checkbox"> Permit AI to view the opposing army</label>
    <button type="button" id="optimize-${side}" disabled>AI Optimize Army</button>
    <div id="preview-${side}" hidden></div>
  `;
}

function traitText(types) {
  return types.map((type) => TRAIT_LABELS[type] || type).join(", ");
}

function initials(name) {
  return name.replace(/[^A-Za-z]/g, "").slice(0, 2).toUpperCase() || "UN";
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
      image.width = 36;
      image.height = 36;
      portrait.appendChild(image);
    } else {
      const placeholder = document.createElement("div");
      placeholder.className = "portrait";
      placeholder.textContent = initials(unit.name);
      portrait.appendChild(placeholder);
    }
    row.appendChild(portrait);
    [unit.name, unit.cost, unit.attack, unit.defense, unit.health, `Line ${unit.line}`, traitText(unit.types)].forEach((value) => {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.appendChild(cell);
    });
    const quantityCell = document.createElement("td");
    const input = document.createElement("input");
    input.className = "quantity";
    input.type = "number";
    input.min = "0";
    input.step = "1";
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

function quantityInputs(side) {
  return [...document.querySelectorAll(`#rows-${side} input`)];
}

function readQuantity(input) {
  if (input.value.trim() === "") {
    return 0;
  }
  return Number(input.value);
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
    input.value = byId.has(input.dataset.unitId) ? byId.get(input.dataset.unitId) : 0;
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

function saveArmies() {
  storageSet("wh.armyA", readArmy("A"));
  storageSet("wh.armyB", readArmy("B"));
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

function showCost(side) {
  const spent = localCost(side);
  document.getElementById(`cost-${side}`).textContent =
    `Cost ${spent}. Remaining ${setup.budget - spent}. Budget ${setup.budget}.`;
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
    document.getElementById(`cost-${side}`).textContent =
      `Cost ${result.totalPoints}. Remaining ${result.remainingPoints}. Budget ${result.maximumBudget}.`;
  } catch (error) {
    validation[side] = { valid: false, errors: [errorText(error)] };
    const status = document.getElementById(`status-${side}`);
    status.textContent = errorText(error);
    status.className = "error";
  }
  saveArmies();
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
  document.getElementById("start-battle").disabled = !bothValid;
  ["A", "B"].forEach((side) => {
    const permitted = document.getElementById(`permit-${side}`).checked;
    document.getElementById(`optimize-${side}`).disabled = !(bothValid && permitted);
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
  box.appendChild(accept);
  box.appendChild(reject);
}

function bind(side) {
  quantityInputs(side).forEach((input) => {
    input.addEventListener("input", () => scheduleValidate(side));
  });
  document.getElementById(`spell-${side}`).addEventListener("change", () => validate(side));
  document.getElementById(`strategy-${side}`).addEventListener("change", saveArmies);
  document.getElementById(`permit-${side}`).addEventListener("change", updateButtons);
  const generate = document.getElementById(`generate-${side}`);
  if (generate) {
    generate.addEventListener("click", () => generateArmy(side));
  }
  document.getElementById(`optimize-${side}`).addEventListener("click", () => optimizeArmy(side));
}

async function generateArmy(side) {
  if (hasUnits(side) && !window.confirm(`Replace the current Army ${side} with an AI-generated army?`)) {
    return;
  }
  const button = document.getElementById(`generate-${side}`);
  button.disabled = true;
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
    button.disabled = false;
  }
}

async function optimizeArmy(side) {
  const button = document.getElementById(`optimize-${side}`);
  button.disabled = true;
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
    updateButtons();
  }
}

document.getElementById("start-battle").addEventListener("click", async () => {
  const button = document.getElementById("start-battle");
  const errorBox = document.getElementById("builder-error");
  button.disabled = true;
  errorBox.textContent = "Simulating the battle.";
  try {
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
    sessionStorage.removeItem("wh.narration");
    storageSet("wh.battle", result);
    window.location.href = "/battle";
  } catch (error) {
    errorBox.textContent = errorText(error);
  } finally {
    updateButtons();
  }
});

["A", "B"].forEach(renderShell);

Promise.all(["A", "B"].map(async (side) => {
  const faction = encodeURIComponent(sideInfo(side).faction);
  const unitData = await api(`/api/units?faction=${faction}`);
  const spellData = await api(`/api/spells?faction=${faction}`);
  units[side] = unitData.units;
  spells[side] = spellData.spells;
  fillRows(side);
  fillSpells(side);
  restore(side);
  bind(side);
  await validate(side);
})).catch((error) => {
  document.getElementById("builder-error").textContent = errorText(error);
});
