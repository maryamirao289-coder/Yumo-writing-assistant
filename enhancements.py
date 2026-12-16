from enhance_storage import install_storage_enhancements
from enhance_ui import install_ui_enhancements


def install_enhancements(app_class) -> None:
    install_storage_enhancements()
    install_ui_enhancements(app_class)

