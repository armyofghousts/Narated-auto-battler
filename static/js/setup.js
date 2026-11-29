const form = document.getElementById("setup-form");
const errorBox = document.getElementById("setup-error");

function fillFactions(factions) {
  for (const select of [document.getElementById("faction-a"), document.getElementById("faction-b")]) {
    select.innerHTML = "";
    factions.forEach((faction, index) => {
      const option = document.createElement("option");
      option.value = faction;
      option.textContent = faction;
      if (select.id === "faction-b" && index === 1) {
        option.selected = true;
      }
      select.appendChild(option);
    });
  }
}

function restore() {
  const saved = storageGet("wh.setup");
  if (!saved) {
    return;
  }
  document.getElementById("budget").value = saved.budget;
  document.getElementById("faction-a").value = saved.armyA.faction;
  document.getElementById("faction-b").value = saved.armyB.faction;
  document.querySelector(`input[name="modeA"][value="${saved.armyA.mode}"]`).checked = true;
  document.querySelector(`input[name="modeB"][value="${saved.armyB.mode}"]`).checked = true;
}

api("/api/factions")
  .then((data) => {
    fillFactions(data.factions);
    restore();
  })
  .catch((error) => {
    errorBox.textContent = errorText(error);
  });

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const budget = Number(document.getElementById("budget").value);
  if (!Number.isInteger(budget) || budget < 1 || budget > 1000000) {
    errorBox.textContent = "The points budget must be a whole number from 1 to 1000000.";
    return;
  }
  const setup = {
    budget,
    armyA: {
      faction: document.getElementById("faction-a").value,
      mode: document.querySelector('input[name="modeA"]:checked').value,
    },
    armyB: {
      faction: document.getElementById("faction-b").value,
      mode: document.querySelector('input[name="modeB"]:checked').value,
    },
  };
  storageSet("wh.setup", setup);
  window.location.href = "/army-builder";
});
