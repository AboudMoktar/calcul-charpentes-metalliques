"""Identité visuelle : gris acier, encre, et l'orangé « minium » des apprêts antirouille comme seul accent."""

from pathlib import Path

ENCRE, ACIER, ACIER_CLAIR = "#1D2A35", "#4C6070", "#8496A3"
FOND, SURFACE, FILET, SURVOL = "#EDF0F2", "#FFFFFF", "#D3DADF", "#E3E9ED"
MINIUM, MINIUM_FONCE = "#B5421B", "#943514"
VERT, AMBRE, ROUGE, BLEU = "#2B6E4F", "#8A5A00", "#A8261C", "#2C5F8A"

COULEURS_STATUT = {
    "En attente d'intégration": ACIER, "Préparé": BLEU, "Intégré": BLEU, "En validation": AMBRE,
    "Validé": VERT, "Suspendu": AMBRE, "En erreur": ROUGE, "Obsolète": ACIER,
    "Calcul impossible": ROUGE, "Résultat non concluant": AMBRE, "Calcul numérique effectué": BLEU,
    "Vérification structurelle effectuée": BLEU, "Vérification réglementaire effectuée": BLEU, "Résultat validé": VERT,
    "Satisfait": VERT, "NON SATISFAIT": ROUGE, "Non évalué": AMBRE,
    "Vérifications satisfaites": VERT, "Non satisfait": ROUGE, "Non concluant": AMBRE,
    "À valider": AMBRE, "Validé par vous": VERT, "Validées": VERT, "À jour": VERT, "Périmé": ROUGE,
    "Actif": VERT, "Archivé": ACIER, "Corbeille": AMBRE, "Hors tolérance": ROUGE, "Concordant": VERT,
    "Manquante": ROUGE, "Contrôles satisfaits": VERT, "Incomplet": AMBRE, "Partiel": AMBRE, "Impossible": ROUGE, "Exclue": ACIER, "À vérifier": ACIER, "Disponible": VERT, "Indisponible": ROUGE,
}


def feuille(ressources: Path) -> str:
    coche = (ressources / "coche.svg").as_posix()
    fleche = (ressources / "fleche.svg").as_posix()
    haut = (ressources / "fleche_haut.svg").as_posix()
    return f"""
* {{ font-family: "Segoe UI", "DejaVu Sans"; font-size: 13px; color: {ENCRE}; }}
QMainWindow, QDialog, QStackedWidget#pages, QWidget#page {{ background: {FOND}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QToolTip {{ background: {ENCRE}; color: white; border: none; padding: 5px 7px; }}

QWidget#nav {{ background: {ENCRE}; }}
QScrollArea#defilenav, QScrollArea#defilenav > QWidget > QWidget#nav {{ background: {ENCRE}; border: none; }}
QScrollArea#defilenav QScrollBar::handle:vertical {{ background: #43586A; }}
QWidget#nav QLabel#marque {{ color: white; font-size: 15px; font-weight: 600; }}
QWidget#nav QLabel#sousmarque {{ color: {ACIER_CLAIR}; font-size: 11px; }}
QWidget#nav QLabel#groupe {{ color: {ACIER_CLAIR}; font-size: 11px; padding: 12px 18px 3px 18px; }}
QWidget#nav QPushButton {{ color: #C9D3DA; background: transparent; border: none; border-left: 3px solid transparent;
  text-align: left; padding: 7px 15px; font-size: 13px; border-radius: 0; font-weight: 400; min-height: 18px; }}
QWidget#nav QPushButton:hover {{ background: #2A3A47; color: white; }}
QWidget#nav QPushButton:checked {{ background: #2F414F; color: white; border-left: 3px solid #E0683C; font-weight: 600; }}
QWidget#nav QPushButton:focus {{ color: white; }}

QWidget#barre {{ background: {SURFACE}; border-bottom: 1px solid {FILET}; }}
QLabel#projetcourant {{ font-weight: 600; }}
QLabel#titre {{ font-size: 21px; font-weight: 600; }}
QLabel#soustitre, QLabel#note {{ color: {ACIER}; }}
QLabel#titrebloc {{ font-size: 14px; font-weight: 600; }}
QLabel#chiffre {{ font-size: 25px; font-weight: 600; }}
QLabel#alerte {{ background: #FBEFE9; color: {MINIUM_FONCE}; border-left: 3px solid {MINIUM}; padding: 8px 11px; }}
QLabel#info {{ background: #E8EEF3; color: {ENCRE}; border-left: 3px solid {ACIER}; padding: 8px 11px; }}
QFrame#bloc {{ background: {SURFACE}; border: 1px solid {FILET}; border-radius: 5px; }}

QPushButton {{ background: {SURFACE}; border: 1px solid #B7C2CA; border-radius: 4px; padding: 6px 13px; min-height: 17px; }}
QPushButton:hover {{ background: {SURVOL}; }}
QPushButton:pressed {{ background: {FILET}; }}
QPushButton:focus {{ border: 1px solid {ACIER}; }}
QPushButton:disabled {{ color: #9AA7B0; background: #F4F6F7; border-color: {FILET}; }}
QPushButton#principal {{ background: {MINIUM}; color: white; border-color: {MINIUM}; font-weight: 600; }}
QPushButton#principal:hover {{ background: {MINIUM_FONCE}; }}
QPushButton#principal:focus {{ border: 1px solid {ENCRE}; }}
QPushButton#principal:disabled {{ background: #DDBBAE; border-color: #DDBBAE; color: white; }}
QPushButton#danger {{ color: {ROUGE}; border-color: #D9A7A2; }}

QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ background: white; border: 1px solid #B7C2CA;
  border-radius: 4px; padding: 5px 7px; selection-background-color: {ACIER}; selection-color: white; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {ACIER}; background: #FDFEFE; }}
QLineEdit:disabled, QComboBox:disabled, QPlainTextEdit:disabled {{ background: #F0F3F5; color: {ACIER_CLAIR}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url("{fleche}"); width: 10px; height: 10px; }}
QComboBox QAbstractItemView {{ background: white; border: 1px solid #B7C2CA; selection-background-color: {SURVOL}; selection-color: {ENCRE}; outline: 0; }}
QMenu {{ background: white; border: 1px solid #B7C2CA; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; }}
QMenu::item:selected {{ background: {SURVOL}; }}
QMenu::item:disabled {{ color: #9AA7B0; }}
QPushButton::menu-indicator {{ image: url("{fleche}"); width: 9px; right: 7px; subcontrol-position: right center; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ border: none; background: transparent; width: 18px; }}
QAbstractSpinBox::up-arrow {{ image: url("{haut}"); width: 9px; height: 9px; }}
QAbstractSpinBox::down-arrow {{ image: url("{fleche}"); width: 9px; height: 9px; }}
QTabWidget#serre QTabBar::tab {{ padding: 7px 9px; }}
QCheckBox {{ spacing: 7px; background: transparent; }}
QCheckBox::indicator, QTableView::indicator {{ width: 15px; height: 15px; border: 1px solid {ACIER_CLAIR}; border-radius: 3px; background: white; }}
QCheckBox::indicator:checked, QTableView::indicator:checked {{ background: {ACIER}; border-color: {ACIER}; image: url("{coche}"); }}

QTableView {{ background: white; border: 1px solid {FILET}; border-radius: 4px; gridline-color: #EBEFF1; selection-background-color: #DCE5EB;
  selection-color: {ENCRE}; alternate-background-color: #F8FAFB; outline: 0; }}
QTableView::item {{ border: none; padding: 4px 7px; }}
QTableView::item:selected {{ background: #DCE5EB; color: {ENCRE}; }}
QTableView::item:focus {{ border: none; }}
QTreeWidget {{ background: white; border: 1px solid {FILET}; border-radius: 4px; outline: 0; }}
QTreeWidget::item {{ padding: 3px 2px; }}
QTreeWidget::item:selected {{ background: #DCE5EB; color: {ENCRE}; }}
QHeaderView {{ background: #F3F6F8; border: none; }}
QHeaderView::section {{ background: #F3F6F8; color: {ACIER}; border: none; border-bottom: 1px solid {FILET}; border-right: 1px solid #E6EBEE;
  padding: 6px 7px; font-weight: 600; }}
QTableCornerButton::section {{ background: #F3F6F8; border: none; }}
QToolButton {{ background: {SURFACE}; border: 1px solid {FILET}; border-radius: 4px; padding: 4px 8px; }}
QToolButton:hover {{ background: {SURVOL}; border-color: #B7C2CA; }}
QToolButton:checked {{ background: #FBEFE9; border-color: {MINIUM}; color: {MINIUM_FONCE}; }}
QTableWidget {{ background: white; border: 1px solid {FILET}; gridline-color: #EBEFF1; selection-background-color: #DCE5EB; selection-color: {ENCRE}; }}
QTabWidget::pane {{ border: none; border-top: 1px solid {FILET}; }}
QTabBar::tab {{ background: transparent; padding: 7px 14px; color: {ACIER}; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {ENCRE}; border-bottom: 2px solid {MINIUM}; font-weight: 600; }}
QSplitter::handle {{ background: transparent; }}
QProgressBar {{ border: none; background: {FILET}; border-radius: 3px; height: 6px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {MINIUM}; border-radius: 3px; }}
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #BCC7CE; border-radius: 5px; min-height: 28px; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: #BCC7CE; border-radius: 5px; min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""
