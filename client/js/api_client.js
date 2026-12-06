export class ApiClient {
  async get(path) {
    const response = await fetch(path, {
      credentials: "same-origin",
      cache: "no-store"
    });
    return this.readResponse(response);
  }

  async post(path, payload = {}) {
    const response = await fetch(path, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    return this.readResponse(response);
  }

  async readResponse(response) {
    const result = await response.json();
    if (!response.ok) {
      const error = new Error(result.error || "La requête a échoué.");
      error.status = response.status;
      throw error;
    }
    return result;
  }
}
