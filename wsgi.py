"""Ponto de entrada para servidores WSGI (gunicorn, PythonAnywhere, etc.)."""
from app import create_app

app = create_app()
