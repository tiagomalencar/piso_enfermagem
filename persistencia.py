"""Armazenamento das simulações salvas.

Usa a variável de ambiente ``DATABASE_URL`` (Postgres no Render). Sem ela,
grava num SQLite local em ``simulacoes.db`` — bom para uso local, mas no
Render o disco do serviço web é apagado a cada deploy/reinício.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Integer, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Session


class _Base(DeclarativeBase):
    pass


class Simulacao(_Base):
    __tablename__ = "simulacoes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    nome = Column(String(200), nullable=False)
    descricao = Column(Text, default="")
    autor = Column(String(120), default="")
    criado_em = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    parametros = Column(Text, nullable=False)  # JSON: {"globais":…, "A":…, "B":…}
    resumo = Column(Text, default="{}")  # JSON com indicadores no momento do salvamento
    base_dados = Column(String(200), default="")  # origem + assinatura da base usada


def _url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        return "sqlite:///simulacoes.db"
    # Render entrega "postgres://"; o SQLAlchemy 2 exige "postgresql://"
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


class Repositorio:
    def __init__(self, url: str | None = None):
        self.url = url or _url()
        self.engine = create_engine(self.url, pool_pre_ping=True)
        _Base.metadata.create_all(self.engine)

    @property
    def persistente(self) -> bool:
        return not self.url.startswith("sqlite")

    def salvar(self, nome: str, parametros: dict, resumo: dict, descricao: str = "", autor: str = "", base_dados: str = "") -> int:
        with Session(self.engine) as s:
            sim = Simulacao(
                nome=nome.strip() or "Sem nome",
                descricao=descricao,
                autor=autor,
                parametros=json.dumps(parametros, ensure_ascii=False, default=float),
                resumo=json.dumps(resumo, ensure_ascii=False, default=float),
                base_dados=base_dados,
            )
            s.add(sim)
            s.commit()
            return sim.id

    def listar(self) -> list[dict]:
        with Session(self.engine) as s:
            sims = s.scalars(select(Simulacao).order_by(Simulacao.criado_em.desc())).all()
            return [self._dict(x) for x in sims]

    def obter(self, sim_id: int) -> dict | None:
        with Session(self.engine) as s:
            x = s.get(Simulacao, sim_id)
            return self._dict(x) if x else None

    def excluir(self, sim_id: int) -> None:
        with Session(self.engine) as s:
            x = s.get(Simulacao, sim_id)
            if x:
                s.delete(x)
                s.commit()

    @staticmethod
    def _dict(x: Simulacao) -> dict:
        return {
            "id": x.id,
            "nome": x.nome,
            "descricao": x.descricao or "",
            "autor": x.autor or "",
            "criado_em": x.criado_em,
            "parametros": json.loads(x.parametros),
            "resumo": json.loads(x.resumo or "{}"),
            "base_dados": x.base_dados or "",
        }
