"""Transactional local capture with an explicit one-way sync to CourtEdge Postgres."""
import os
from contextlib import contextmanager, closing
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parent
SCHEMA = (ROOT/'schema.sql').read_text()
DB = ROOT/'output/courtedge.sqlite3'
TABLES = ('matches','points','clips','labels','rallies','shots','tracks','segments','books','comparisons','candles')


def connect(path=DB):
    path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=30)
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA journal_mode=WAL')
    db.executescript(SCHEMA)
    db.row_factory=sqlite3.Row
    return db


@contextmanager
def session(path=DB):
    with closing(connect(path)) as db, db:
        yield db


def put(db, table, values):
    if table not in TABLES:
        raise ValueError('Unknown table')
    columns=[r[1] for r in db.execute(f'PRAGMA table_info({table})')]
    marks=','.join('?' for _ in columns)
    updates=','.join(f'{c}=excluded.{c}' for c in columns[1:])
    db.executemany(f'INSERT INTO {table} VALUES({marks}) ON CONFLICT(id) DO UPDATE SET {updates}',values)


def sync():
    import psycopg
    url=os.getenv('COURTEDGE_DATABASE_URL')
    if not url and (ROOT/'.env').exists():
        url=next((x.split('=',1)[1] for x in (ROOT/'.env').read_text().splitlines()
                  if x.startswith('COURTEDGE_DATABASE_URL=')),None)
    if not url:
        raise RuntimeError('Set COURTEDGE_DATABASE_URL for the private Postgres project')
    with session() as db, psycopg.connect(url,connect_timeout=15,sslmode='require') as conn:
        db.execute('BEGIN')
        conn.execute('CREATE SCHEMA IF NOT EXISTS courtedge')
        conn.execute('SET LOCAL search_path=courtedge')
        conn.execute(SCHEMA)
        for t in TABLES:
            rows=db.execute(f'SELECT * FROM {t}')
            cols=[col[0] for col in rows.description]
            conn.execute(f'CREATE TEMP TABLE stage_{t} (LIKE {t}) ON COMMIT DROP')
            with conn.cursor().copy(f'COPY stage_{t} FROM STDIN') as stream:
                for record in rows:
                    stream.write_row(tuple(record))
            fields=','.join(cols[1:])
            changes=','.join('excluded.'+c for c in cols[1:])
            conn.execute(f'INSERT INTO {t} SELECT * FROM stage_{t} ON CONFLICT(id) DO UPDATE SET ({fields})=({changes}) '
                         f'WHERE {t} IS DISTINCT FROM excluded')
            count=conn.execute(f'SELECT count(*) FROM {t}').fetchone()[0]
            print(t,count,flush=True)


if __name__=='__main__':
    sync()
