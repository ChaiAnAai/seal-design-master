"""UI components package for NetSeal-Next."""

from ui.agreement_dialog import AGREEMENT_VERSION, UserAgreementDialog
from ui.canvas import SealCanvasWidget
from ui.minority_keyboard import MinorityKeyboardDialog
from ui.onboarding_tour import OnboardingTourOverlay, TourStep
from ui.settings_dialog import SettingsDialog
from ui.theme import MODERN_LIGHT_QSS, THEME_COLORS, apply_modern_theme, make_svg_icon
from ui.welcome_gallery import WelcomeGalleryWidget

__all__ = [
    "AGREEMENT_VERSION",
    "UserAgreementDialog",
    "MODERN_LIGHT_QSS",
    "THEME_COLORS",
    "apply_modern_theme",
    "make_svg_icon",
    "SealCanvasWidget",
    "MinorityKeyboardDialog",
    "WelcomeGalleryWidget",
    "OnboardingTourOverlay",
    "TourStep",
    "SettingsDialog",
]
