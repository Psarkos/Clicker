from http.server import ThreadingHTTPServer

from backend.services.clicker_application import ClickerApplication
from backend.web.handler import ClickerHandler


class ClickerHTTPServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], application: ClickerApplication):
        self.application = application
        super().__init__(address, ClickerHandler)
