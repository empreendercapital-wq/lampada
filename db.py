"""SQLite local no desenvolvimento; Turso (API HTTP) em produção."""
import os
import sqlite3

import requests

ESQUEMA = [
    """CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, phone TEXT NOT NULL UNIQUE,
        pin_hash TEXT NOT NULL, consent_at TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0, locked_until TEXT)""",
    """CREATE TABLE IF NOT EXISTS plans(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, months INTEGER NOT NULL,
        start_date TEXT NOT NULL, base_date TEXT NOT NULL, end_date TEXT NOT NULL,
        base_chapter INTEGER NOT NULL DEFAULT 0, done INTEGER NOT NULL DEFAULT 0,
        active INTEGER NOT NULL DEFAULT 1)""",
    """CREATE TABLE IF NOT EXISTS log(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, plan_id INTEGER NOT NULL,
        from_ch INTEGER NOT NULL, to_ch INTEGER NOT NULL, day TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS log_user ON log(user_id, day)",
]


class Banco:
    def __init__(self, url=None, token=None, arquivo="lampada.db"):
        self.url = url.replace("libsql://", "https://").rstrip("/") if url else None
        self.token = token
        self.arquivo = arquivo
        for sql in ESQUEMA:
            self.executar(sql)

    def executar(self, sql, args=()):
        """Retorna (linhas como dicionários, quantidade de linhas alteradas)."""
        return self._turso(sql, args) if self.url else self._sqlite(sql, args)

    def todos(self, sql, args=()):
        return self.executar(sql, args)[0]

    def um(self, sql, args=()):
        linhas = self.todos(sql, args)
        return linhas[0] if linhas else None

    def _sqlite(self, sql, args):
        con = sqlite3.connect(self.arquivo, timeout=10)
        con.row_factory = sqlite3.Row
        try:
            with con:
                cur = con.execute(sql, args)
                return [dict(r) for r in cur.fetchall()], cur.rowcount
        finally:
            con.close()

    def _turso(self, sql, args):
        def valor(v):
            if v is None:
                return {"type": "null"}
            if isinstance(v, int):
                return {"type": "integer", "value": str(v)}
            return {"type": "text", "value": str(v)}

        corpo = {"requests": [
            {"type": "execute", "stmt": {"sql": sql, "args": [valor(a) for a in args]}},
            {"type": "close"}]}
        resp = requests.post(f"{self.url}/v2/pipeline", json=corpo, timeout=15,
                             headers={"Authorization": f"Bearer {self.token}"})
        resp.raise_for_status()
        primeiro = resp.json()["results"][0]
        if primeiro["type"] != "ok":
            raise RuntimeError(primeiro["error"]["message"])
        res = primeiro["response"]["result"]
        nomes = [c["name"] for c in res["cols"]]

        def ler(c):
            if c["type"] == "null":
                return None
            return int(c["value"]) if c["type"] == "integer" else c["value"]

        return ([dict(zip(nomes, map(ler, linha))) for linha in res["rows"]],
                res["affected_row_count"])


def abrir():
    return Banco(os.environ.get("TURSO_DATABASE_URL"), os.environ.get("TURSO_AUTH_TOKEN"),
                 os.environ.get("SQLITE_FILE", "lampada.db"))
