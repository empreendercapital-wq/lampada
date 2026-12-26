import os
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from urllib.parse import quote
from zoneinfo import ZoneInfo

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   send_from_directory, session, url_for)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

import biblia
import db

FUSO = ZoneInfo("America/Sao_Paulo")
PRIMEIRA_VERSAO = 2027


def hoje():
    return datetime.now(FUSO).date()


def telefone_limpo(texto):
    n = re.sub(r"\D", "", texto or "")
    if len(n) > 11 and n.startswith("55"):
        n = n[2:]
    return n if len(n) in (10, 11) else None


def criar_app():
    app = Flask(__name__)
    producao = bool(os.environ.get("TURSO_DATABASE_URL"))
    chave = os.environ.get("SECRET_KEY")
    if producao and not chave:
        raise RuntimeError("Defina a variável SECRET_KEY.")
    app.config.update(SECRET_KEY=chave or "somente-desenvolvimento",
                      PERMANENT_SESSION_LIFETIME=timedelta(days=365),
                      SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=producao)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
    banco = db.abrir()

    @app.context_processor
    def rodape():
        # o ano avança sozinho a cada 1º de janeiro
        return {"versao": max(PRIMEIRA_VERSAO, hoje().year)}

    # ---------- segurança ----------
    @app.before_request
    def preparar():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        if request.method == "POST" and not secrets.compare_digest(
                request.form.get("csrf", "").encode(), session["csrf"].encode()):
            abort(400)
        g.user = None
        if "uid" in session and request.endpoint != "static":
            u = banco.um("SELECT * FROM users WHERE id=?", (session["uid"],))
            # redefinir o PIN encerra as sessões antigas
            if u and u["pin_hash"][-12:] == session.get("v"):
                g.user = u

    def entrar_como(u):
        session.clear()
        session.permanent = True
        session.update(uid=u["id"], v=u["pin_hash"][-12:], csrf=secrets.token_hex(16))

    def logado(f):
        @wraps(f)
        def interno(*a, **k):
            return f(*a, **k) if g.user else redirect(url_for("entrar"))
        return interno

    def plano_ativo():
        return banco.um("SELECT * FROM plans WHERE user_id=? AND active=1 ORDER BY id DESC",
                        (g.user["id"],))

    def com_plano(f):
        @wraps(f)
        @logado
        def interno(*a, **k):
            p = plano_ativo()
            return f(p, *a, **k) if p else redirect(url_for("novo_plano"))
        return interno

    def sequencia():
        dias = {r["day"] for r in banco.todos(
            "SELECT DISTINCT day FROM log WHERE user_id=?", (g.user["id"],))}
        d = hoje()
        if d.isoformat() not in dias:
            d -= timedelta(days=1)
        n = 0
        while d.isoformat() in dias:
            n, d = n + 1, d - timedelta(days=1)
        return n

    # ---------- conta ----------
    @app.route("/entrar", methods=["GET", "POST"])
    def entrar():
        if request.method == "POST":
            fone = telefone_limpo(request.form.get("telefone"))
            u = banco.um("SELECT * FROM users WHERE phone=?", (fone,)) if fone else None
            agora = datetime.now(timezone.utc)
            if u and u["locked_until"] and datetime.fromisoformat(u["locked_until"]) > agora:
                flash("Muitas tentativas. Aguarde 15 minutos.")
            elif u and check_password_hash(u["pin_hash"], request.form.get("pin", "")):
                banco.executar("UPDATE users SET attempts=0, locked_until=NULL WHERE id=?", (u["id"],))
                entrar_como(u)
                return redirect(url_for("inicio"))
            else:
                if u:
                    banco.executar("UPDATE users SET attempts=attempts+1 WHERE id=?", (u["id"],))
                    bloqueio = (agora + timedelta(minutes=15)).isoformat()
                    banco.executar("UPDATE users SET attempts=0, locked_until=? "
                                   "WHERE id=? AND attempts>=5", (bloqueio, u["id"]))
                flash("Telefone ou PIN não conferem.")
        return render_template("entrar.html")

    @app.route("/cadastro", methods=["GET", "POST"])
    def cadastro():
        if request.method == "POST":
            nome = " ".join(request.form.get("nome", "").split())[:60]
            fone = telefone_limpo(request.form.get("telefone"))
            pin = request.form.get("pin", "")
            if not nome:
                flash("Digite seu nome.")
            elif not fone:
                flash("Digite o telefone com DDD.")
            elif not re.fullmatch(r"[0-9]{4,6}", pin):
                flash("O PIN deve ter de 4 a 6 números.")
            elif not request.form.get("consentimento"):
                flash("É preciso marcar a autorização.")
            elif banco.um("SELECT id FROM users WHERE phone=?", (fone,)):
                flash("Este telefone já tem cadastro. Use a tela de entrada.")
            else:
                banco.executar("INSERT INTO users(name,phone,pin_hash,consent_at) VALUES(?,?,?,?)",
                               (nome, fone, generate_password_hash(pin),
                                datetime.now(timezone.utc).isoformat()))
                entrar_como(banco.um("SELECT * FROM users WHERE phone=?", (fone,)))
                return redirect(url_for("novo_plano"))
        return render_template("cadastro.html")

    @app.post("/sair")
    def sair():
        session.clear()
        return redirect(url_for("entrar"))

    @app.post("/excluir-conta")
    @logado
    def excluir_conta():
        if not check_password_hash(g.user["pin_hash"], request.form.get("pin", "")):
            flash("PIN incorreto. A conta não foi excluída.")
            return redirect(url_for("plano"))
        for sql in ("DELETE FROM log WHERE user_id=?", "DELETE FROM plans WHERE user_id=?",
                    "DELETE FROM users WHERE id=?"):
            banco.executar(sql, (g.user["id"],))
        session.clear()
        flash("Conta e dados excluídos.")
        return redirect(url_for("entrar"))

    @app.route("/privacidade")
    def privacidade():
        return render_template("privacidade.html")

    # ---------- plano ----------
    @app.route("/novo-plano", methods=["GET", "POST"])
    @logado
    def novo_plano():
        if request.method == "POST":
            try:
                meses = int(request.form["meses"])
                inicio_ = date.fromisoformat(request.form["inicio"])
            except (KeyError, ValueError):
                meses, inicio_ = 0, None
            if meses not in (6, 12) or abs((inicio_ - hoje()).days) > 730:
                flash("Escolha o plano e uma data de início válida.")
            else:
                banco.executar("UPDATE plans SET active=0 WHERE user_id=?", (g.user["id"],))
                banco.executar(
                    "INSERT INTO plans(user_id,months,start_date,base_date,end_date) VALUES(?,?,?,?,?)",
                    (g.user["id"], meses, inicio_.isoformat(), inicio_.isoformat(),
                     biblia.somar_meses(inicio_, meses).isoformat()))
                return redirect(url_for("inicio"))
        return render_template("novo_plano.html", hoje=hoje().isoformat(), atual=plano_ativo())

    @app.route("/")
    @com_plano
    def inicio(p):
        ag, dia = biblia.Agenda(p), hoje()
        completo = p["done"] >= biblia.TOTAL
        i = ag.indice_atual()
        ate = ag.limite(i + 1)
        ultimo = banco.um("SELECT * FROM log WHERE plan_id=? ORDER BY id DESC", (p["id"],))
        return render_template(
            "hoje.html", aba="hoje", plano=p, completo=completo,
            leitura=biblia.rotulo(p["done"], ate), capitulos=biblia.links(p["done"], ate), ate=ate,
            numero=(ag.data(i) - ag.inicio).days + 1, total_dias=(ag.fim - ag.inicio).days,
            data=ag.data(i), hoje=dia, inicio=ag.inicio, atrasados=ag.dias_atrasados(dia),
            pct=p["done"] * 100 / biblia.TOTAL, total=biblia.TOTAL,
            sequencia=sequencia(), pode_desfazer=bool(ultimo))

    @app.post("/concluir")
    @com_plano
    def concluir(p):
        ag = biblia.Agenda(p)
        ate = ag.limite(ag.indice_atual() + 1)
        # "de" e "ate" vêm da tela: um toque duplo não marca dois dias
        if request.form.get("de") == str(p["done"]) and request.form.get("ate") == str(ate) and ate > p["done"]:
            _, mudou = banco.executar("UPDATE plans SET done=? WHERE id=? AND done=?",
                                      (ate, p["id"], p["done"]))
            if mudou:
                banco.executar("INSERT INTO log(user_id,plan_id,from_ch,to_ch,day) VALUES(?,?,?,?,?)",
                               (g.user["id"], p["id"], p["done"], ate, hoje().isoformat()))
                flash("Leitura registrada! Continue firme.")
        return redirect(url_for("inicio"))

    @app.post("/desfazer")
    @com_plano
    def desfazer(p):
        u = banco.um("SELECT * FROM log WHERE plan_id=? ORDER BY id DESC", (p["id"],))
        if u:
            banco.executar("UPDATE plans SET done=?, base_chapter=MIN(base_chapter,?) WHERE id=?",
                           (u["from_ch"], u["from_ch"], p["id"]))
            banco.executar("DELETE FROM log WHERE id=?", (u["id"],))
            flash("Última marcação desfeita.")
        return redirect(url_for("inicio"))

    @app.post("/recuperar")
    @com_plano
    def recuperar(p):
        ag, dia = biblia.Agenda(p), hoje()
        modo = request.form.get("modo")
        if not ag.dias_atrasados(dia):
            flash("Sua leitura está em dia.")
        elif modo == "redistribuir" and dia < ag.fim:
            banco.executar("UPDATE plans SET base_date=?, base_chapter=done WHERE id=?",
                           (dia.isoformat(), p["id"]))
            flash("Pronto! O que falta foi dividido até a data final.")
        elif modo == "estender":
            fim = biblia.nova_data_final(p["months"], p["done"], dia)
            banco.executar("UPDATE plans SET base_date=?, base_chapter=done, end_date=? WHERE id=?",
                           (dia.isoformat(), fim.isoformat(), p["id"]))
            flash(f"Pronto! Sua nova data final é {fim:%d/%m/%Y}.")
        return redirect(url_for("plano"))

    @app.route("/plano")
    @com_plano
    def plano(p):
        ag, dia = biblia.Agenda(p), hoje()
        i = ag.indice_atual()
        lidos = banco.todos("SELECT * FROM log WHERE plan_id=? ORDER BY id DESC LIMIT 3", (p["id"],))
        dias = [{"data": date.fromisoformat(r["day"]), "texto": biblia.rotulo(r["from_ch"], r["to_ch"]),
                 "lido": True} for r in reversed(lidos)]
        if p["done"] < biblia.TOTAL:
            for j in range(i, min(ag.dias, i + 7)):
                de, ate = max(ag.limite(j), p["done"]), ag.limite(j + 1)
                dias.append({"data": ag.data(j), "texto": biblia.rotulo(de, ate), "lido": False})
        at, nt = min(p["done"], biblia.TOTAL_AT), max(0, p["done"] - biblia.TOTAL_AT)
        return render_template(
            "plano.html", aba="plano", plano=p, fim=ag.fim, dias=dias,
            atrasados=ag.dias_atrasados(dia), pode_redistribuir=dia < ag.fim,
            barras=[("Antigo Testamento", at, biblia.TOTAL_AT),
                    ("Novo Testamento", nt, biblia.TOTAL - biblia.TOTAL_AT)])

    # ---------- igreja ----------
    @app.route("/igreja")
    @logado
    def igreja():
        desde = (hoje() - timedelta(days=6)).isoformat()
        membros = banco.um("SELECT COUNT(*) AS n FROM users")["n"]
        semana = banco.um("SELECT COUNT(DISTINCT user_id) AS n FROM log WHERE day>=?", (desde,))["n"]
        caps = banco.um("SELECT COALESCE(SUM(to_ch-from_ch),0) AS n FROM log")["n"]
        convite = f"Vamos ler a Bíblia juntos! {url_for('cadastro', _external=True)}"
        return render_template("igreja.html", aba="igreja", membros=membros, semana=semana,
                               capitulos=f"{caps:,}".replace(",", "."),
                               whatsapp="https://wa.me/?text=" + quote(convite))

    @app.route("/saude")
    def saude():
        """Endereço leve para o monitor (UptimeRobot); não consulta o banco."""
        return "ok"

    @app.route("/sw.js")
    def service_worker():
        return send_from_directory(app.static_folder, "sw.js", max_age=0)

    return app


app = criar_app()

if __name__ == "__main__":
    app.run(debug=True)
