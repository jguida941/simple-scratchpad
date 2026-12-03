"""Tokenized visual system for the optional Simple Scratchpad desktop app.

This is the sole desktop color-literal and stylesheet owner.  Widgets expose
named object roles and dynamic state; they do not carry private palettes.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6 import QtGui, QtWidgets


GRID = 8
HALF_GRID = 4
ALLOWED_SPACING = (0, 4, 8, 16, 24, 32, 40, 48)
WINDOW_MIN_WIDTH = 1040
WINDOW_MIN_HEIGHT = 680
WINDOW_DEFAULT_WIDTH = 1440
WINDOW_DEFAULT_HEIGHT = 900
LIBRARY_WIDTH = 320
INSPECTOR_WIDTH = 264
EDITOR_MIN_WIDTH = 560
EDITOR_MIN_HEIGHT = 400
NAVIGATION_ROW_HEIGHT = 40
CONTROL_HEIGHT = 36
TOOLBAR_HEIGHT = 40
ACTION_CONTROL_HEIGHT = 28
TOOLBAR_CONTROL_HEIGHT = ACTION_CONTROL_HEIGHT
LAYOUT_STATE_VERSION = 3


_NATIVE_PALETTE: QtGui.QPalette | None = None


@dataclass(frozen=True)
class DesktopTheme:
    """Named UI roles used by the full native widget tree."""

    name: str
    is_dark: bool
    background: str
    surface: str
    surface_raised: str
    editor: str
    border: str
    border_strong: str
    text: str
    text_secondary: str
    text_muted: str
    text_inverse: str
    accent: str
    accent_hover: str
    accent_active: str
    success: str
    warning: str
    danger: str
    list_hover: str
    list_selected: str
    selection_text: str
    focus: str
    code_surface: str
    radius_control: int = 6
    radius_panel: int = 10


PAPER = DesktopTheme(
    name="paper",
    is_dark=False,
    background="#f6f8fa",
    surface="#ffffff",
    surface_raised="#eef1f5",
    editor="#ffffff",
    border="#d0d7de",
    border_strong="#afb8c1",
    text="#1f2328",
    text_secondary="#57606a",
    text_muted="#6e7781",
    text_inverse="#ffffff",
    accent="#0969da",
    accent_hover="#218bff",
    accent_active="#0550ae",
    success="#1a7f37",
    warning="#9a6700",
    danger="#cf222e",
    list_hover="#eef1f5",
    list_selected="#ddeafb",
    selection_text="#1f2328",
    focus="#0969da",
    code_surface="#f6f8fa",
)

MIDNIGHT = DesktopTheme(
    name="midnight",
    is_dark=True,
    background="#0d1117",
    surface="#161b22",
    surface_raised="#1c2330",
    editor="#161b22",
    border="#2d3648",
    border_strong="#3d4a63",
    text="#e6edf3",
    text_secondary="#9aa7b8",
    text_muted="#7d899b",
    text_inverse="#0d1117",
    accent="#4a9eff",
    accent_hover="#6bb1ff",
    accent_active="#2d7dd8",
    success="#3fb950",
    warning="#d29922",
    danger="#f85149",
    list_hover="#182230",
    list_selected="#1c2939",
    selection_text="#e6edf3",
    focus="#6bb1ff",
    code_surface="#10151d",
)


def theme_for_preference(
    preference: str,
    app: QtWidgets.QApplication | None = None,
) -> DesktopTheme:
    """Resolve validated system/light/dark configuration to a concrete theme."""

    application = app or QtWidgets.QApplication.instance()
    global _NATIVE_PALETTE
    if application is not None and _NATIVE_PALETTE is None:
        _NATIVE_PALETTE = QtGui.QPalette(application.palette())
    if preference == "light":
        return PAPER
    if preference == "dark":
        return MIDNIGHT
    if _NATIVE_PALETTE is not None:
        window_color = _NATIVE_PALETTE.color(QtGui.QPalette.ColorRole.Window)
        if window_color.lightness() < 128:
            return MIDNIGHT
    return PAPER


def palette_for_theme(theme: DesktopTheme) -> QtGui.QPalette:
    """Build the complete native palette used by widgets and their viewports."""

    palette = QtGui.QPalette()
    roles = QtGui.QPalette.ColorRole
    for role, value in (
        (roles.Window, theme.background),
        (roles.WindowText, theme.text),
        (roles.Base, theme.editor),
        (roles.AlternateBase, theme.surface_raised),
        (roles.ToolTipBase, theme.surface_raised),
        (roles.ToolTipText, theme.text),
        (roles.Text, theme.text),
        (roles.Button, theme.surface),
        (roles.ButtonText, theme.text),
        (roles.BrightText, theme.text_inverse),
        (roles.Highlight, theme.list_selected),
        (roles.HighlightedText, theme.selection_text),
        (roles.Link, theme.accent),
        (roles.LinkVisited, theme.accent_active),
        (roles.PlaceholderText, theme.text_muted),
    ):
        palette.setColor(role, QtGui.QColor(value))

    disabled = QtGui.QPalette.ColorGroup.Disabled
    for role in (roles.WindowText, roles.Text, roles.ButtonText, roles.PlaceholderText):
        palette.setColor(disabled, role, QtGui.QColor(theme.text_muted))
    palette.setColor(disabled, roles.Button, QtGui.QColor(theme.surface_raised))
    palette.setColor(disabled, roles.Base, QtGui.QColor(theme.surface_raised))
    return palette


def _px(base: float, scale: float) -> int:
    return max(10, round(base * scale))


def generate_stylesheet(
    theme: DesktopTheme,
    interface_scale: float = 1.0,
    editor_font_scale: float = 1.0,
) -> str:
    """Generate the complete application stylesheet from named UI roles."""

    body = _px(16, interface_scale)
    editor_body = _px(16, editor_font_scale)
    meta = _px(13, interface_scale)
    small = _px(12, interface_scale)
    title = _px(24, interface_scale)
    region = _px(16, interface_scale)
    control_height = max(CONTROL_HEIGHT, _px(CONTROL_HEIGHT, interface_scale))
    action_control_height = max(
        ACTION_CONTROL_HEIGHT,
        _px(ACTION_CONTROL_HEIGHT, interface_scale),
    )
    return f"""
QWidget {{
    color: {theme.text};
    font-size: {body}px;
}}
QMainWindow,
QDialog,
QMessageBox,
QWidget#documentCenter,
QWidget#documentPage,
QWidget#trashPage,
QWidget#promotionPage,
QWidget#helpPage,
QWidget#welcomeState,
QWidget#activeDocument {{
    background: {theme.background};
}}
QDockWidget {{
    color: {theme.text};
    font-weight: 600;
}}
QDockWidget::title {{
    background: {theme.surface};
    border-bottom: 1px solid {theme.border};
    padding: {GRID}px {GRID * 2}px;
    text-align: left;
}}
QWidget#libraryPanel,
QWidget#inspectorPanel {{
    background: {theme.surface};
}}
QMenuBar {{
    background: {theme.surface};
    color: {theme.text};
}}
QMenu {{
    background-color: {theme.surface};
    border: 1px solid {theme.border_strong};
    color: {theme.text};
    padding: {HALF_GRID}px;
}}
QMenu::item {{
    background-color: {theme.surface};
    padding: {HALF_GRID + 2}px {GRID * 3}px {HALF_GRID + 2}px {GRID}px;
}}
QMenuBar::item:selected,
QMenu::item:selected {{
    background: {theme.list_hover};
}}
QMenu::separator {{
    background: {theme.border};
    height: 1px;
    margin: {HALF_GRID}px {GRID}px;
}}
QToolBar {{
    background: {theme.surface};
    border: 0;
    border-bottom: 1px solid {theme.border};
    spacing: {HALF_GRID}px;
    padding: {HALF_GRID}px {HALF_GRID}px;
}}
QToolBar::separator {{
    background: {theme.border};
    width: 1px;
    margin: {HALF_GRID}px 2px;
}}
QToolBar QWidget {{
    background: transparent;
}}
QToolBar QToolButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {theme.radius_control}px;
    font-size: {meta}px;
    min-height: {action_control_height}px;
    max-height: {action_control_height}px;
    padding: 0 2px;
}}
QToolBar QToolButton:hover,
QToolBar QToolButton:checked {{
    background: {theme.list_hover};
    border-color: {theme.border};
}}
QToolBar QToolButton:focus {{
    border: 2px solid {theme.focus};
}}
QLineEdit#toolbarSearchField {{
    background: {theme.editor};
    border: 1px solid {theme.border};
    font-size: {meta}px;
    min-height: {action_control_height}px;
    max-height: {action_control_height}px;
    padding: 0 6px;
}}
QLabel#eyebrow,
QLabel[role="eyebrow"] {{
    color: {theme.text_secondary};
    font-size: {small}px;
    font-weight: 700;
}}
QLabel[role="muted"],
QLabel#pathLabel,
QLabel#resultCount,
QLabel#editorState,
QLabel#wordCount {{
    color: {theme.text_secondary};
    font-size: {meta}px;
}}
QLabel[role="regionTitle"] {{
    font-size: {region}px;
    font-weight: 700;
}}
QLabel[role="helpTitle"] {{
    font-size: {title}px;
    font-weight: 700;
}}
QLabel#localBadge {{
    background: transparent;
    border: 0;
    color: {theme.text_secondary};
    font-size: {meta}px;
    padding: 0;
}}
QLabel#kindBadge {{
    background: {theme.surface_raised};
    border: 1px solid {theme.border};
    border-radius: {theme.radius_control}px;
    color: {theme.text_secondary};
    font-size: {small}px;
    min-height: {action_control_height}px;
    max-height: {action_control_height}px;
    padding: 0 {GRID}px;
}}
QLabel#kindBadge {{
    background: {theme.accent};
    border-color: {theme.accent};
    color: {theme.text_inverse};
    font-weight: 700;
}}
QLineEdit,
QComboBox,
QDateEdit,
QDoubleSpinBox,
QPlainTextEdit,
QTextBrowser,
QTableWidget,
QTreeWidget,
QListWidget {{
    background: {theme.editor};
    color: {theme.text};
    border: 1px solid {theme.border};
    border-radius: {theme.radius_control}px;
    selection-background-color: {theme.list_selected};
    selection-color: {theme.selection_text};
}}
QTableWidget {{
    gridline-color: transparent;
}}
QTableWidget::item {{
    border: 0;
    padding: {HALF_GRID}px {GRID}px;
}}
QAbstractScrollArea::viewport {{
    background: {theme.editor};
    color: {theme.text};
}}
QLineEdit,
QComboBox,
QDateEdit,
QDoubleSpinBox {{
    min-height: {control_height}px;
    padding: 0 {GRID}px;
}}
QLineEdit:focus,
QComboBox:focus,
QDateEdit:focus,
QDoubleSpinBox:focus,
QPlainTextEdit:focus,
QTextBrowser:focus,
QTableWidget:focus,
QTreeWidget:focus,
QListWidget:focus {{
    border: 2px solid {theme.focus};
}}
QLineEdit#artifactTitleField[surfaceBoundary="persistent"] {{
    background: {theme.editor};
    border: 1px solid {theme.border_strong};
    border-radius: {theme.radius_control}px;
    font-size: {title}px;
    font-weight: 700;
    min-height: {_px(44, interface_scale)}px;
    padding: 0 {GRID}px;
}}
QLineEdit#artifactTitleField[surfaceBoundary="persistent"]:hover {{
    border-color: {theme.focus};
}}
QLineEdit#artifactTitleField[surfaceBoundary="persistent"]:focus {{
    background: {theme.editor};
    border: 2px solid {theme.focus};
}}
QPlainTextEdit#markdownEditor,
QPlainTextEdit#codeEditor,
QTextBrowser#markdownPreview {{
    background: {theme.editor};
    border: 0;
    border-radius: 0;
    font-size: {editor_body}px;
    padding: {GRID * 3}px;
}}
QPlainTextEdit#codeEditor {{
    background: {theme.code_surface};
}}
QPushButton,
QToolButton {{
    background: transparent;
    border: 1px solid {theme.border};
    border-radius: {theme.radius_control}px;
    min-height: {action_control_height}px;
    max-height: {action_control_height}px;
    padding: 0 {GRID * 2}px;
}}
QPushButton:hover,
QToolButton:hover {{
    background: {theme.surface_raised};
    border-color: {theme.border_strong};
}}
QPushButton:focus,
QToolButton:focus {{
    border: 2px solid {theme.focus};
}}
QPushButton[role="primary"],
QToolButton[role="primary"] {{
    background: {theme.accent};
    border-color: {theme.accent};
    color: {theme.text_inverse};
    font-weight: 700;
}}
QPushButton[role="primary"]:hover,
QToolButton[role="primary"]:hover {{
    background: {theme.accent_hover};
    border-color: {theme.accent_hover};
}}
QPushButton[role="danger"],
QToolButton[role="danger"] {{
    color: {theme.danger};
    border-color: {theme.danger};
}}
QPushButton:disabled,
QToolButton:disabled,
QLineEdit:disabled,
QComboBox:disabled {{
    color: {theme.text_muted};
    background: {theme.surface_raised};
}}
QPushButton[role="primary"]:disabled,
QToolButton[role="primary"]:disabled {{
    color: {theme.text_muted};
    background: {theme.surface_raised};
    border-color: {theme.border};
}}
QListWidget#modeNavigation {{
    background: transparent;
    border: 0;
    outline: 0;
}}
QListWidget#modeNavigation::item {{
    border-left: 3px solid transparent;
    border-radius: {theme.radius_control}px;
    min-height: {NAVIGATION_ROW_HEIGHT}px;
    padding-left: {GRID}px;
}}
QListWidget#modeNavigation::item:hover {{
    background: {theme.list_hover};
}}
QListWidget#modeNavigation::item:selected {{
    background: {theme.list_selected};
    border-left-color: {theme.accent};
    color: {theme.text};
}}
QTreeWidget#notesTree,
QTreeWidget#trashTree {{
    border: 0;
    border-radius: 0;
    background: transparent;
    alternate-background-color: {theme.surface_raised};
}}
QTreeWidget::item {{
    min-height: {NAVIGATION_ROW_HEIGHT}px;
}}
QTreeWidget::item:hover {{
    background: {theme.list_hover};
}}
QTreeWidget::item:selected {{
    background: {theme.list_selected};
    color: {theme.text};
}}
QScrollBar:vertical {{
    background: {theme.surface};
    border: 0;
    margin: 0;
    width: 12px;
}}
QScrollBar::handle:vertical {{
    background: {theme.border_strong};
    border-radius: 4px;
    margin: 2px;
    min-height: 32px;
}}
QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    background: {theme.surface};
    border: 0;
    height: 12px;
    margin: 0;
}}
QScrollBar::handle:horizontal {{
    background: {theme.border_strong};
    border-radius: 4px;
    margin: 2px;
    min-width: 32px;
}}
QScrollBar::add-line:horizontal,
QScrollBar::sub-line:horizontal {{
    width: 0;
}}
QScrollBar::add-page:horizontal,
QScrollBar::sub-page:horizontal {{
    background: transparent;
}}
QHeaderView::section {{
    background: {theme.surface_raised};
    border: 0;
    border-bottom: 1px solid {theme.border};
    color: {theme.text_secondary};
    font-size: {meta}px;
    padding: {GRID}px;
}}
QTableCornerButton::section {{
    background: {theme.surface_raised};
    border: 0;
    border-bottom: 1px solid {theme.border};
}}
QTabWidget#settingsTabs::pane,
QTabWidget#guidedSettingsSections::pane {{
    background: {theme.background};
    border: 0;
    top: -1px;
}}
QTabBar#settingsTabBar,
QTabBar#guidedSettingsSectionBar {{
    background: transparent;
}}
QTabBar#settingsTabBar::tab,
QTabBar#guidedSettingsSectionBar::tab {{
    background: transparent;
    border: 0;
    border-bottom: 2px solid transparent;
    color: {theme.text_secondary};
    min-height: {action_control_height}px;
    padding: 0 {GRID * 2}px;
}}
QTabBar#settingsTabBar::tab:hover,
QTabBar#guidedSettingsSectionBar::tab:hover {{
    color: {theme.text};
}}
QTabBar#settingsTabBar::tab:selected,
QTabBar#guidedSettingsSectionBar::tab:selected {{
    border-bottom-color: {theme.accent};
    color: {theme.text};
    font-weight: 700;
}}
QTabBar#settingsTabBar::tab:focus,
QTabBar#guidedSettingsSectionBar::tab:focus {{
    border: 2px solid {theme.focus};
}}
QTabWidget#noteTabs {{
    background: {theme.editor};
}}
QTabWidget#noteTabs[surfaceBoundary="persistent"]::pane {{
    background: {theme.editor};
    border: 1px solid {theme.border_strong};
    border-radius: {theme.radius_panel}px;
    top: -1px;
}}
QTabBar#documentTabBar {{
    background: {theme.editor};
}}
QTabBar#documentTabBar::tab {{
    background: {theme.editor};
    border-bottom: 2px solid transparent;
    color: {theme.text_secondary};
    min-height: {control_height}px;
    padding: 0 {GRID * 2}px;
}}
QTabBar#documentTabBar::tab:hover {{
    color: {theme.text};
}}
QTabBar#documentTabBar::tab:selected {{
    border-bottom-color: {theme.accent};
    color: {theme.text};
    font-weight: 700;
}}
QTabBar#documentTabBar::tab:focus {{
    border: 2px solid {theme.focus};
}}
QGroupBox {{
    border: 1px solid {theme.border};
    border-radius: {theme.radius_panel}px;
    margin-top: {GRID * 2}px;
    padding-top: {GRID * 2}px;
    font-weight: 700;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: {GRID * 2}px;
    padding: 0 {HALF_GRID}px;
}}
QSplitter::handle {{
    background: {theme.border};
    width: 1px;
    height: 1px;
}}
QSplitter#workspaceSplitter::handle {{
    background: {theme.border};
    width: 6px;
    margin: 0 2px;
}}
QSplitter#workspaceSplitter::handle:hover {{
    background: {theme.focus};
}}
QSplitter#promotionWorkflowSplitter::handle {{
    background: transparent;
    width: {GRID * 2}px;
}}
QSplitter#librarySplitter::handle:vertical {{
    background: {theme.border};
    height: 6px;
    margin: 2px 0;
}}
QStatusBar {{
    background: {theme.surface};
    border-top: 1px solid {theme.border};
    color: {theme.text_secondary};
}}
QScrollArea {{
    background: {theme.background};
    border: 0;
}}
QDialogButtonBox {{
    background: transparent;
}}
QToolTip {{
    background: {theme.surface_raised};
    border: 1px solid {theme.border_strong};
    color: {theme.text};
    padding: {HALF_GRID}px {GRID}px;
}}
"""


def apply_desktop_theme(
    app: QtWidgets.QApplication,
    preference: str,
    interface_scale: float = 1.0,
    editor_font_scale: float = 1.0,
) -> DesktopTheme:
    """Apply the only application-level stylesheet and return its resolved theme."""

    theme = theme_for_preference(preference, app)
    app.setPalette(palette_for_theme(theme))
    app.setStyleSheet(
        generate_stylesheet(theme, interface_scale, editor_font_scale)
    )
    return theme
