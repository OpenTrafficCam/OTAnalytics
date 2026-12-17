import uvicorn
from fastapi import FastAPI
from nicegui import app as nicegui_app
from nicegui import ui

from OTAnalytics.application.logger import logger
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.native_support import (
    native_window_unavailable_reason,
)
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.page_builder import (
    LayoutComponents,
    NiceguiPageBuilder,
)
from OTAnalytics.plugin_ui.nicegui_gui.nicegui.theme.global_theme import add_fonts

FAVICON = "📊"


class NiceguiWebserver:
    def __init__(
        self,
        page_builders: list[NiceguiPageBuilder],
        layout_components: LayoutComponents,
        hostname: str,
        port: int = 5000,
        hot_reload: bool = False,
        native: bool = False,
    ) -> None:
        self._page_builders = page_builders
        self._layout_components = layout_components
        self._hostname = hostname
        self._port = port
        self._hot_reload = hot_reload
        self._native = native

    def run(self) -> None:
        if self._native:
            self._run_native()
            return
        app = FastAPI()
        self.build_pages()
        ui.run_with(app, favicon=FAVICON)
        uvicorn.run(app, host=self._hostname, port=self._port)

    def _run_native(self) -> None:
        """Open the UI in a native window on a port chosen by NiceGUI."""
        if reason := native_window_unavailable_reason():
            logger().error(reason)
            return
        self.build_pages()
        nicegui_app.native.window_args["maximized"] = True
        ui.run(native=True, reload=False, title="OTAnalytics", favicon=FAVICON)

    def build_pages(self) -> None:
        add_fonts()
        for page_builder in self._page_builders:
            page_builder.build(self._layout_components)

    def stop(self) -> None: ...
