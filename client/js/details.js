import { ApiClient } from "./api_client.js";
import { DetailsController } from "./details_controller.js";
import { DetailsView } from "./details_view.js";

new DetailsController(new ApiClient(), new DetailsView()).start();
