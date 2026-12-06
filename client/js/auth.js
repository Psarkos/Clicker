import { ApiClient } from "./api_client.js";
import { AuthController } from "./auth_controller.js";

new AuthController(new ApiClient()).start();
