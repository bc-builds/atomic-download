# Aspecto del .dmg, para dmgbuild
import os
app = defines["app"]  # noqa: F821
files, symlinks = [app], {"Aplicaciones": "/Applications"}
format, filesystem = "ULFO", "HFS+"
background = defines["fondo"]  # noqa: F821
window_rect, icon_size, text_size = ((200, 160), (720, 460)), 112, 12
icon_locations = {os.path.basename(app): (190, 290), "Aplicaciones": (530, 290)}
default_view, show_status_bar, show_toolbar, show_pathbar, show_sidebar = "icon-view", False, False, False, False
