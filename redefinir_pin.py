"""Uso: python redefinir_pin.py 61999998888 4321
Com TURSO_DATABASE_URL e TURSO_AUTH_TOKEN definidos, altera o banco de produção."""
import os
import re
import sys

from werkzeug.security import generate_password_hash

import db

os.environ.setdefault("SECRET_KEY", "linha-de-comando")
from app import telefone_limpo  # noqa: E402

if len(sys.argv) != 3 or not telefone_limpo(sys.argv[1]) or not re.fullmatch(r"[0-9]{4,6}", sys.argv[2]):
    sys.exit(__doc__)
_, n = db.abrir().executar(
    "UPDATE users SET pin_hash=?, attempts=0, locked_until=NULL WHERE phone=?",
    (generate_password_hash(sys.argv[2]), telefone_limpo(sys.argv[1])))
print("PIN alterado." if n else "Telefone não encontrado.")
