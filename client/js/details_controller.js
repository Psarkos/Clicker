const byId = (id) => document.getElementById(id);

export class DetailsController {
  constructor(api, view) {
    this.api = api;
    this.view = view;
    this.refreshInFlight = false;
  }

  start() {
    byId("refresh-details").addEventListener("click", () => this.refresh());
    this.refresh();
    setInterval(() => this.refresh(), 5000);
  }

  async refresh() {
    if (this.refreshInFlight) return;
    this.refreshInFlight = true;
    try {
      const details = await this.api.get("/api/details");
      this.view.render(details);
    } catch (error) {
      if (error.status === 401) {
        window.location.replace("/login");
      } else {
        this.view.showError(error.message || "Impossible de charger les détails.");
      }
    } finally {
      this.refreshInFlight = false;
    }
  }
}
