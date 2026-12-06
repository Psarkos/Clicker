const byId = (id) => document.getElementById(id);

export class GameController {
  constructor(api, view) {
    this.api = api;
    this.view = view;
    this.state = null;
    this.username = "";
    this.actionQueue = Promise.resolve();
    this.pollInFlight = false;
    this.asteroidPollInFlight = false;
    this.configRefreshInFlight = false;
    this.configuredUnlockSignature = null;
  }

  start() {
    byId("click-star").addEventListener("click", (event) => this.clickStar(event));
    byId("asteroid-field").addEventListener("click", (event) => this.clickAsteroid(event));
    byId("installation-list").addEventListener("click", (event) => this.deployInstallation(event));
    byId("reset-game").addEventListener("click", () => this.resetGame());
    byId("logout").addEventListener("click", () => this.logout());

    this.initialize().catch((error) => {
      console.error("Démarrage du jeu impossible :", error);
      this.view.showToast(error.message || "Impossible de joindre le serveur.");
      this.view.setSaveStatus("Serveur indisponible");
    });
  }

  async initialize() {
    let config;
    try {
      config = await this.api.get("/api/config");
    } catch (error) {
      if (error.status === 401) {
        this.redirectToLogin();
        return;
      }
      throw error;
    }
    const { installations, technologies, asteroid, unlockedInstallations } = config;
    if (!Array.isArray(installations) || installations.length === 0) {
      throw new Error("Le serveur n’a fourni aucune installation.");
    }
    if (
      !Array.isArray(technologies)
      || technologies.length === 0
      || !asteroid
      || !Number.isFinite(asteroid.flightDurationSeconds)
      || asteroid.flightDurationSeconds < 5
    ) {
      throw new Error("Le serveur n’a fourni aucun catalogue de technologies valide.");
    }
    if (!Array.isArray(unlockedInstallations)) {
      throw new Error("Le serveur n’a pas fourni les déblocages de la partie.");
    }
    this.view.setInstallations(installations);
    this.view.setTechnologies(technologies);
    this.configuredUnlockSignature = JSON.stringify(unlockedInstallations);
    await this.synchronize();
    if (!this.state) return;
    if (this.configuredUnlockSignature !== this.unlockSignature(this.state)) {
      await this.refreshConfiguration();
    }
    await this.pollAsteroid();
    setInterval(() => this.pollState(), 2000);
    setInterval(() => this.pollAsteroid(), 1000);
  }

  async pollState() {
    if (!this.state || this.pollInFlight) return;
    this.pollInFlight = true;
    try {
      await this.synchronize();
    } catch (error) {
      this.view.setSaveStatus("Serveur indisponible");
      console.error("Synchronisation impossible :", error);
    } finally {
      this.pollInFlight = false;
    }
  }

  async pollAsteroid() {
    if (!this.state || this.asteroidPollInFlight) return;
    this.asteroidPollInFlight = true;
    try {
      const result = await this.api.get("/api/asteroid");
      this.view.showAsteroid(result.asteroid);
      this.view.updateAsteroidStatus(
        result.complete
          ? "Toutes les technologies ont été récupérées."
          : result.asteroid
            ? "Un fragment technologique traverse la zone !"
            : "Contrat actif : 1 crédit par unité d’énergie livrée."
      );
    } catch (error) {
      if (error.status === 401) {
        this.redirectToLogin();
        return;
      }
      console.error("Vérification des astéroïdes impossible :", error);
    } finally {
      this.asteroidPollInFlight = false;
    }
  }

  async synchronize() {
    try {
      const result = await this.api.get("/api/state");
      this.setAuthenticated(result);
    } catch (error) {
      if (error.status === 401) {
        this.redirectToLogin();
        return;
      }
      throw error;
    }
  }

  setAuthenticated(result) {
    if (this.state && result.state.revision < this.state.revision) return;
    this.username = result.username;
    this.state = result.state;
    this.view.showGame(this.username);
    this.view.render(this.state);
    if (
      this.configuredUnlockSignature !== null
      && this.configuredUnlockSignature !== this.unlockSignature(this.state)
    ) {
      this.refreshConfiguration();
    }
  }

  async refreshConfiguration() {
    if (this.configRefreshInFlight) return;
    this.configRefreshInFlight = true;
    let succeeded = false;
    try {
      const config = await this.api.get("/api/config");
      if (
        !Array.isArray(config.technologies)
        || !Array.isArray(config.unlockedInstallations)
      ) {
        throw new Error("Le serveur n’a pas fourni les détails des technologies.");
      }
      this.view.setTechnologies(config.technologies);
      this.view.renderTechnologies(this.state);
      this.configuredUnlockSignature = JSON.stringify(config.unlockedInstallations);
      succeeded = true;
    } catch (error) {
      if (error.status === 401) {
        this.redirectToLogin();
        return;
      }
      console.error("Actualisation des technologies impossible :", error);
      this.view.showToast(error.message || "Impossible d’actualiser les technologies.");
    } finally {
      this.configRefreshInFlight = false;
      if (
        succeeded
        && this.state
        && this.configuredUnlockSignature !== this.unlockSignature(this.state)
      ) {
        this.refreshConfiguration();
      }
    }
  }

  unlockSignature(state) {
    return JSON.stringify(state.unlockedInstallations);
  }

  redirectToLogin() {
    window.location.replace("/login");
  }

  enqueue(action) {
    this.actionQueue = this.actionQueue
      .then(action)
      .catch((error) => this.view.showToast(error.message || "Impossible de contacter le serveur."));
    return this.actionQueue;
  }

  clickStar(event) {
    if (!this.state) return;
    const button = byId("click-star");
    const amount = this.state.energyPerIntervention;
    const { clientX, clientY } = event;
    button.disabled = true;
    this.enqueue(async () => {
      const result = await this.api.post("/api/intervene");
      this.applyState(result.state);
      this.view.spawnFloat(clientX, clientY, amount);
    }).finally(() => {
      button.disabled = false;
    });
  }

  clickAsteroid(event) {
    const button = event.target.closest("[data-asteroid-id]");
    if (!button || !this.state || button.disabled) return;
    const asteroidId = button.dataset.asteroidId;
    button.disabled = true;
    this.enqueue(async () => {
      const result = await this.api.post("/api/technology/recover", { asteroidId });
      this.applyState(result.state);
      this.view.hideAsteroid();
      this.view.showToast(
        result.technology.detailable
          ? `Technologie récupérée : ${result.technology.name} !`
          : "Technologie récupérée ! Son protocole sera identifié quand l’installation associée sera activée."
      );
      await this.pollAsteroid();
    });
  }

  deployInstallation(event) {
    const button = event.target.closest("[data-deploy]");
    if (!button || !this.state || button.disabled) return;
    const installation = this.view.installations.find(
      (item) => item.id === button.dataset.deploy
    );
    if (!installation) return;
    this.enqueue(async () => {
      const result = await this.api.post("/api/deploy", { installationId: installation.id });
      this.applyState(result.state);
      this.view.showToast(`${installation.name} déployée dans la zone de revitalisation !`);
    });
  }

  resetGame() {
    if (!window.confirm("Lancer une nouvelle mission ? Tes crédits, installations et technologies actuels seront réinitialisés.")) return;
    this.enqueue(async () => {
      const result = await this.api.post("/api/reset");
      this.applyState(result.state);
      this.view.showToast("Nouvelle mission lancée : une étoile morte attend son équipe.");
    });
  }

  logout() {
    this.enqueue(async () => {
      await this.api.post("/api/logout");
      window.location.assign("/login");
    });
  }

  applyState(nextState) {
    if (!this.state || nextState.revision >= this.state.revision) {
      this.state = nextState;
      this.view.render(this.state);
    }
  }
}
