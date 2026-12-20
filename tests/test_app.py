import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from werkzeug.security import generate_password_hash

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import calcular_reparticao, contar_dias, create_app, taxa_efetiva, validar_taxa_bem  # noqa: E402

MOB = "Mobilidade (bicicletas, carros, reboques)"


# ---------------- regras de negócio ----------------

def test_reparticao_soma_sempre_o_total():
    for total in range(0, 5000, 7):
        for taxa in (0, 800, 1234, 5000, 10000):
            coop, prop = calcular_reparticao(total, taxa)
            assert coop + prop == total
            assert coop >= 0 and prop >= 0


def test_reparticao_valores_conhecidos():
    assert calcular_reparticao(10000, 800) == (800, 9200)   # 100 € a 8%
    assert calcular_reparticao(1250, 800) == (100, 1150)    # 12,50 € a 8%
    assert calcular_reparticao(1000, 10000) == (1000, 0)    # 100% para a cooperativa
    assert calcular_reparticao(1, 5000) == (1, 0)           # meio cêntimo arredonda para cima


def test_taxa_efetiva_respeita_minimo_atual():
    assert taxa_efetiva(800, 800) == 800
    assert taxa_efetiva(2000, 800) == 2000    # proprietário dá mais
    assert taxa_efetiva(800, 1200) == 1200    # mínimo subiu depois da publicação


def test_validar_taxa_bem():
    validar_taxa_bem(800, 800)
    validar_taxa_bem(10000, 800)
    with pytest.raises(ValueError):
        validar_taxa_bem(700, 800)
    with pytest.raises(ValueError):
        validar_taxa_bem(10001, 800)


def test_contar_dias():
    d = date(2027, 1, 10)
    assert contar_dias(d, d) == 1
    assert contar_dias(d, d + timedelta(days=6)) == 7
    with pytest.raises(ValueError):
        contar_dias(d, d - timedelta(days=1))


# ---------------- fluxo completo pela web ----------------

@pytest.fixture
def app(tmp_path):
    app = create_app({"DATABASE": str(tmp_path / "t.db"), "TESTING": True, "TESTING_SEM_CSRF": True})
    with app.app_context():
        db = app.get_db()
        for nome, email, admin in [("Admin", "a@x.org", 1), ("Dono", "d@x.org", 0), ("Cliente", "c@x.org", 0)]:
            db.execute(
                "INSERT INTO membros (nome, email, password_hash, is_admin) VALUES (?, ?, ?, ?)",
                (nome, email, generate_password_hash("12345678"), admin),
            )
        db.commit()
    return app


def entrar(client, email):
    client.post("/sair")
    return client.post("/entrar", data={"email": email, "password": "12345678"})


def publicar(client, taxa="", categoria=MOB, preco="10"):
    return client.post("/bens/novo", data={"titulo": "Bicicleta", "categoria": categoria,
                                           "preco_dia": preco, "taxa_pct": taxa})


def query(app, sql, *p):
    with app.app_context():
        return app.get_db().execute(sql, p).fetchall()


def test_proprietario_nao_pode_ficar_abaixo_do_minimo(app):
    c = app.test_client()
    entrar(c, "d@x.org")
    r = publicar(c, taxa="5")
    assert "não pode ser inferior" in r.get_data(as_text=True)
    assert query(app, "SELECT COUNT(*) n FROM bens")[0]["n"] == 0
    publicar(c, taxa="")                         # vazio = mínimo da categoria
    assert query(app, "SELECT taxa_bp FROM bens")[0]["taxa_bp"] == 800
    publicar(c, taxa="100")                      # pode dar tudo à cooperativa
    assert query(app, "SELECT MAX(taxa_bp) m FROM bens")[0]["m"] == 10000


def test_fluxo_aluguer_e_conta_corrente(app):
    c = app.test_client()
    entrar(c, "d@x.org")
    publicar(c, taxa="20", preco="10")
    bem_id = query(app, "SELECT id FROM bens")[0]["id"]

    entrar(c, "c@x.org")
    inicio = date.today() + timedelta(days=2)
    fim = inicio + timedelta(days=2)             # 3 dias
    c.post(f"/bens/{bem_id}/reservar", data={"data_inicio": inicio.isoformat(), "data_fim": fim.isoformat()})
    r = query(app, "SELECT * FROM reservas")[0]
    assert (r["dias"], r["total_cents"], r["taxa_bp"]) == (3, 3000, 2000)
    assert (r["parte_cooperativa_cents"], r["parte_proprietario_cents"]) == (600, 2400)

    # período sobreposto é recusado
    c.post(f"/bens/{bem_id}/reservar", data={"data_inicio": fim.isoformat(), "data_fim": fim.isoformat()})
    assert len(query(app, "SELECT * FROM reservas")) == 1

    # o cliente não pode aceitar o próprio pedido
    assert c.post(f"/reservas/{r['id']}/aceitar").status_code == 403

    entrar(c, "d@x.org")
    c.post(f"/reservas/{r['id']}/aceitar")
    c.post(f"/reservas/{r['id']}/concluir")
    assert query(app, "SELECT estado FROM reservas")[0]["estado"] == "concluida"

    saldos = {row["k"]: row["s"] for row in query(
        app, "SELECT COALESCE(membro_id, 0) k, SUM(valor_cents) s FROM movimentos GROUP BY membro_id")}
    dono = query(app, "SELECT id FROM membros WHERE email='d@x.org'")[0]["id"]
    cliente = query(app, "SELECT id FROM membros WHERE email='c@x.org'")[0]["id"]
    assert saldos == {0: 600, dono: 2400, cliente: -3000}

    # concluir duas vezes não duplica movimentos
    c.post(f"/reservas/{r['id']}/concluir")
    assert len(query(app, "SELECT * FROM movimentos")) == 3


def test_admin_sobe_minimo_e_aplica_a_pedidos_novos(app):
    c = app.test_client()
    entrar(c, "d@x.org")
    publicar(c, taxa="")                         # 8%
    bem_id = query(app, "SELECT id FROM bens")[0]["id"]

    entrar(c, "c@x.org")
    assert c.get("/admin").status_code == 403    # só administração

    entrar(c, "a@x.org")
    form = {f"min_{row['nome']}": "8" for row in query(app, "SELECT nome FROM categorias")}
    form[f"min_{MOB}"] = "12"
    form.update({"nova_categoria": "Livros", "nova_taxa": "5"})
    c.post("/admin", data=form)
    assert query(app, "SELECT taxa_min_bp FROM categorias WHERE nome=?", MOB)[0]["taxa_min_bp"] == 1200
    assert query(app, "SELECT taxa_min_bp FROM categorias WHERE nome='Livros'")[0]["taxa_min_bp"] == 500

    entrar(c, "c@x.org")
    d = (date.today() + timedelta(days=1)).isoformat()
    c.post(f"/bens/{bem_id}/reservar", data={"data_inicio": d, "data_fim": d})
    assert query(app, "SELECT taxa_bp FROM reservas")[0]["taxa_bp"] == 1200


def test_csrf_ativo_por_defeito(tmp_path):
    app = create_app({"DATABASE": str(tmp_path / "t.db")})
    assert app.test_client().post("/entrar", data={"email": "x", "password": "y"}).status_code == 400
