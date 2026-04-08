"""
app/database.py — Camada de banco de dados SQLite
"""

import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from .config import settings

DB_PATH = Path(settings.DB_PATH)


class Database:
    def __init__(self):
        self._local = threading.local()
        self._startup_time = datetime.now()
        self._init_schema()
        self._init_registros_schema()

    def _conn(self) -> sqlite3.Connection:
        if not hasattr(self._local, "conn") or self._local.conn is None:
            self._local.conn = sqlite3.connect(
                DB_PATH, check_same_thread=False, detect_types=sqlite3.PARSE_DECLTYPES
            )
            self._local.conn.row_factory = sqlite3.Row
            self._local.conn.execute("PRAGMA journal_mode=WAL")
            self._local.conn.execute("PRAGMA synchronous=NORMAL")
            self._local.conn.execute("PRAGMA foreign_keys=ON")
            self._local.conn.execute("PRAGMA temp_store=MEMORY")
            self._local.conn.execute("PRAGMA cache_size=-20000")
            self._local.conn.execute("PRAGMA busy_timeout=5000")
        return self._local.conn

    def _init_schema(self):
        c = self._conn()
        c.executescript("""
            CREATE TABLE IF NOT EXISTS leituras (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp   TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now','localtime')),
                temp        REAL    NOT NULL,
                ph          REAL    NOT NULL DEFAULT 0,
                rssi        INTEGER NOT NULL DEFAULT 0
            );

            CREATE INDEX IF NOT EXISTS idx_leituras_ts ON leituras(timestamp);

            CREATE TABLE IF NOT EXISTS alert_config (
                id       INTEGER PRIMARY KEY CHECK (id = 1),
                enabled  INTEGER NOT NULL DEFAULT 1,
                temp_min REAL,
                temp_max REAL,
                ph_min   REAL,
                ph_max   REAL
            );

            INSERT OR IGNORE INTO alert_config (id, enabled, temp_min, temp_max)
            VALUES (1, 1, 0.0, 50.0);

            CREATE TABLE IF NOT EXISTS alert_history (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now','localtime')),
                tipo      TEXT NOT NULL,
                valor     REAL NOT NULL,
                limite    REAL NOT NULL,
                mensagem  TEXT NOT NULL
            );
        """)
        c.commit()

    # ── Leituras ──────────────────────────────────────────────────────────────

    def insert_reading(self, temp: float, ph: float, rssi: int) -> dict:
        c = self._conn()
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur = c.execute(
            "INSERT INTO leituras (timestamp, temp, ph, rssi) VALUES (?, ?, ?, ?)",
            (ts, temp, ph, rssi),
        )
        c.commit()
        return {"id": cur.lastrowid, "timestamp": ts, "temp": temp, "ph": ph, "rssi": rssi}

    def get_readings(self, limit: int = 200, hours: Optional[int] = None) -> list[dict]:
        c = self._conn()
        if hours:
            since = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
            rows = c.execute(
                "SELECT id, timestamp, temp, ph, rssi FROM leituras "
                "WHERE timestamp >= ? ORDER BY timestamp DESC LIMIT ?",
                (since, limit),
            ).fetchall()
        else:
            rows = c.execute(
                "SELECT id, timestamp, temp, ph, rssi FROM leituras "
                "ORDER BY timestamp DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def get_latest(self) -> Optional[dict]:
        row = self._conn().execute(
            "SELECT id, timestamp, temp, ph, rssi FROM leituras ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None

    def count_readings(self) -> int:
        return self._conn().execute("SELECT COUNT(*) FROM leituras").fetchone()[0]

    def get_stats(self, hours: int = 24) -> dict:
        since = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
        row = self._conn().execute("""
            SELECT
                COUNT(*)        AS total,
                ROUND(AVG(temp),2)  AS temp_avg,
                ROUND(MIN(temp),2)  AS temp_min,
                ROUND(MAX(temp),2)  AS temp_max,
                ROUND(AVG(ph),4)    AS ph_avg,
                ROUND(MIN(ph),4)    AS ph_min,
                ROUND(MAX(ph),4)    AS ph_max,
                ROUND(AVG(rssi),1)  AS rssi_avg
            FROM leituras WHERE timestamp >= ?
        """, (since,)).fetchone()
        return dict(row) if row else {}

    def get_uptime(self) -> str:
        delta = datetime.now() - self._startup_time
        h, rem = divmod(int(delta.total_seconds()), 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    # ── Alertas ───────────────────────────────────────────────────────────────

    def get_alert_config(self) -> dict:
        row = self._conn().execute("SELECT * FROM alert_config WHERE id=1").fetchone()
        return dict(row) if row else {}

    def save_alert_config(self, temp_min, temp_max, ph_min, ph_max, enabled=True):
        c = self._conn()
        c.execute("""
            UPDATE alert_config SET enabled=?, temp_min=?, temp_max=?, ph_min=?, ph_max=?
            WHERE id=1
        """, (int(enabled), temp_min, temp_max, ph_min, ph_max))
        c.commit()

    def check_alerts(self, temp: float, ph: float) -> list[dict]:
        cfg = self.get_alert_config()
        if not cfg.get("enabled"):
            return []

        triggered = []
        checks = [
            ("temp_min", "TEMP_BAIXA", temp, cfg.get("temp_min"), f"Temperatura {temp:.1f}°C abaixo do mínimo ({cfg.get('temp_min')}°C)"),
            ("temp_max", "TEMP_ALTA",  temp, cfg.get("temp_max"), f"Temperatura {temp:.1f}°C acima do máximo ({cfg.get('temp_max')}°C)"),
            ("ph_min",   "PH_BAIXO",   ph,   cfg.get("ph_min"),   f"pH {ph:.2f} abaixo do mínimo ({cfg.get('ph_min')})"),
            ("ph_max",   "PH_ALTO",    ph,   cfg.get("ph_max"),   f"pH {ph:.2f} acima do máximo ({cfg.get('ph_max')})"),
        ]

        c = self._conn()
        for key, tipo, valor, limite, msg in checks:
            if limite is None:
                continue
            triggered_flag = (
                ("min" in key and valor < limite) or
                ("max" in key and valor > limite)
            )
            if triggered_flag:
                c.execute(
                    "INSERT INTO alert_history (tipo, valor, limite, mensagem) VALUES (?,?,?,?)",
                    (tipo, valor, limite, msg)
                )
                triggered.append({"tipo": tipo, "mensagem": msg})

        if triggered:
            c.commit()
        return triggered

    def get_alert_history(self, limit: int = 50) -> list[dict]:
        rows = self._conn().execute(
            "SELECT id, timestamp, tipo, valor, limite, mensagem FROM alert_history "
            "ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    def clear_alert_history(self):
        c = self._conn()
        c.execute("DELETE FROM alert_history")
        c.commit()

    # ══════════════════════════════════════════════════════════════════════════
    # REGISTROS MANUAIS
    # ══════════════════════════════════════════════════════════════════════════

    def _init_registros_schema(self):
        """Cria as tabelas de registros manuais se ainda não existirem.
        Chamado separadamente para não quebrar bancos existentes."""
        c = self._conn()
        c.executescript("""
            -- Parâmetros configuráveis pela técnica
            CREATE TABLE IF NOT EXISTS parametros (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                nome      TEXT    NOT NULL UNIQUE,
                unidade   TEXT    NOT NULL DEFAULT '',
                descricao TEXT    NOT NULL DEFAULT '',
                ativo     INTEGER NOT NULL DEFAULT 1,
                ordem     INTEGER NOT NULL DEFAULT 0
            );

            -- Sessões de coleta (um registro = uma rodada de medições)
            CREATE TABLE IF NOT EXISTS registros (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S','now','localtime')),
                responsavel  TEXT    NOT NULL DEFAULT '',
                observacao   TEXT    NOT NULL DEFAULT ''
            );

            -- Valores individuais de cada parâmetro em cada sessão
            CREATE TABLE IF NOT EXISTS registro_valores (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                registro_id  INTEGER NOT NULL REFERENCES registros(id) ON DELETE CASCADE,
                parametro_id INTEGER NOT NULL REFERENCES parametros(id),
                valor        REAL    NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_reg_ts
                ON registros(timestamp);
            CREATE INDEX IF NOT EXISTS idx_regval_reg
                ON registro_valores(registro_id);
        """)
        c.commit()
        self._seed_parametros()

    def _seed_parametros(self):
        """Insere os parâmetros base caso ainda não existam."""
        base = [
            ("pH",                     "",        "Potencial hidrogeniônico",          1),
            ("Condutividade elétrica",  "µS/cm",  "Condutividade da amostra",          2),
            ("Sólidos totais (TDS)",    "mg/L",   "Total de sólidos dissolvidos",      3),
            ("Turbidez",                "NTU",    "Turbidez da amostra",               4),
            ("Cloro residual",          "mg/L",   "Cloro residual livre",              5),
            ("Temperatura manual",      "°C",     "Temperatura aferida manualmente",   6),
        ]
        c = self._conn()
        for nome, unidade, descricao, ordem in base:
            c.execute("""
                INSERT OR IGNORE INTO parametros (nome, unidade, descricao, ordem)
                VALUES (?, ?, ?, ?)
            """, (nome, unidade, descricao, ordem))
        c.commit()

    # ── Parâmetros ────────────────────────────────────────────────────────────

    def get_parametros(self, apenas_ativos: bool = False) -> list[dict]:
        q = "SELECT * FROM parametros"
        if apenas_ativos:
            q += " WHERE ativo = 1"
        q += " ORDER BY ordem, id"
        return [dict(r) for r in self._conn().execute(q).fetchall()]

    def create_parametro(self, nome: str, unidade: str, descricao: str) -> dict:
        c = self._conn()
        ordem = (c.execute("SELECT COALESCE(MAX(ordem),0)+1 FROM parametros").fetchone()[0])
        cur = c.execute(
            "INSERT INTO parametros (nome, unidade, descricao, ordem) VALUES (?,?,?,?)",
            (nome.strip(), unidade.strip(), descricao.strip(), ordem)
        )
        c.commit()
        return dict(c.execute("SELECT * FROM parametros WHERE id=?", (cur.lastrowid,)).fetchone())

    def update_parametro(self, pid: int, nome: str, unidade: str,
                          descricao: str, ativo: bool) -> dict:
        c = self._conn()
        c.execute("""
            UPDATE parametros SET nome=?, unidade=?, descricao=?, ativo=?
            WHERE id=?
        """, (nome.strip(), unidade.strip(), descricao.strip(), int(ativo), pid))
        c.commit()
        return dict(c.execute("SELECT * FROM parametros WHERE id=?", (pid,)).fetchone())

    def delete_parametro(self, pid: int):
        """Desativa em vez de deletar para preservar histórico."""
        c = self._conn()
        c.execute("UPDATE parametros SET ativo=0 WHERE id=?", (pid,))
        c.commit()

    # ── Registros ─────────────────────────────────────────────────────────────

    def create_registro(self, responsavel: str, observacao: str,
                         valores: list[dict]) -> dict:
        """
        valores = [{"parametro_id": int, "valor": float}, ...]
        """
        c = self._conn()
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur = c.execute(
            "INSERT INTO registros (timestamp, responsavel, observacao) VALUES (?,?,?)",
            (ts, responsavel.strip(), observacao.strip())
        )
        rid = cur.lastrowid
        for v in valores:
            c.execute(
                "INSERT INTO registro_valores (registro_id, parametro_id, valor) VALUES (?,?,?)",
                (rid, int(v["parametro_id"]), float(v["valor"]))
            )
        c.commit()
        return self._get_registro_completo(rid)

    def get_registros(self, limit: int = 100, hours: int = None) -> list[dict]:
        c = self._conn()
        if hours:
            since = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
            rows = c.execute(
                "SELECT id FROM registros WHERE timestamp >= ? ORDER BY timestamp DESC LIMIT ?",
                (since, limit)
            ).fetchall()
        else:
            rows = c.execute(
                "SELECT id FROM registros ORDER BY timestamp DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._get_registro_completo(r["id"]) for r in rows]

    def _get_registro_completo(self, rid: int) -> dict:
        c = self._conn()
        reg = dict(c.execute("SELECT * FROM registros WHERE id=?", (rid,)).fetchone())
        valores = c.execute("""
            SELECT rv.id, rv.valor, p.id AS parametro_id,
                   p.nome, p.unidade
            FROM registro_valores rv
            JOIN parametros p ON p.id = rv.parametro_id
            WHERE rv.registro_id = ?
            ORDER BY p.ordem, p.id
        """, (rid,)).fetchall()
        reg["valores"] = [dict(v) for v in valores]
        return reg

    def delete_registro(self, rid: int):
        c = self._conn()
        c.execute("DELETE FROM registros WHERE id=?", (rid,))
        c.commit()

    def export_registros_csv(self, hours: int = None) -> list[list]:
        """Retorna dados prontos para csv.writer — formato wide (uma coluna por parâmetro)."""
        registros = self.get_registros(limit=100000, hours=hours)
        if not registros:
            return []

        # descobre todas as colunas de parâmetros presentes
        param_cols = []
        seen = set()
        for reg in registros:
            for v in reg["valores"]:
                key = (v["parametro_id"], v["nome"], v["unidade"])
                if key not in seen:
                    seen.add(key)
                    param_cols.append(key)
        param_cols.sort(key=lambda x: x[0])

        header = ["id", "timestamp", "responsavel", "observacao"] + \
                 [f"{n} ({u})" if u else n for _, n, u in param_cols]
        rows = [header]

        for reg in registros:
            val_map = {v["parametro_id"]: v["valor"] for v in reg["valores"]}
            row = [
                reg["id"], reg["timestamp"],
                reg["responsavel"], reg["observacao"]
            ] + [val_map.get(pid, "") for pid, _, _ in param_cols]
            rows.append(row)

        return rows
