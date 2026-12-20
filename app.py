"""Rizoma Partilha — plataforma de teste de aluguer de bens entre cooperantes.

Um cooperante disponibiliza um bem seu; outro cooperante aluga-o.
Do valor do aluguer, uma parte (taxa configurável) fica para a cooperativa
e o resto vai para o cooperante proprietário. Os valores são lançados numa
conta corrente interna (modo de teste, sem pagamentos reais).
"""
import os
import secrets
import sqlite3
from datetime import date
from functools import wraps
from pathlib import Path

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).resolve().parent

ESTADOS = {
    "pendente": "Pendente",
    "aceite": "Aceite",
    "recusada": "Recusada",
    "cancelada": "Cancelada",
    "concluida": "Concluída",
}

# Estados que ocupam o bem no calendário
ESTADOS_OCUPAM = ("pendente", "aceite")


# --------------------------------------------------------------------------
# Regras de negócio (sem dependência de Flask, para serem fáceis de testar)
# --------------------------------------------------------------------------

def calcular_reparticao(total_cents: int, taxa_bp: int) -> tuple[int, int]:
    """Divide um total entre cooperativa e proprietário.

    taxa_bp está em pontos base (800 = 8%). A parte da cooperativa é
    arredondada ao cêntimo (meio cêntimo arredonda para cima) e o
    proprietário fica com o restante, para a soma bater sempre certo.
    """
    if total_cents < 0 or not 0 <= taxa_bp <= 10000:
        raise ValueError("valores inválidos")
    cooperativa = (total_cents * taxa_bp + 5000) // 10000
    return cooperativa, total_cents - cooperativa


def taxa_efetiva(taxa_bem_bp: int, taxa_min_categoria_bp: int) -> int:
    """Taxa aplicada a um aluguer: a escolhida pelo proprietário, mas nunca
    abaixo do mínimo atual da categoria (que a administração pode ter subido
    depois de o bem ser publicado)."""
    return min(10000, max(taxa_bem_bp, taxa_min_categoria_bp))


def validar_taxa_bem(taxa_bp: int, taxa_min_categoria_bp: int) -> None:
    if taxa_bp < taxa_min_categoria_bp:
        raise ValueError(
            f"A percentagem para a cooperativa não pode ser inferior ao mínimo da categoria "
            f"({taxa_min_categoria_bp / 100:g}%)."
        )
    if taxa_bp > 10000:
        raise ValueError("A percentagem para a cooperativa não pode passar de 100%.")


def para_bp(texto: str) -> int:
    """'8' ou '8,5' (percentagem) -> pontos base."""
    return round(float((texto or "").strip().replace("%", "").replace(",", ".")) * 100)


def contar_dias(inicio: date, fim: date) -> int:
    """Número de dias de aluguer, contando o dia de início e o de fim."""
    if fim < inicio:
        raise ValueError("A data de fim é anterior à de início.")
    return (fim - inicio).days + 1


def ha_sobreposicao(db, bem_id: int, inicio: str, fim: str, ignorar_id=None) -> bool:
    """Verifica se já há reservas pendentes ou aceites que se cruzam com o período."""
    sql = (
        "SELECT 1 FROM reservas WHERE bem_id = ? AND estado IN (?, ?) "
        "AND data_inicio <= ? AND data_fim >= ?"
    )
    params = [bem_id, *ESTADOS_OCUPAM, fim, inicio]
    if ignorar_id is not None:
        sql += " AND id != ?"
        params.append(ignorar_id)
    return db.execute(sql, params).fetchone() is not None


def concluir_reserva(db, reserva) -> None:
    """Lança os movimentos na conta corrente quando o aluguer é concluído."""
    bem = db.execute("SELECT * FROM bens WHERE id = ?", (reserva["bem_id"],)).fetchone()
    ref = f"Reserva #{reserva['id']} — {bem['titulo']}"
    db.executemany(
        "INSERT INTO movimentos (membro_id, reserva_id, valor_cents, descricao) VALUES (?, ?, ?, ?)",
        [
            (reserva["locatario_id"], reserva["id"], -reserva["total_cents"], f"Aluguer: {ref}"),
            (bem["proprietario_id"], reserva["id"], reserva["parte_proprietario_cents"], f"Receita: {ref}"),
            (None, reserva["id"], reserva["parte_cooperativa_cents"], f"Taxa da cooperativa: {ref}"),
        ],
    )
    db.execute(
        "UPDATE reservas SET estado = 'concluida', atualizado_em = datetime('now') WHERE id = ?",
        (reserva["id"],),
    )


def euros(cents) -> str:
    cents = int(cents or 0)
    sinal = "-" if cents < 0 else ""
    cents = abs(cents)
    inteiro = f"{cents // 100:,}".replace(",", " ")
    return f"{sinal}{inteiro},{cents % 100:02d} €"


def para_cents(texto: str) -> int:
    texto = (texto or "").strip().replace("€", "").replace(" ", "").replace(",", ".")
    valor = round(float(texto) * 100)
    if valor <= 0:
        raise ValueError
    return valor


# --------------------------------------------------------------------------
# Aplicação
# --------------------------------------------------------------------------

def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-mudar-em-producao"),
        DATABASE=os.environ.get("DATABASE", str(BASE_DIR / "rizoma_partilha.db")),
    )
    if config:
        app.config.update(config)

    def config_tem(chave):
        return bool(app.config.get(chave))

    app.jinja_env.filters["euros"] = euros
    app.jinja_env.globals["ESTADOS"] = ESTADOS

    # ---------------- base de dados ----------------
    def get_db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db

    app.get_db = get_db

    @app.teardown_appcontext
    def fechar_db(_exc):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def init_db():
        db = get_db()
        db.executescript((BASE_DIR / "schema.sql").read_text(encoding="utf-8"))
        db.commit()

    app.init_db = init_db

    with app.app_context():
        init_db()
        # Em alojamentos sem disco permanente (ex.: Render grátis), SEED_DEMO=1
        # volta a criar os dados de demonstração sempre que a base de dados está vazia.
        if os.environ.get("SEED_DEMO") == "1" and not config_tem("TESTING"):
            db = get_db()
            if db.execute("SELECT COUNT(*) FROM membros").fetchone()[0] == 0:
                from seed import popular
                popular(db)

    def categorias():
        return get_db().execute("SELECT * FROM categorias ORDER BY ordem, nome").fetchall()

    def taxa_min(nome_categoria: str):
        row = get_db().execute(
            "SELECT taxa_min_bp FROM categorias WHERE nome = ?", (nome_categoria,)
        ).fetchone()
        return None if row is None else row["taxa_min_bp"]

    # ---------------- sessão, CSRF ----------------
    @app.before_request
    def carregar_membro():
        g.membro = None
        if "membro_id" in session:
            g.membro = get_db().execute(
                "SELECT * FROM membros WHERE id = ?", (session["membro_id"],)
            ).fetchone()
        if request.method == "POST" and not app.config.get("TESTING_SEM_CSRF"):
            enviado, esperado = request.form.get("csrf"), session.get("csrf")
            if not esperado or not enviado or not secrets.compare_digest(enviado, esperado):
                abort(400, "Pedido inválido (CSRF).")

    @app.context_processor
    def injetar():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return {"membro": g.get("membro"), "csrf": session["csrf"]}

    def login_obrigatorio(f):
        @wraps(f)
        def wrapper(*a, **kw):
            if g.membro is None:
                flash("Entra com a tua conta de cooperante para continuar.")
                return redirect(url_for("entrar", next=request.path))
            return f(*a, **kw)
        return wrapper

    def admin_obrigatorio(f):
        @wraps(f)
        @login_obrigatorio
        def wrapper(*a, **kw):
            if not g.membro["is_admin"]:
                abort(403)
            return f(*a, **kw)
        return wrapper

    # ---------------- páginas públicas ----------------
    @app.route("/")
    def inicio():
        db = get_db()
        q = request.args.get("q", "").strip()
        cat = request.args.get("categoria", "")
        sql = (
            "SELECT b.*, m.nome AS proprietario FROM bens b JOIN membros m ON m.id = b.proprietario_id "
            "WHERE b.ativo = 1"
        )
        params = []
        if q:
            sql += " AND (b.titulo LIKE ? OR b.descricao LIKE ? OR b.localizacao LIKE ?)"
            params += [f"%{q}%"] * 3
        if cat:
            sql += " AND b.categoria = ?"
            params.append(cat)
        sql += " ORDER BY b.criado_em DESC"
        bens = db.execute(sql, params).fetchall()
        return render_template("inicio.html", bens=bens, q=q, cat=cat, categorias=categorias())

    @app.route("/bens/<int:bem_id>")
    def ver_bem(bem_id):
        db = get_db()
        bem = db.execute(
            "SELECT b.*, m.nome AS proprietario FROM bens b JOIN membros m ON m.id = b.proprietario_id WHERE b.id = ?",
            (bem_id,),
        ).fetchone()
        if bem is None:
            abort(404)
        ocupado = db.execute(
            "SELECT data_inicio, data_fim, estado FROM reservas WHERE bem_id = ? AND estado IN (?, ?) "
            "AND data_fim >= date('now') ORDER BY data_inicio",
            (bem_id, *ESTADOS_OCUPAM),
        ).fetchall()
        taxa = taxa_efetiva(bem["taxa_bp"], taxa_min(bem["categoria"]) or 0)
        return render_template("bem.html", bem=bem, ocupado=ocupado, hoje=date.today().isoformat(),
                               taxa_bp=taxa)

    # ---------------- conta ----------------
    @app.route("/registar", methods=["GET", "POST"])
    def registar():
        if request.method == "POST":
            nome = request.form.get("nome", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            numero = request.form.get("numero_cooperante", "").strip()
            if not nome or "@" not in email or len(password) < 8:
                flash("Preenche o nome, um email válido e uma palavra-passe com pelo menos 8 caracteres.")
            else:
                db = get_db()
                try:
                    cur = db.execute(
                        "INSERT INTO membros (nome, email, password_hash, numero_cooperante) VALUES (?, ?, ?, ?)",
                        (nome, email, generate_password_hash(password), numero),
                    )
                    db.commit()
                except sqlite3.IntegrityError:
                    flash("Já existe uma conta com esse email.")
                else:
                    session.clear()
                    session["membro_id"] = cur.lastrowid
                    flash("Conta criada. Bem-vinda/o!")
                    return redirect(url_for("inicio"))
        return render_template("registar.html")

    @app.route("/entrar", methods=["GET", "POST"])
    def entrar():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            m = get_db().execute("SELECT * FROM membros WHERE email = ?", (email,)).fetchone()
            if m and check_password_hash(m["password_hash"], request.form.get("password", "")):
                session.clear()
                session["membro_id"] = m["id"]
                destino = request.args.get("next", "")
                return redirect(destino if destino.startswith("/") and not destino.startswith("//") else url_for("inicio"))
            flash("Email ou palavra-passe incorretos.")
        return render_template("entrar.html")

    @app.route("/sair", methods=["POST"])
    def sair():
        session.clear()
        return redirect(url_for("inicio"))

    # ---------------- bens do membro ----------------
    def ler_form_bem():
        titulo = request.form.get("titulo", "").strip()
        categoria = request.form.get("categoria", "")
        minimo = taxa_min(categoria)
        if not titulo or minimo is None:
            raise ValueError("Indica um título e uma categoria.")
        try:
            preco = para_cents(request.form.get("preco_dia", ""))
        except ValueError:
            raise ValueError("Indica um preço por dia válido (ex.: 12,50).")
        texto_taxa = request.form.get("taxa_pct", "").strip()
        try:
            taxa = para_bp(texto_taxa) if texto_taxa else minimo
        except ValueError:
            raise ValueError("Indica uma percentagem para a cooperativa válida (ex.: 10).")
        validar_taxa_bem(taxa, minimo)
        foto = request.form.get("foto_url", "").strip()
        if foto and not foto.startswith(("https://", "http://")):
            raise ValueError("O link da foto tem de começar por https://")
        return {
            "titulo": titulo,
            "descricao": request.form.get("descricao", "").strip(),
            "categoria": categoria,
            "preco_dia_cents": preco,
            "localizacao": request.form.get("localizacao", "").strip(),
            "foto_url": foto,
            "taxa_bp": taxa,
        }

    @app.route("/bens/novo", methods=["GET", "POST"])
    @login_obrigatorio
    def novo_bem():
        if request.method == "POST":
            try:
                d = ler_form_bem()
            except ValueError as e:
                flash(str(e))
            else:
                db = get_db()
                cur = db.execute(
                    "INSERT INTO bens (proprietario_id, titulo, descricao, categoria, preco_dia_cents, localizacao, "
                    "foto_url, taxa_bp) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (g.membro["id"], d["titulo"], d["descricao"], d["categoria"], d["preco_dia_cents"],
                     d["localizacao"], d["foto_url"], d["taxa_bp"]),
                )
                db.commit()
                flash("Bem publicado.")
                return redirect(url_for("ver_bem", bem_id=cur.lastrowid))
        return render_template("bem_form.html", bem=None, categorias=categorias())

    @app.route("/bens/<int:bem_id>/editar", methods=["GET", "POST"])
    @login_obrigatorio
    def editar_bem(bem_id):
        db = get_db()
        bem = db.execute("SELECT * FROM bens WHERE id = ?", (bem_id,)).fetchone()
        if bem is None or bem["proprietario_id"] != g.membro["id"]:
            abort(404)
        if request.method == "POST":
            if "alternar_ativo" in request.form:
                db.execute("UPDATE bens SET ativo = 1 - ativo WHERE id = ?", (bem_id,))
                db.commit()
                return redirect(url_for("painel"))
            try:
                d = ler_form_bem()
            except ValueError as e:
                flash(str(e))
            else:
                db.execute(
                    "UPDATE bens SET titulo=?, descricao=?, categoria=?, preco_dia_cents=?, localizacao=?, foto_url=?, "
                    "taxa_bp=? WHERE id=?",
                    (d["titulo"], d["descricao"], d["categoria"], d["preco_dia_cents"], d["localizacao"],
                     d["foto_url"], d["taxa_bp"], bem_id),
                )
                db.commit()
                flash("Alterações guardadas. Os pedidos já feitos mantêm as condições anteriores.")
                return redirect(url_for("ver_bem", bem_id=bem_id))
        return render_template("bem_form.html", bem=bem, categorias=categorias())

    # ---------------- reservas ----------------
    @app.route("/bens/<int:bem_id>/reservar", methods=["POST"])
    @login_obrigatorio
    def reservar(bem_id):
        db = get_db()
        bem = db.execute("SELECT * FROM bens WHERE id = ? AND ativo = 1", (bem_id,)).fetchone()
        if bem is None:
            abort(404)
        if bem["proprietario_id"] == g.membro["id"]:
            flash("Não podes alugar um bem teu.")
            return redirect(url_for("ver_bem", bem_id=bem_id))
        try:
            inicio = date.fromisoformat(request.form.get("data_inicio", ""))
            fim = date.fromisoformat(request.form.get("data_fim", ""))
            if inicio < date.today():
                raise ValueError("A data de início já passou.")
            dias = contar_dias(inicio, fim)
        except ValueError as e:
            flash(str(e) if "data" in str(e) else "Datas inválidas.")
            return redirect(url_for("ver_bem", bem_id=bem_id))
        if ha_sobreposicao(db, bem_id, inicio.isoformat(), fim.isoformat()):
            flash("O bem já está reservado (ou com pedido pendente) nesse período.")
            return redirect(url_for("ver_bem", bem_id=bem_id))
        total = dias * bem["preco_dia_cents"]
        taxa = taxa_efetiva(bem["taxa_bp"], taxa_min(bem["categoria"]) or 0)
        coop, prop = calcular_reparticao(total, taxa)
        db.execute(
            "INSERT INTO reservas (bem_id, locatario_id, data_inicio, data_fim, dias, preco_dia_cents, total_cents, "
            "taxa_bp, parte_cooperativa_cents, parte_proprietario_cents, mensagem) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (bem_id, g.membro["id"], inicio.isoformat(), fim.isoformat(), dias, bem["preco_dia_cents"], total,
             taxa, coop, prop, request.form.get("mensagem", "").strip()),
        )
        db.commit()
        flash("Pedido enviado ao proprietário.")
        return redirect(url_for("painel"))

    @app.route("/reservas/<int:reserva_id>/<acao>", methods=["POST"])
    @login_obrigatorio
    def acao_reserva(reserva_id, acao):
        db = get_db()
        r = db.execute(
            "SELECT r.*, b.proprietario_id FROM reservas r JOIN bens b ON b.id = r.bem_id WHERE r.id = ?",
            (reserva_id,),
        ).fetchone()
        if r is None:
            abort(404)
        eu = g.membro["id"]
        e_proprietario = r["proprietario_id"] == eu
        e_locatario = r["locatario_id"] == eu

        transicoes = {
            # acao: (quem pode, estados de origem, estado final)
            "aceitar": (e_proprietario, ("pendente",), "aceite"),
            "recusar": (e_proprietario, ("pendente",), "recusada"),
            "cancelar": (e_locatario or e_proprietario, ("pendente", "aceite"), "cancelada"),
            "concluir": (e_proprietario, ("aceite",), "concluida"),
        }
        if acao not in transicoes:
            abort(404)
        pode, origens, destino = transicoes[acao]
        if not pode:
            abort(403)
        if r["estado"] not in origens:
            flash("Esta ação já não é possível para esta reserva.")
            return redirect(url_for("painel"))

        if destino == "concluida":
            concluir_reserva(db, r)
        else:
            db.execute(
                "UPDATE reservas SET estado = ?, atualizado_em = datetime('now') WHERE id = ?",
                (destino, reserva_id),
            )
        db.commit()
        flash(f"Reserva #{reserva_id}: {ESTADOS[destino].lower()}.")
        return redirect(url_for("painel"))

    # ---------------- painel do membro ----------------
    @app.route("/painel")
    @login_obrigatorio
    def painel():
        db = get_db()
        eu = g.membro["id"]
        meus_bens = db.execute(
            "SELECT * FROM bens WHERE proprietario_id = ? ORDER BY criado_em DESC", (eu,)
        ).fetchall()
        recebidas = db.execute(
            "SELECT r.*, b.titulo, m.nome AS locatario FROM reservas r JOIN bens b ON b.id = r.bem_id "
            "JOIN membros m ON m.id = r.locatario_id WHERE b.proprietario_id = ? ORDER BY r.criado_em DESC",
            (eu,),
        ).fetchall()
        feitas = db.execute(
            "SELECT r.*, b.titulo, m.nome AS proprietario FROM reservas r JOIN bens b ON b.id = r.bem_id "
            "JOIN membros m ON m.id = b.proprietario_id WHERE r.locatario_id = ? ORDER BY r.criado_em DESC",
            (eu,),
        ).fetchall()
        movimentos = db.execute(
            "SELECT * FROM movimentos WHERE membro_id = ? ORDER BY id DESC", (eu,)
        ).fetchall()
        saldo = db.execute(
            "SELECT COALESCE(SUM(valor_cents), 0) AS s FROM movimentos WHERE membro_id = ?", (eu,)
        ).fetchone()["s"]
        return render_template("painel.html", meus_bens=meus_bens, recebidas=recebidas, feitas=feitas,
                               movimentos=movimentos, saldo=saldo)

    # ---------------- administração ----------------
    @app.route("/admin", methods=["GET", "POST"])
    @admin_obrigatorio
    def admin():
        db = get_db()
        if request.method == "POST":
            try:
                novos = {}
                for cat in categorias():
                    bp = para_bp(request.form.get(f"min_{cat['nome']}", ""))
                    if not 0 <= bp <= 10000:
                        raise ValueError
                    novos[cat["nome"]] = bp
                nova_nome = request.form.get("nova_categoria", "").strip()
                nova_bp = para_bp(request.form.get("nova_taxa", "")) if nova_nome else None
                if nova_bp is not None and not 0 <= nova_bp <= 10000:
                    raise ValueError
            except ValueError:
                flash("Há uma taxa inválida: usa valores entre 0 e 100.")
            else:
                for nome, bp in novos.items():
                    db.execute("UPDATE categorias SET taxa_min_bp = ? WHERE nome = ?", (bp, nome))
                if nova_nome:
                    db.execute(
                        "INSERT OR IGNORE INTO categorias (nome, taxa_min_bp, ordem) "
                        "VALUES (?, ?, (SELECT COALESCE(MAX(ordem), 0) + 1 FROM categorias))",
                        (nova_nome, nova_bp),
                    )
                db.commit()
                flash("Taxas mínimas atualizadas. Aplicam-se a pedidos novos; os já feitos mantêm a taxa original.")
            return redirect(url_for("admin"))
        saldo_coop = db.execute(
            "SELECT COALESCE(SUM(valor_cents), 0) AS s FROM movimentos WHERE membro_id IS NULL"
        ).fetchone()["s"]
        mov_coop = db.execute(
            "SELECT * FROM movimentos WHERE membro_id IS NULL ORDER BY id DESC LIMIT 100"
        ).fetchall()
        saldos = db.execute(
            "SELECT m.id, m.nome, m.numero_cooperante, COALESCE(SUM(mv.valor_cents), 0) AS saldo "
            "FROM membros m LEFT JOIN movimentos mv ON mv.membro_id = m.id GROUP BY m.id ORDER BY m.nome"
        ).fetchall()
        resumo = db.execute(
            "SELECT estado, COUNT(*) AS n, COALESCE(SUM(total_cents), 0) AS total FROM reservas GROUP BY estado"
        ).fetchall()
        return render_template("admin.html", saldo_coop=saldo_coop, mov_coop=mov_coop, saldos=saldos,
                               resumo=resumo, categorias=categorias())

    return app


if __name__ == "__main__":
    create_app().run(debug=True)
