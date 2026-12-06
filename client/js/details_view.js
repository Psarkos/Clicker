const byId = (id) => document.getElementById(id);

export class DetailsView {
  render(details) {
    const state = details.state;
    const deployedInstallationCount = Object.values(state.installations)
      .reduce((sum, count) => sum + count, 0);
    const deployedInstallationTypes =
      details.installations.filter((installation) => installation.deployedCount > 0).length;
    byId("details-player").textContent = details.username;
    byId("details-credits").textContent = this.format(state.credits);
    byId("details-energy-per-second").textContent =
      `${this.format(state.energyPerSecond)} U / sec`;
    byId("details-energy-per-intervention").textContent =
      `${this.format(state.energyPerIntervention)} U / intervention`;
    byId("details-deployed-installations").textContent = this.format(deployedInstallationCount);
    byId("details-owned-technologies").textContent =
      `${state.technologies.length} / ${details.technologies.length}`;
    byId("installation-count").textContent =
      `${deployedInstallationTypes} / ${details.installations.length} installations déployées`;
    byId("technology-count").textContent =
      `${state.technologies.length} / ${details.technologies.length} récupérées`;
    byId("installation-details").replaceChildren(
      ...details.installations.map((installation, index) =>
        this.installationCard(installation, details.installations[index - 1])
      )
    );
    byId("technology-details").replaceChildren(
      ...details.technologies.map((technology) => this.technologyCard(technology))
    );
    this.showStatus("Rapport actualisé avec les données de ta mission.");
  }

  showError(message) {
    this.showStatus(message);
  }

  installationCard(installation, previousInstallation) {
    const card = document.createElement("article");
    card.className = "detail-card";
    card.append(this.image(installation.image));

    const content = document.createElement("div");
    content.className = "detail-card-content";
    const heading = document.createElement("div");
    heading.className = "detail-card-heading";
    heading.append(this.text("div", installation.name, "detail-card-name"));
    const status = !installation.discovered
      ? "Non découverte"
      : installation.unlocked
        ? "Débloquée"
        : "Verrouillée";
    heading.append(this.badge(status, installation.unlocked));

    content.append(heading);
    content.append(this.text("p", installation.detail, "detail-card-description"));

    const metrics = document.createElement("div");
    metrics.className = "detail-metrics";
    metrics.append(
      this.metric(
        "Énergie fournie",
        `${this.format(installation.energyPerSecondContribution)} U / sec`
      ),
      this.metric(
        "Énergie par intervention",
        `${this.format(installation.energyPerInterventionContribution)} U / clic`
      )
    );
    content.append(metrics);

    const foot = document.createElement("div");
    foot.className = "detail-card-foot";
    foot.append(
      this.text("span", `Déployées : ${this.format(installation.deployedCount)}`),
      this.text("span", `Prochain coût : ${this.format(installation.nextCreditCost)} Cr`)
    );
    if (!installation.unlocked && previousInstallation) {
      foot.append(this.text(
        "span",
        `Déblocage : ${installation.unlockAfterPrevious} × ${previousInstallation.name}`
      ));
    }
    content.append(foot);
    card.append(content);
    return card;
  }

  technologyCard(technology) {
    const card = document.createElement("article");
    card.className = "detail-card";
    card.append(this.image(
      technology.detailable
        ? technology.image
        : "/client/assets/technologies/classified-technology.svg"
    ));

    const content = document.createElement("div");
    content.className = "detail-card-content";
    const heading = document.createElement("div");
    heading.className = "detail-card-heading";
    heading.append(this.text(
      "div",
      technology.detailable ? technology.name : "Technologie inconnue",
      "detail-card-name"
    ));
    const badge = !technology.detailable
      ? technology.discovered ? "Récupérée · protocole inconnu" : "Protocole classifié"
      : technology.discovered ? "Récupérée" : "À récupérer";
    heading.append(this.badge(badge, technology.discovered && technology.detailable));
    content.append(heading);
    content.append(this.text(
      "p",
      technology.detailable
        ? technology.description
        : "Le protocole sera identifié quand l’installation associée sera activée.",
      "detail-card-description"
    ));

    if (technology.detailable) {
      const metrics = document.createElement("div");
      metrics.className = "detail-metrics";
      metrics.append(
        this.metric(
          "Bonus d’énergie",
          `+${this.format(technology.energyPerSecondBonus)} U / sec`
        ),
        this.metric(
          "Bonus par intervention",
          `+${this.format(technology.energyPerInterventionBonus)} U / clic`
        )
      );
      content.append(metrics);
      content.append(this.text(
        "div",
        technology.discovered
          ? "Bonus appliqué à ta progression actuelle."
          : "Bonus inactif avant sa découverte.",
        "detail-card-foot"
      ));
    }
    card.append(content);
    return card;
  }

  image(source) {
    const image = document.createElement("img");
    image.className = "detail-card-image";
    image.src = source;
    image.alt = "";
    image.setAttribute("aria-hidden", "true");
    return image;
  }

  badge(label, active) {
    return this.text("span", label, `detail-badge${active ? " active" : ""}`);
  }

  metric(label, value) {
    const metric = document.createElement("div");
    metric.className = "detail-metric";
    metric.append(this.text("span", label), this.text("strong", value));
    return metric;
  }

  text(tagName, value, className = "") {
    const element = document.createElement(tagName);
    element.textContent = value;
    if (className) element.className = className;
    return element;
  }

  format(value) {
    return Number(value).toLocaleString("fr-FR", { maximumFractionDigits: 2 });
  }

  showStatus(message) {
    byId("details-status").textContent = message;
  }
}
