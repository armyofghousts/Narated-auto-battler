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
  let aiSummary = null;
  let narrationState = "pending";
  let revealed = 0;
  let paused = false;
  let finished = false;
  let playbackStarted = false;
  let timer = null;
  const log = document.getElementById("narration-log");
  const current = document.getElementById("current-round");
  const progress = document.getElementById("progress");
  const progressBar = document.getElementById("progress-bar");
  const narrationStatus = document.getElementById("narration-status");

  function delay() {
    return Number(document.getElementById("speed").value);
  }

  function clearTimer() {
    if (timer !== null) {
      clearTimeout(timer);
      timer = null;
    }
  }

  function updateNarrationStatus() {
    if (!narrationStatus) {
      return;
    }
    if (narrationState === "ai") {
      narrationStatus.textContent = "AI narration ready.";
      narrationStatus.className = "ok";
      return;
    }
    if (narrationState === "pending") {
      narrationStatus.textContent = "Generating AI battle narration...";
      narrationStatus.className = "";
      return;
    }
    narrationStatus.textContent = "AI narration unavailable.";
    narrationStatus.className = "error";
  }

  function roundNarrative(record) {
    if (narrationState === "ai" && commentary[record.round]) {
      return commentary[record.round];
    }
    if (narrationState === "pending") {
      return "Generating AI battle narration...";
    }
    return "AI narration unavailable.";
  }

  function render() {
    updateNarrationStatus();
    const shown = revealed === 0 ? 0 : rounds[revealed - 1].round;
    if (!playbackStarted && narrationState === "pending") {
      current.textContent = total === 0 ? "No rounds were fought." : "Waiting for AI battle narration...";
    } else {
      current.textContent = total === 0 ? "No rounds were fought." : `Round ${shown} of ${total}`;
    }
    const percent = total === 0 ? 100 : Math.round((revealed / total) * 100);
    progressBar.style.width = `${percent}%`;
    progress.setAttribute("aria-valuenow", String(percent));
    const record = revealed === 0 ? null : rounds[revealed - 1];
    renderStatus("status-a", "Army A", result.armyA, record);
    renderStatus("status-b", "Army B", result.armyB, record);
    log.replaceChildren();
    if (!playbackStarted && narrationState === "pending") {
      log.appendChild(line("Generating AI battle narration..."));
      return;
    }
    rounds.slice(0, revealed).forEach((item) => {
      log.appendChild(roundItem(item, roundNarrative(item), narrationState === "ai" && Boolean(commentary[item.round])));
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
    if (paused || finished || !playbackStarted) {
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

  function startPlayback() {
    if (playbackStarted) {
      return;
    }
    playbackStarted = true;
    if (rounds.length === 0) {
      render();
      finish();
      return;
    }
    revealed = 1;
    render();
    schedule();
  }

  function applyStory(story) {
    Object.keys(commentary).forEach((key) => {
      delete commentary[key];
    });
    aiAssessment = null;
    aiSummary = null;
    if (story && story.source === "ai") {
      const known = new Set(rounds.map((item) => item.round));
      (story.events || []).forEach((event) => {
        if (known.has(event.round) && event.text) {
          commentary[event.round] = event.text;
        }
      });
      const complete = rounds.length === 0 || rounds.every((item) => commentary[item.round]);
      if (complete) {
        aiAssessment = story.tacticalAssessment || null;
        aiSummary = story.summary || null;
        narrationState = "ai";
      } else {
        narrationState = "unavailable";
      }
    } else {
      narrationState = "unavailable";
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
      startPlayback();
      return;
    }
    updateNarrationStatus();
    render();
    api("/api/battle/narrate", { result })
      .then((story) => {
        storageSet("wh.narration", story);
        applyStory(story);
        startPlayback();
      })
      .catch(() => {
        narrationState = "unavailable";
        render();
        startPlayback();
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
      narrationState === "ai" && aiSummary
        ? aiSummary
        : (battleResult.deterministicSummary || "");
    const assessmentTitle = document.getElementById("tactical-assessment-title");
    const assessment = document.getElementById("assessment");
    if (narrationState === "ai" && aiAssessment) {
      assessmentTitle.textContent = "AI Tactical Assessment";
      assessment.textContent = aiAssessment;
    } else {
      assessmentTitle.textContent = "Tactical Assessment";
      assessment.textContent =
        battleResult.deterministicAssessment || "AI narration unavailable.";
    }
    document.getElementById("source-line").textContent = sourceLine();
    const host = document.getElementById("compositions");
    host.replaceChildren();
    host.appendChild(compositionCard("Army A", battleResult.armyA));
    host.appendChild(compositionCard("Army B", battleResult.armyB));
  }

  function sourceLine() {
    if (narrationState === "ai") {
      return "Narration source: AI, checked against the recorded simulation.";
    }
    if (narrationState === "pending") {
      return "Narration source: waiting for AI battle narration.";
    }
    return "Narration source: AI narration unavailable.";
  }

  document.getElementById("pause").addEventListener("click", () => {
    paused = true;
    clearTimer();
  });
  document.getElementById("resume").addEventListener("click", () => {
    if (finished || !playbackStarted) {
      return;
    }
    paused = false;
    schedule();
  });
  document.getElementById("next-round").addEventListener("click", () => {
    clearTimer();
    if (finished || !playbackStarted) {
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
  document.getElementById("skip").addEventListener("click", () => {
    if (!playbackStarted && narrationState === "pending") {
      return;
    }
    finish();
  });
  document.getElementById("speed").addEventListener("change", () => {
    if (!paused && !finished && playbackStarted) {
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

function roundItem(record, narrative, isAi) {
  const item = document.createElement("li");
  item.className = "round-entry";

  const heading = document.createElement("h3");
  heading.textContent = `Round ${record.round}`;
  item.appendChild(heading);

  const description = document.createElement("p");
  description.className = isAi ? "round-narration ai-narration" : "round-narration";
  description.textContent = narrative;
  item.appendChild(description);
  return item;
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
