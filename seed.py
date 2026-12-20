"""Cria dados de demonstração: 3 membros (1 com administração) e alguns bens.

Uso: python seed.py   (apaga e recria a base de dados de teste)
Todas as contas de demonstração usam a palavra-passe: partilha123
"""
import os
from pathlib import Path

from werkzeug.security import generate_password_hash

from app import BASE_DIR, create_app

PASSWORD_DEMO = "partilha123"

MEMBROS = [
    ("Ana (administração)", "ana@exemplo.org", "001", 1),
    ("Bruno", "bruno@exemplo.org", "002", 0),
    ("Carla", "carla@exemplo.org", "003", 0),
]

# (email do proprietário, título, categoria, preço/dia €, taxa %, localização, descrição)
BENS = [
    ("bruno@exemplo.org", "Bicicleta de carga elétrica", "Mobilidade (bicicletas, carros, reboques)", 15, 8,
     "Arroios", "Bicicleta de carga com caixa à frente, cabe duas crianças ou compras grandes. Inclui cadeado e capacete."),
    ("bruno@exemplo.org", "Berbequim com percussão", "Ferramentas", 4, 8, "Arroios",
     "Berbequim com mala de brocas para madeira, metal e betão."),
    ("carla@exemplo.org", "Tenda para 4 pessoas", "Desporto e campismo", 6, 20, "Penha de França",
     "Tenda de 4 lugares, montagem fácil. 20% do aluguer vai para a cooperativa."),
    ("carla@exemplo.org", "Coluna de som com microfone", "Eventos e som", 10, 100, "Penha de França",
     "Coluna portátil com bateria e microfone sem fios. Todo o valor reverte para a cooperativa."),
    ("ana@exemplo.org", "Reboque para bicicleta", "Mobilidade (bicicletas, carros, reboques)", 5, 8, "Anjos",
     "Reboque de carga para até 40 kg, engata na maioria das bicicletas."),
]


def popular(db):
    """Insere os membros e bens de demonstração numa base de dados vazia."""
    ids = {}
    for nome, email, numero, admin in MEMBROS:
        cur = db.execute(
            "INSERT INTO membros (nome, email, password_hash, numero_cooperante, is_admin) VALUES (?, ?, ?, ?, ?)",
            (nome, email, generate_password_hash(PASSWORD_DEMO), numero, admin),
        )
        ids[email] = cur.lastrowid
    for email, titulo, cat, preco, taxa, local, desc in BENS:
        db.execute(
            "INSERT INTO bens (proprietario_id, titulo, descricao, categoria, preco_dia_cents, localizacao, taxa_bp) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (ids[email], titulo, desc, cat, preco * 100, local, taxa * 100),
        )
    db.commit()


def main():
    db_path = Path(os.environ.get("DATABASE", BASE_DIR / "rizoma_partilha.db"))
    if db_path.exists():
        db_path.unlink()
    os.environ.pop("SEED_DEMO", None)
    app = create_app({"DATABASE": str(db_path)})
    with app.app_context():
        popular(app.get_db())
    print(f"Base de dados de demonstração criada em {db_path}")
    print(f"Contas: {', '.join(m[1] for m in MEMBROS)} — palavra-passe: {PASSWORD_DEMO}")


if __name__ == "__main__":
    main()
