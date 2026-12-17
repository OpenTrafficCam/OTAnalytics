from enum import StrEnum

"""Green of the OpenTrafficCam brand, the primary color of the theme."""
OTC_GREEN = "#415841"


class ColorTheme(StrEnum):
    PRIMARY = "primary"
    SECONDARY = "secondary"
    ACCENT = "accent"
    ERROR = "error"
    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
