import { ApiClient } from "./api_client.js";
import { GameController } from "./game_controller.js";
import { GameView } from "./game_view.js";

new GameController(new ApiClient(), new GameView()).start();
