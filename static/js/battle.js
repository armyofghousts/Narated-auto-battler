const battle = storageGet("wh.battle");
const missing = document.getElementById("missing");
const playback = document.getElementById("playback");
const finalResults = document.getElementById("final-results");

if (!battle || !Array.isArray(battle.roundRecords)) {
  missing.hidden = false;
  playback.hidden = true;
} else {
  play(battle);
}

function play(result) {
  const rounds = result.roundRecords;
  const total = Number(result.rounds) || 0;
  const commentary = {};
  let aiAssessment = null;
  let narrationState = "pending";
  let revealed = 0;
  let paused = false;
  let finished = false;
  let timer = null;
  const log = document.getElementById("narration-log");
  const current = document.getElementById("current-round");
  const progress = document.getElementById("progress");
  const progressBar = document.getElementById("progress-bar");

  function delay() {
    return Number(document.getElementById("speed").value);
  }

  function clearTimer() {
    if (timer !== null) {
      clearTimeout(timer);
      timer = null;
    }
  }

  function render() {
    const shown = revealed === 0 ? 0 : rounds[revealed - 1].round;
    current.textContent = total === 0 ? "No rounds were fought." : `Round ${shown} of ${total}`;
    const percent = total === 0 ? 100 : Math.round((revealed / total) * 100);
    progressBar.style.width = `${percent}%`;
    progress.setAttribute("aria-valuenow", String(percent));
    const record = revealed === 0 ? null : rounds[revealed - 1];
    renderStatus("status-a", "Army A", result.armyA, record);
    renderStatus("status-b", "Army B", result.armyB, record);
    log.replaceChildren();
    const start = (result.events || []).find((event) => event.type === "battle_started");
    if (start) {
      log.appendChild(line(start.message));
    }
    rounds.slice(0, revealed).forEach((item) => {
      log.appendChild(roundItem(item, commentary[item.round]));
    });
  }

  function finish() {
    if (finished) {
      return;
    }
    finished = true;
    clearTimer();
    revealed = rounds.length;
    render();
    showResults(result);
  }

  function schedule() {
    clearTimer();
    if (paused || finished) {
      return;
    }
    timer = setTimeout(() => {
      if (revealed >= rounds.length) {
        finish();
        return;
      }
      revealed += 1;
      render();
      schedule();
    }, delay());
  }

  function applyStory(story) {
    if (story && story.source === "ai") {
      const known = new Set(rounds.map((item) => item.round));
      (story.events || []).forEach((event) => {
        if (known.has(event.round) && event.text) {
          commentary[event.round] = event.text;
        }
      });
      aiAssessment = story.tacticalAssessment || null;
      narrationState = "ai";
    } else {
      narrationState = "deterministic";
    }
    render();
    if (finished) {
      showResults(result);
    }
  }

  function loadNarration() {
    const saved = storageGet("wh.narration");
    if (saved) {
      applyStory(saved);
      return;
    }
    api("/api/battle/narrate", { result })
      .then((story) => {
        storageSet("wh.narration", story);
        applyStory(story);
      })
      .catch(() => {
        narrationState = "deterministic";
        if (finished) {
          showResults(result);
        }
      });
  }

  function showResults(battleResult) {
    finalResults.hidden = false;
    const classification = battleResult.victoryClassification
      ? ` — ${battleResult.victoryClassification}`
      : "";
    document.getElementById("winner-line").textContent =
      `${battleResult.winner}${classification}. Rounds: ${battleResult.rounds}.`;
    document.getElementById("summary-line").textContent =
      battleResult.deterministicSummary || "";
    document.getElementById("assessment").textContent =
      narrationState === "ai" && aiAssessment
        ? aiAssessment
        : (battleResult.deterministicAssessment || "");
    document.getElementById("source-line").textContent = sourceLine();
    const host = document.getElementById("compositions");
    host.replaceChildren();
    host.appendChild(compositionCard("Army A", battleResult.armyA));
    host.appendChild(compositionCard("Army B", battleResult.armyB));
  }

  function sourceLine() {
    if (narrationState === "ai") {
      return "Tactical assessment: AI, checked against the recorded simulation.";
    }
    if (narrationState === "pending") {
      return "Tactical assessment: deterministic record. AI narration is still being generated.";
    }
    return "Tactical assessment: deterministic record.";
  }

  document.getElementById("pause").addEventListener("click", () => {
    paused = true;
    clearTimer();
  });
  document.getElementById("resume").addEventListener("click", () => {
    if (finished) {
      return;
    }
    paused = false;
    schedule();
  });
  document.getElementById("next-round").addEventListener("click", () => {
    clearTimer();
    if (finished) {
      return;
    }
    if (revealed >= rounds.length) {
      finish();
      return;
    }
    revealed += 1;
    render();
    if (!paused) {
      schedule();
    }
  });
  document.getElementById("skip").addEventListener("click", finish);
  document.getElementById("speed").addEventListener("change", () => {
    if (!paused && !finished) {
      schedule();
    }
  });
  document.getElementById("new-battle").addEventListener("click", () => {
    ["wh.setup", "wh.armyA", "wh.armyB", "wh.battle", "wh.narration"].forEach((key) => {
      sessionStorage.removeItem(key);
    });
    window.location.href = "/";
  });

  loadNarration();
  if (rounds.length === 0) {
    render();
    finish();
    return;
  }
  revealed = 1;
  render();
  schedule();
}

function renderStatus(elementId, armyName, army, record) {
  const host = document.getElementById(elementId);
  host.replaceChildren();
  const heading = document.createElement("h2");
  heading.textContent = `${armyName}: ${army.faction}`;
  host.appendChild(heading);
  if (!record) {
    host.appendChild(line("Waiting for the first round."));
    return;
  }
  const side = record.units.filter((unit) => unit.army === armyName);
  const soldiers = armyName === "Army A" ? record.soldiersA : record.soldiersB;
  const health = armyName === "Army A" ? record.remainingHealthA : record.remainingHealthB;
  const starting = armyName === "Army A" ? record.startingHealthA : record.startingHealthB;
  const dealt = armyName === "Army A" ? record.damageDealtByA : record.damageDealtByB;
  const received = armyName === "Army A" ? record.damageReceivedByA : record.damageReceivedByB;
  const casualties = side.reduce((sum, unit) => sum + Number(unit.casualties), 0);
  host.appendChild(line(`Remaining soldiers: ${soldiers}`));
  host.appendChild(line(`Remaining health: ${health}`));
  const bar = document.createElement("div");
  bar.className = "health-bar";
  const fill = document.createElement("span");
  const scale = Number(starting) > 0 ? Math.min(100, (Number(health) / Number(starting)) * 100) : 0;
  fill.style.width = `${scale}%`;
  bar.appendChild(fill);
  host.appendChild(bar);
  host.appendChild(line(`Damage dealt ${dealt}. Damage received ${received}. Casualties ${casualties}.`));
  side.forEach((unit) => {
    host.appendChild(line(`${unit.name}: ${unit.survivingCount} surviving`));
  });
}

function roundItem(record, note) {
  const item = document.createElement("li");
  item.appendChild(line(`Round ${record.round}`));
  item.appendChild(line(
    `Army A dealt ${record.damageDealtByA} and received ${record.damageReceivedByA}. ` +
    `Army B dealt ${record.damageDealtByB} and received ${record.damageReceivedByB}.`
  ));
  item.appendChild(line(
    `Soldiers remaining: Army A ${record.soldiersA}, Army B ${record.soldiersB}. ` +
    `Health remaining: Army A ${record.remainingHealthA}, Army B ${record.remainingHealthB}.`
  ));
  record.units.forEach((unit) => {
    item.appendChild(line(
      `${unit.army} ${unit.name}: ${unit.survivingCount} surviving, ${casualtyLabel(unit.casualties)}.`
    ));
  });
  if (record.activeSpells.length) {
    item.appendChild(line(`Active spells: ${record.activeSpells.join(", ")}.`));
  }
  (record.specialAbilities || []).forEach((text) => item.appendChild(line(text)));
  (record.destroyedGroups || []).forEach((text) => item.appendChild(line(text)));
  (record.lineChanges || []).forEach((text) => item.appendChild(line(text)));
  if (note) {
    item.appendChild(line(note));
  }
  return item;
}

function casualtyLabel(count) {
  const losses = Number(count);
  return `${losses} ${losses === 1 ? "casualty" : "casualties"}`;
}

function line(text) {
  const paragraph = document.createElement("p");
  paragraph.textContent = text;
  return paragraph;
}

function compositionCard(title, army) {
  const section = document.createElement("section");
  section.className = "result-card";
  const heading = document.createElement("h2");
  heading.textContent = `${title}: ${army.faction}`;
  section.appendChild(heading);
  const points = document.createElement("p");
  points.textContent =
    `Initial points ${army.initialPoints}. Surviving original points ${army.survivingOriginalPoints} (${army.survivingValuePercentage}%).`;
  section.appendChild(points);
  const table = document.createElement("table");
  const head = document.createElement("thead");
  head.innerHTML = "<tr><th>Unit</th><th>Initial</th><th>Surviving</th><th>Casualties</th><th>Summoned</th></tr>";
  table.appendChild(head);
  const body = document.createElement("tbody");
  army.units.forEach((unit) => {
    const row = document.createElement("tr");
    [unit.name, unit.initialCount, unit.survivingCount, unit.casualties, unit.summonedCount].forEach((value) => {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.appendChild(cell);
    });
    body.appendChild(row);
  });
  table.appendChild(body);
  section.appendChild(table);
  return section;
}
