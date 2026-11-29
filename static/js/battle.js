const PLAYBACK_INTERVAL_MS = 8000;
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

function formatStat(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return String(value ?? "");
  }
  return number.toFixed(2).replace(/\.00$/, "").replace(/(\.\d)0$/, "$1");
}

function storedStory() {
  const saved = storageGet("wh.narration");
  const token = storageGet("wh.battleToken");
  if (!saved || !token || saved.battleToken !== token || !saved.story) {
    return null;
  }
  return saved.story;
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
  let narrationController = null;
  const log = document.getElementById("narration-log");
  const current = document.getElementById("current-round");
  const progress = document.getElementById("progress");
  const progressBar = document.getElementById("progress-bar");
  const narrationStatus = document.getElementById("narration-status");
  const narrationBanner = document.getElementById("narration-banner");
  const narrationHint = document.getElementById("narration-hint");

  if (!storageGet("wh.battleToken")) {
    storageSet("wh.battleToken", `local-${Date.now().toString(36)}`);
  }
  const battleToken = storageGet("wh.battleToken");

  function delay() {
    return PLAYBACK_INTERVAL_MS;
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
      narrationBanner.classList.remove("is-loading");
      narrationHint.hidden = true;
      return;
    }
    if (narrationState === "pending") {
      narrationStatus.textContent = "Generating AI battle narration...";
      narrationStatus.className = "";
      narrationBanner.classList.add("is-loading");
      narrationHint.hidden = false;
      return;
    }
    narrationStatus.textContent = "AI narration unavailable.";
    narrationStatus.className = "error";
    narrationBanner.classList.remove("is-loading");
    narrationHint.hidden = true;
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

  function visibleRecord() {
    if (finished && rounds.length > 0) {
      return rounds[rounds.length - 1];
    }
    if (revealed === 0) {
      return null;
    }
    return rounds[revealed - 1];
  }

  function render() {
    updateNarrationStatus();
    if (finished) {
      current.textContent = total === 0 ? "No rounds were fought." : `Round ${total} of ${total}`;
    } else if (!playbackStarted && narrationState === "pending") {
      current.textContent = total === 0 ? "No rounds were fought." : "Waiting for AI battle narration...";
    } else {
      const shown = revealed === 0 ? 0 : rounds[revealed - 1].round;
      current.textContent = total === 0 ? "No rounds were fought." : `Round ${shown} of ${total}`;
    }
    const percent = finished || total === 0 ? 100 : Math.round((revealed / total) * 100);
    progressBar.style.width = `${percent}%`;
    progress.setAttribute("aria-valuenow", String(percent));
    const record = visibleRecord();
    renderStatus("status-a", "Army A", result.armyA, record);
    renderStatus("status-b", "Army B", result.armyB, record);
    log.replaceChildren();
    if (revealed === 0 && narrationState === "pending") {
      log.appendChild(line("Generating AI battle narration..."));
      return;
    }
    rounds.slice(0, revealed).forEach((item) => {
      log.appendChild(roundItem(item, roundNarrative(item), narrationState === "ai" && Boolean(commentary[item.round])));
    });
  }

  function finish(scroll) {
    if (!finished) {
      finished = true;
      paused = true;
      clearTimer();
      if (narrationState !== "pending") {
        revealed = rounds.length;
      }
      render();
      showResults(result);
    }
    if (scroll) {
      finalResults.scrollIntoView({ behavior: "smooth", block: "start" });
    }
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
    if (playbackStarted || finished) {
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
    if (finished && narrationState === "ai") {
      revealed = rounds.length;
    }
    render();
    if (finished) {
      showResults(result);
    }
  }

  function loadNarration() {
    const saved = storedStory();
    if (saved) {
      applyStory(saved);
      startPlayback();
      return;
    }
    updateNarrationStatus();
    render();
    narrationController = new AbortController();
    api("/api/battle/narrate", { result }, { signal: narrationController.signal })
      .then((story) => {
        if (storageGet("wh.battleToken") !== battleToken) {
          return;
        }
        storageSet("wh.narration", { battleToken, story });
        applyStory(story);
        if (!finished) {
          startPlayback();
        }
      })
      .catch((error) => {
        if (error && error.name === "AbortError") {
          return;
        }
        if (storageGet("wh.battleToken") !== battleToken) {
          return;
        }
        narrationState = "unavailable";
        render();
        if (finished) {
          showResults(result);
        } else {
          startPlayback();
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
    const assessmentBlock = document.getElementById("tactical-assessment-block");
    assessmentTitle.textContent = "AI Tactical Assessment";
    if (narrationState === "ai" && aiAssessment) {
      assessmentBlock.classList.remove("is-loading");
      assessment.textContent = aiAssessment;
    } else if (narrationState === "pending") {
      assessmentBlock.classList.add("is-loading");
      assessment.textContent = "Generating AI tactical assessment...";
    } else {
      assessmentBlock.classList.remove("is-loading");
      assessment.textContent = "AI narration unavailable.";
    }
    document.getElementById("source-line").textContent = sourceLine();
    const host = document.getElementById("compositions");
    host.replaceChildren();
    host.appendChild(compositionCard("Army A", battleResult.armyA));
    host.appendChild(compositionCard("Army B", battleResult.armyB));
  }

  function sourceLine() {
    if (narrationState === "ai") {
      return "Narration source: AI.";
    }
    if (narrationState === "pending") {
      return "Narration source: waiting for AI battle narration.";
    }
    return "Narration source: AI narration unavailable.";
  }

  function stopNarrationRequest() {
    if (narrationController) {
      narrationController.abort();
    }
  }

  document.querySelectorAll("a.return-builder").forEach((link) => {
    link.addEventListener("click", stopNarrationRequest);
  });
  window.addEventListener("pagehide", stopNarrationRequest);

  document.getElementById("pause").addEventListener("click", () => {
    if (!playbackStarted || finished) {
      return;
    }
    paused = true;
    clearTimer();
    document.getElementById("pause").classList.add("is-active");
    document.getElementById("resume").classList.remove("is-active");
  });
  document.getElementById("resume").addEventListener("click", () => {
    if (finished || !playbackStarted) {
      return;
    }
    paused = false;
    document.getElementById("pause").classList.remove("is-active");
    document.getElementById("resume").classList.add("is-active");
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
    finish(true);
  });
  document.getElementById("new-battle").addEventListener("click", () => {
    stopNarrationRequest();
    ["wh.setup", "wh.armyA", "wh.armyB", "wh.battle", "wh.narration", "wh.battleToken"].forEach((key) => {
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
  host.appendChild(line(`Remaining soldiers: ${formatStat(soldiers)}`));
  host.appendChild(line(`Remaining health: ${formatStat(health)}`));
  const bar = document.createElement("div");
  bar.className = "health-bar";
  const fill = document.createElement("span");
  const scale = Number(starting) > 0 ? Math.min(100, (Number(health) / Number(starting)) * 100) : 0;
  fill.style.width = `${scale}%`;
  bar.appendChild(fill);
  host.appendChild(bar);
  host.appendChild(line(`Damage dealt ${formatStat(dealt)}. Damage received ${formatStat(received)}. Casualties ${formatStat(casualties)}.`));
  side.forEach((unit) => {
    host.appendChild(line(`${unit.name}: ${formatStat(unit.survivingCount)} surviving`));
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
    `Initial points ${formatStat(army.initialPoints)}. Surviving original points ${formatStat(army.survivingOriginalPoints)} (${formatStat(army.survivingValuePercentage)}%).`;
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
      cell.textContent = formatStat(value);
      row.appendChild(cell);
    });
    body.appendChild(row);
  });
  table.appendChild(body);
  section.appendChild(table);
  return section;
}
