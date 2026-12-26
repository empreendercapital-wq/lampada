"""Livros, capítulos e cálculo do plano de leitura."""
import calendar
import math
from datetime import date, timedelta

_DADOS = """Gn GEN 50,Êx EXO 40,Lv LEV 27,Nm NUM 36,Dt DEU 34,Js JOS 24,Jz JDG 21,Rt RUT 4,1 Sm 1SA 31,2 Sm 2SA 24,
1 Rs 1KI 22,2 Rs 2KI 25,1 Cr 1CH 29,2 Cr 2CH 36,Ed EZR 10,Ne NEH 13,Et EST 10,Jó JOB 42,Sl PSA 150,Pv PRO 31,Ec ECC 12,
Ct SNG 8,Is ISA 66,Jr JER 52,Lm LAM 5,Ez EZK 48,Dn DAN 12,Os HOS 14,Jl JOL 3,Am AMO 9,Ob OBA 1,Jn JON 4,Mq MIC 7,
Na NAM 3,Hc HAB 3,Sf ZEP 3,Ag HAG 2,Zc ZEC 14,Ml MAL 4,Mt MAT 28,Mc MRK 16,Lc LUK 24,Jo JHN 21,At ACT 28,Rm ROM 16,
1 Co 1CO 16,2 Co 2CO 13,Gl GAL 6,Ef EPH 6,Fp PHP 4,Cl COL 4,1 Ts 1TH 5,2 Ts 2TH 3,1 Tm 1TI 6,2 Tm 2TI 4,Tt TIT 3,
Fm PHM 1,Hb HEB 13,Tg JAS 5,1 Pe 1PE 5,2 Pe 2PE 3,1 Jo 1JN 5,2 Jo 2JN 1,3 Jo 3JN 1,Jd JUD 1,Ap REV 22"""

CAPITULOS = []
for item in _DADOS.replace("\n", "").split(","):
    nome, codigo, qtd = item.rsplit(" ", 2)
    CAPITULOS += [(nome, codigo, n) for n in range(1, int(qtd) + 1)]

TOTAL = len(CAPITULOS)          # 1189
TOTAL_AT = 929
VERSAO_BIBLE_COM = 212          # Almeida Revista e Corrigida


def somar_meses(d, meses):
    ano, mes = divmod(d.month - 1 + meses, 12)
    ano, mes = d.year + ano, mes + 1
    return date(ano, mes, min(d.day, calendar.monthrange(ano, mes)[1]))


def rotulo(inicio, fim):
    grupos = []
    for nome, _, n in CAPITULOS[inicio:fim]:
        if grupos and grupos[-1][0] == nome:
            grupos[-1][2] = n
        else:
            grupos.append([nome, n, n])
    return "; ".join(f"{b} {a}" + (f"–{z}" if z > a else "") for b, a, z in grupos)


def links(inicio, fim):
    return [{"texto": f"{nome} {n}",
             "url": f"https://www.bible.com/bible/{VERSAO_BIBLE_COM}/{cod}.{n}"}
            for nome, cod, n in CAPITULOS[inicio:fim]]


class Agenda:
    """Distribui o que falta (a partir de base_chapter) entre base_date e end_date."""

    def __init__(self, plano):
        self.inicio = date.fromisoformat(plano["start_date"])
        self.base = date.fromisoformat(plano["base_date"])
        self.fim = date.fromisoformat(plano["end_date"])
        self.base_cap = plano["base_chapter"]
        self.feitos = plano["done"]
        self.dias = max(1, (self.fim - self.base).days)

    def limite(self, i):
        return self.base_cap + i * (TOTAL - self.base_cap) // self.dias

    def indice_atual(self):
        """Primeiro dia da agenda que ainda tem capítulo não lido."""
        for i in range(self.dias):
            if self.limite(i + 1) > self.feitos:
                return i
        return self.dias - 1

    def data(self, i):
        return self.base + timedelta(days=i)

    def dias_atrasados(self, hoje):
        passados = min(max((hoje - self.base).days, 0), self.dias)
        return sum(1 for i in range(passados) if self.limite(i + 1) > self.feitos)


def nova_data_final(meses, feitos, hoje):
    """Mantém o ritmo original do plano e empurra a data final."""
    ritmo = TOTAL / (meses * 30.44)
    return hoje + timedelta(days=max(1, math.ceil((TOTAL - feitos) / ritmo)))
