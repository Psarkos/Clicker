const GOALS = [
  { total: 100, name: "Contrat local" },
  { total: 500, name: "Contrat régional" },
  { total: 2000, name: "Contrat interstellaire" },
  { total: 10000, name: "Partenaire galactique" }
];

const STAR_COLORS = [
  { image: "/client/assets/star-stage-0.svg", glow: "156, 163, 175" },
  { image: "/client/assets/star-stage-1.svg", glow: "59, 130, 246" },
  { image: "/client/assets/star-stage-2.svg", glow: "239, 68, 68" },
  { image: "/client/assets/star-stage-3.svg", glow: "249, 115, 22" },
  { image: "/client/assets/star-stage-4.svg", glow: "234, 179, 8" }
];

const byId = (id) => document.getElementById(id);

export class GameView {
  constructor() {
    this.installations = [];
    this.technologies = [];
    this.lastOwned = "";
    this.toastTimer = null;
    this.asteroidId = null;
  }

  setInstallations(installations) {
    this.installations = installations;
  }

  setTechnologies(technologies) {
    this.technologies = technologies;
  }

  showGame(username) {
    byId("account-name").textContent = username;
    byId("account-bar").hidden = false;
    byId("game-content").hidden = false;
    byId("save-status").textContent = "Mission synchronisée";
  }

  setSaveStatus(message) {
    byId("save-status").textContent = message;
  }

  showToast(message) {
    const toast = byId("toast");
    toast.textContent = message;
    toast.classList.add("visible");
    clearTimeout(this.toastTimer);
    this.toastTimer = setTimeout(() => toast.classList.remove("visible"), 2500);
  }

  render(state) {
    byId("credits").textContent = this.compact(state.credits);
    byId("energy-per-second").textContent = this.compact(state.energyPerSecond);
    byId("energy-supplied").textContent = this.compact(state.totalEnergySupplied);
    byId("energy-per-intervention").textContent = this.compact(state.energyPerIntervention);

    const count = Object.values(state.installations).reduce((sum, amount) => sum + amount, 0);
    byId("installation-count").textContent = `${count} installation${count === 1 ? "" : "s"}`;

    const ownedSignature = JSON.stringify(state.installations);
    if (ownedSignature !== this.lastOwned) {
      this.renderInstallations(state);
      this.lastOwned = ownedSignature;
    }
    this.updateInstallationButtons(state);
    this.renderTechnologies(state);
    this.updateGoal(state.totalEnergySupplied);
  }

  renderTechnologies(state) {
    const discovered = new Set(state.technologies);
    byId("technology-count").textContent = `${discovered.size} / ${this.technologies.length} récupérées`;
    byId("technologies-list").replaceChildren(...this.technologies.map((technology) => {
      const found = discovered.has(technology.id);
      const detailable = technology.detailable;
      const card = document.createElement("article");
      card.className = `technology-card${found ? "" : " locked"}${detailable ? "" : " unknown"}`;

      const image = document.createElement("img");
      image.className = "technology-image";
      image.src = detailable
        ? technology.image
        : "/client/assets/technologies/classified-technology.svg";
      image.alt = "";
      image.setAttribute("aria-hidden", "true");

      const details = document.createElement("div");
      const name = document.createElement("div");
      name.className = "technology-name";
      name.textContent = detailable ? technology.name : "Technologie inconnue";
      const description = document.createElement("div");
      description.className = "technology-description";
      description.textContent = detailable
        ? technology.description
        : "Son protocole sera identifié quand l’installation associée sera activée.";
      details.append(name, description);
      card.append(image, details);
      return card;
    }));
  }

  showAsteroid(asteroid) {
    if (!asteroid) {
      this.hideAsteroid();
      return;
    }
    if (this.asteroidId === asteroid.id) return;

    const duration = asteroid.expiresAt - asteroid.startedAt;
    const elapsed = Math.max(0, Date.now() / 1000 - asteroid.startedAt);
    if (elapsed >= duration) {
      this.hideAsteroid();
      return;
    }

    this.hideAsteroid();
    this.asteroidId = asteroid.id;
    const button = document.createElement("button");
    button.className = "asteroid-button";
    button.type = "button";
    button.dataset.asteroidId = asteroid.id;
    button.setAttribute("aria-label", "Fragment technologique : cliquer pour le récupérer");
    const image = document.createElement("img");
    image.src = "/client/assets/asteroid-fragment.svg";
    image.alt = "";
    image.setAttribute("aria-hidden", "true");
    button.append(image);
    const randomPosition = () => `${10 + Math.random() * 80}%`;
    const outside = 56;
    const across = `calc(100% + ${outside}px)`;
    const paths = [
      { startX: `-${outside}px`, startY: randomPosition(), endX: across, endY: randomPosition() },
      { startX: across, startY: randomPosition(), endX: `-${outside}px`, endY: randomPosition() },
      { startX: randomPosition(), startY: `-${outside}px`, endX: randomPosition(), endY: across },
      { startX: randomPosition(), startY: across, endX: randomPosition(), endY: `-${outside}px` }
    ];
    const path = paths[Math.floor(Math.random() * paths.length)];
    button.style.setProperty("--asteroid-start-x", path.startX);
    button.style.setProperty("--asteroid-start-y", path.startY);
    button.style.setProperty("--asteroid-end-x", path.endX);
    button.style.setProperty("--asteroid-end-y", path.endY);
    button.style.setProperty("--asteroid-duration", `${duration}s`);
    button.style.setProperty("--asteroid-delay", `-${elapsed}s`);
    button.addEventListener("animationend", () => {
      if (this.asteroidId === asteroid.id) this.hideAsteroid();
    }, { once: true });
    byId("asteroid-field").append(button);
    this.updateAsteroidStatus("Un fragment technologique traverse la zone !");
  }

  hideAsteroid() {
    byId("asteroid-field").querySelector(".asteroid-button")?.remove();
    this.asteroidId = null;
  }

  updateAsteroidStatus(message) {
    byId("garden-foot").textContent = message;
  }

  renderInstallations(state) {
    const visibleInstallations = [];
    for (const installation of this.installations) {
      visibleInstallations.push(installation);
      if (!state.unlockedInstallations.includes(installation.id)) break;
    }

    const list = byId("installation-list");
    list.classList.toggle("scrollable", visibleInstallations.length > 6);
    list.replaceChildren(...visibleInstallations.map((installation) => {
      const unlocked = state.unlockedInstallations.includes(installation.id);
      const previousIndex = this.installations.indexOf(installation) - 1;
      const previous = this.installations[previousIndex];
      const required = installation.unlockAfterPrevious ?? 10;
      const previousOwned = previous ? state.installations[previous.id] || 0 : 0;
      const article = document.createElement("article");
      article.className = `installation${unlocked ? "" : " locked"}`;

      const image = document.createElement("img");
      image.className = "installation-image";
      image.src = installation.image;
      image.alt = "";
      image.setAttribute("aria-hidden", "true");

      const details = document.createElement("div");
      const title = document.createElement("div");
      title.className = "installation-name";
      title.append(document.createTextNode(`${installation.name} `));
      const owned = document.createElement("span");
      owned.className = "owned-count";
      owned.textContent = `×${state.installations[installation.id] || 0}`;
      title.append(owned);

      const description = document.createElement("div");
      description.className = "installation-detail";
      description.textContent = installation.detail;
      details.append(title, description);
      if (!unlocked) {
        const progress = document.createElement("div");
        progress.className = "installation-unlock";
        progress.textContent = `${previousOwned}/${required} ${previous.name}`;
        details.append(progress);
      }

      const button = document.createElement("button");
      button.className = "buy-button";
      button.type = "button";
      button.dataset.deploy = installation.id;
      button.disabled = !unlocked;
      button.setAttribute(
        "aria-label",
        unlocked
          ? `Déployer ${installation.name} pour ${this.compact(this.cost(installation, state))} crédits`
          : `Verrouillé. Déployez ${required} ${previous.name} pour débloquer ${installation.name}.`
      );
      const price = document.createElement("span");
      price.className = "price";
      price.textContent = unlocked
        ? `Cr ${this.compact(this.cost(installation, state))}`
        : `${previousOwned}/${required}`;
      const label = document.createElement("span");
      label.className = "buy-label";
      label.textContent = unlocked ? "Déployer" : "Verrouillé";
      button.append(price, label);
      article.append(image, details, button);
      return article;
    }));
  }

  updateInstallationButtons(state) {
    for (const installation of this.installations) {
      const button = byId("installation-list").querySelector(
        `[data-deploy="${installation.id}"]`
      );
      if (button) {
        button.disabled = !state.unlockedInstallations.includes(installation.id)
          || state.credits < this.cost(installation, state);
      }
    }
  }

  updateGoal(totalEnergySupplied) {
    const progressionLevel = GOALS.filter(
      (goal) => totalEnergySupplied >= goal.total
    ).length;
    this.updateStarSparkle(progressionLevel);

    const nextGoal = GOALS.find((goal) => totalEnergySupplied < goal.total);
    if (!nextGoal) {
      byId("next-goal").textContent = "Contrats galactiques";
      byId("goal-name").textContent = "AstreVive, partenaire de toute la galaxie";
      byId("goal-progress").textContent = "100%";
      byId("progress-fill").style.width = "100%";
      return;
    }

    const goalIndex = GOALS.indexOf(nextGoal);
    const previousTotal = GOALS[goalIndex - 1]?.total || 0;
    const progress = Math.min(
      100,
      ((totalEnergySupplied - previousTotal) / (nextGoal.total - previousTotal)) * 100
    );
    byId("next-goal").textContent = `${this.compact(nextGoal.total)} Cr`;
    byId("goal-name").textContent = nextGoal.name;
    byId("goal-progress").textContent = `${Math.floor(progress)}%`;
    byId("progress-fill").style.width = `${progress}%`;
  }

  updateStarSparkle(level) {
    const boundedLevel = Math.min(STAR_COLORS.length - 1, Math.max(0, level));
    const intensity = boundedLevel / (STAR_COLORS.length - 1);
    const colors = STAR_COLORS[boundedLevel];
    const star = byId("click-star");
    byId("star-image").src = colors.image;
    star.style.setProperty("--star-glow-color", colors.glow);
    star.style.setProperty("--star-glow", `${10 + intensity * 26}px`);
    star.style.setProperty("--star-glow-alpha", `${0.18 + intensity * 0.18}`);
    star.style.setProperty("--star-scale", `${1 + intensity * 0.15}`);
    star.style.setProperty("--star-brightness", `${0.72 + intensity * 0.25}`);
  }

  cost(installation, state) {
    return Math.floor(
      installation.baseCreditCost * 1.17 ** (state.installations[installation.id] || 0)
    );
  }

  compact(value) {
    if (value < 1000) return Math.floor(value).toLocaleString("fr-FR");
    const units = ["k", "M", "B", "T"];
    let scaled = value;
    let unit = -1;
    while (scaled >= 1000 && unit < units.length - 1) {
      scaled /= 1000;
      unit += 1;
    }
    return `${scaled.toLocaleString("fr-FR", {
      maximumFractionDigits: scaled < 10 ? 1 : 0
    })}${units[unit]}`;
  }

  spawnFloat(x, y, amount) {
    const float = document.createElement("span");
    const bounds = byId("star-wrap").getBoundingClientRect();
    float.className = "float-text";
    float.textContent = `+${this.compact(amount)} U`;
    float.style.left = `${x ? x - bounds.left : bounds.width / 2}px`;
    float.style.top = `${y ? y - bounds.top : bounds.height / 2}px`;
    byId("star-wrap").append(float);
    setTimeout(() => float.remove(), 800);
  }
}
