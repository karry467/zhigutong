"""Modern dark fintech QSS styling and color palette for Zhigutong."""

from __future__ import annotations

PALETTE = {
    "bg_root": "#0B1120",
    "bg_surface": "#111827",
    "bg_card": "#162033",
    "bg_input": "#0F172A",
    "border": "#243247",
    "border_focus": "#06B6D4",
    "text_primary": "#F1F5F9",
    "text_secondary": "#94A3B8",
    "text_muted": "#64748B",
    "accent_cyan": "#06B6D4",
    "accent_blue": "#3B82F6",
    "accent_emerald": "#10B981",
    "accent_amber": "#F59E0B",
    "accent_rose": "#F43F5E",
}

DARK_FINTECH_QSS = """
QMainWindow, QWidget {
    background-color: #0B1120;
    color: #F1F5F9;
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", sans-serif;
    font-size: 13px;
}

QFrame#TopBar, QFrame#CardFrame, QFrame#DetailCard {
    background-color: #111827;
    border: 1px solid #1F2D42;
    border-radius: 10px;
}

QFrame#KpiCard {
    background-color: #131D31;
    border: 1px solid #22324B;
    border-radius: 10px;
}

QLabel#AppTitle {
    font-size: 18px;
    font-weight: 700;
    color: #F8FAFC;
    background: transparent;
}

QLabel#AppSubtitle {
    font-size: 12px;
    color: #94A3B8;
    background: transparent;
}

QLabel#KpiTitle {
    font-size: 12px;
    color: #94A3B8;
    background: transparent;
}

QLabel#KpiValue {
    font-size: 22px;
    font-weight: 700;
    color: #F8FAFC;
    background: transparent;
}

QLabel#KpiSub {
    font-size: 11px;
    color: #64748B;
    background: transparent;
}

QLabel#SectionTitle {
    font-size: 14px;
    font-weight: 700;
    color: #E2E8F0;
    background: transparent;
}

QPushButton {
    background-color: #1E293B;
    color: #E2E8F0;
    border: 1px solid #334155;
    border-radius: 7px;
    padding: 6px 14px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #27364B;
    border-color: #475569;
}

QPushButton:pressed {
    background-color: #0F172A;
}

QPushButton:disabled {
    background-color: #151E2E;
    color: #475569;
    border-color: #1E293B;
}

QPushButton#PrimaryBtn {
    background-color: #0891B2;
    color: #FFFFFF;
    border: 1px solid #06B6D4;
}

QPushButton#PrimaryBtn:hover {
    background-color: #06B6D4;
}

QPushButton#SuccessBtn {
    background-color: #059669;
    color: #FFFFFF;
    border: 1px solid #10B981;
}

QPushButton#SuccessBtn:hover {
    background-color: #10B981;
}

QPushButton#DangerBtn {
    background-color: #9F1239;
    color: #FFFFFF;
    border: 1px solid #E11D48;
}

QPushButton#DangerBtn:hover {
    background-color: #BE123C;
}

QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {
    background-color: #0F172A;
    color: #F1F5F9;
    border: 1px solid #2A3A52;
    border-radius: 6px;
    padding: 5px 8px;
}

QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {
    border-color: #06B6D4;
}

QComboBox::drop-down {
    border: none;
    width: 22px;
}

QComboBox QAbstractItemView {
    background-color: #111827;
    color: #F1F5F9;
    selection-background-color: #0891B2;
    border: 1px solid #2A3A52;
}

QTabWidget::pane {
    border: 1px solid #1F2D42;
    border-radius: 10px;
    background-color: #0E1626;
    top: -1px;
}

QTabBar::tab {
    background-color: #111827;
    color: #94A3B8;
    border: 1px solid #1F2D42;
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 8px 18px;
    margin-right: 4px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #16243A;
    color: #38BDF8;
    border-color: #0891B2;
}

QTableWidget {
    background-color: #0F172A;
    alternate-background-color: #131D31;
    color: #E2E8F0;
    gridline-color: #1E293B;
    border: 1px solid #1F2D42;
    border-radius: 8px;
    selection-background-color: #164E63;
    selection-color: #F8FAFC;
}

QHeaderView::section {
    background-color: #162033;
    color: #94A3B8;
    padding: 6px 8px;
    border: none;
    border-right: 1px solid #1F2D42;
    border-bottom: 1px solid #243247;
    font-weight: 600;
}

QProgressBar {
    background-color: #1E293B;
    border: none;
    border-radius: 5px;
    text-align: center;
    color: #E2E8F0;
    font-size: 11px;
    min-height: 10px;
}

QProgressBar::chunk {
    background-color: #06B6D4;
    border-radius: 5px;
}

QScrollArea {
    border: none;
    background: transparent;
}

QScrollBar:vertical {
    background: #0F172A;
    width: 9px;
    border-radius: 4px;
}

QScrollBar::handle:vertical {
    background: #334155;
    min-height: 24px;
    border-radius: 4px;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QCheckBox {
    spacing: 6px;
    color: #CBD5E1;
    background: transparent;
}

QStatusBar {
    background-color: #0D1524;
    color: #94A3B8;
    border-top: 1px solid #1E293B;
}
"""
