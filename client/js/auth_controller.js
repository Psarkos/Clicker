const byId = (id) => document.getElementById(id);

export class AuthController {
  constructor(api) {
    this.api = api;
  }

  start() {
    for (const form of [byId("login-form"), byId("register-form")]) {
      form.addEventListener("submit", (event) => this.authenticate(event, form));
    }

    this.api.get("/api/state").then(() => {
      window.location.replace("/");
    }).catch((error) => {
      if (error.status !== 401) {
        this.setStatus(error.message || "Impossible de joindre le serveur.");
      }
    });
  }

  async authenticate(event, form) {
    event.preventDefault();
    const button = form.querySelector('button[type="submit"]');
    const formData = new FormData(form);
    const endpoint = form.id === "login-form" ? "/api/login" : "/api/register";
    button.disabled = true;
    this.setStatus("");

    try {
      await this.api.post(endpoint, {
        username: formData.get("username"),
        password: formData.get("password")
      });
      form.reset();
      window.location.assign("/");
    } catch (error) {
      this.setStatus(error.message || "Impossible de joindre le serveur.");
    } finally {
      button.disabled = false;
    }
  }

  setStatus(message) {
    byId("auth-status").textContent = message;
  }
}
