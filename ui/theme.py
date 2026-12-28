from __future__ import annotations

STYLESHEET = """
QMainWindow, QWidget { background: #f4f5f7; color: #1f2933; font-size: 10pt; }
QListWidget#navList { background: #1f2933; color: #eef2f7; border: none; padding-top: 8px; }
QListWidget#navList::item { padding: 12px 14px; }
QListWidget#navList::item:selected { background: #3b536b; color: white; }
QLabel#pageTitle { font-size: 17pt; font-weight: 600; padding: 4px 0; }
QFrame#metricCard { background: white; border: 1px solid #d9dee5; border-radius: 8px; }
QLabel#metricTitle { color: #52606d; font-size: 9pt; }
QLabel#metricValue { font-size: 17pt; font-weight: 600; }
QLabel#metricDetail { color: #52606d; font-size: 8.5pt; }
QPushButton { padding: 6px 12px; }
QTextBrowser, QPlainTextEdit, QLineEdit, QTableWidget { background: white; }
"""
