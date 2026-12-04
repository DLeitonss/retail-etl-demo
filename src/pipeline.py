"""Reproducible ETL demonstration with fictional CSV and XLSX exports."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import sqlite3
import sys
import time
import uuid
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from openpyxl import Workbook, load_workbook

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = ['transaction_id', 'line_no', 'sale_date', 'store_id', 'sku', 'quantity', 'unit_price_cents']
SPECS = {
 'alpha': dict(extension='.csv', delimiter=',', fields=['transaction_id','line_no','sale_date','store','sku','qty','unit_price']),
 'beta': dict(extension='.csv', delimiter=';', fields=['comprobante','linea','fecha','sucursal','articulo','cantidad','precio']),
 'gamma': dict(extension='.xlsx', fields=['Venta','Linea','Fecha','Punto','Codigo','Unidades','PrecioCRC']),
}


class SchemaError(ValueError):
    """Fatal input contract violation: no batch is committed."""


class RowError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def emit_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator='\n')
        writer.writeheader()
        for row in rows:
            # Neutralize spreadsheet formulas in free-text exported fields.
            safe = {k: "'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v
                    for k,v in row.items()}
            writer.writerow(safe)


def alias(source: str, kind: str, number: int) -> str:
    if kind=='store':
        return {'alpha':f'A-{number}', 'beta':f'Local B{number:02}', 'gamma':f'C{number:02}'}[source]
    return {'alpha':f'A{number:03}', 'beta':f'ART-{number:03}', 'gamma':f'EQ{number:03}'}[source]


def make_sample(directory: Path, seed: int = 2026) -> None:
    """Create three independent fictional exports; refuse to overwrite files."""
    directory.mkdir(parents=True, exist_ok=True)
    targets = [directory/f'{source}_sales{spec["extension"]}' for source,spec in SPECS.items()]
    if any(p.exists() for p in targets):
        raise FileExistsError('Sample targets already exist; choose a new directory')
    rng = random.Random(seed)
    for source,spec in SPECS.items():
        records = []
        for ticket in range(1,21):
            for line in (1,2):
                when = date(2026,10,1)+timedelta(days=ticket%14)
                cents = rng.choice([799900,1299900,1999900,3499950])
                price = f'{Decimal(cents)/100:.2f}'
                if source=='beta':
                    price = '₡'+f'{cents/100:,.2f}'.replace(',','_').replace('.',',').replace('_','.')
                if source=='gamma':
                    price = cents/100
                values = [f'T{ticket:03}',line,
                          when.strftime('%d/%m/%Y') if source=='beta' else
                          datetime.combine(when,datetime.min.time()) if source=='gamma' else when.isoformat(),
                          alias(source,'store',(ticket-1)%6+1),
                          alias(source,'sku',(ticket+line-2)%10+1),rng.randint(1,4),price]
                records.append(dict(zip(spec['fields'],values)))
        records.append(dict(records[0]))  # Identical row within a file.
        invalid=dict(records[2]); invalid[spec['fields'][0]]=f'BAD-QTY-{source}'
        invalid[spec['fields'][5]]=-1; records.append(invalid)
        last=dict(records[3])
        if source=='alpha':
            last=dict(records[0]);last['unit_price']='1.00'  # Conflicting key, not a correction.
        elif source=='beta':
            last['comprobante']='BAD-SKU';last['articulo']='UNKNOWN'
        else:
            last['Venta']='BAD-DATE';last['Fecha']='2026-02-30'
        records.append(last)
        path=directory/f'{source}_sales{spec["extension"]}'
        if source=='gamma':
            wb=Workbook();ws=wb.active;ws.title='Ventas';ws.append(spec['fields'])
            for row in records:ws.append([row[f] for f in spec['fields']])
            wb.save(path);wb.close()
        else:
            with path.open('w',newline='',encoding='utf-8') as handle:
                writer=csv.DictWriter(handle,fieldnames=spec['fields'],delimiter=spec['delimiter'],lineterminator='\n')
                writer.writeheader();writer.writerows(records)


def read_exports(directory: Path) -> list[dict]:
    """Inspect every schema before opening the warehouse for writes."""
    if not directory.is_dir():raise SchemaError('Input directory does not exist')
    files=sorted(p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in ('.csv','.xlsx'))
    if not files:raise SchemaError('No supported input files')
    result=[]
    for path in files:
        source=path.stem.split('_',1)[0]
        spec=SPECS.get(source)
        if not spec or path.suffix.lower()!=spec['extension']:
            raise SchemaError(f'Unknown source or extension: {path.name}')
        records=[]
        if path.suffix.lower()=='.xlsx':
            wb=load_workbook(path,read_only=True,data_only=False)
            try:
                if 'Ventas' not in wb.sheetnames:raise SchemaError(f'{path.name}: missing Ventas sheet')
                rows=iter(wb['Ventas'].iter_rows()); header=[c.value for c in next(rows,[])]
                for number,cells in enumerate(rows,2):
                    records.append((number,[c.value for c in cells],any(c.data_type=='f' for c in cells)))
            finally:wb.close()
        else:
            with path.open(newline='',encoding='utf-8-sig') as handle:
                reader=csv.reader(handle,delimiter=spec['delimiter']);header=next(reader,[])
                for number,values in enumerate(reader,2):records.append((number,values,False))
        if len(header)!=len(set(header)) or set(header)!=set(spec['fields']):
            raise SchemaError(f'{path.name}: expected columns {spec["fields"]}; received {header}')
        if not records:raise SchemaError(f'{path.name}: empty export')
        for number,values,formula in records:
            result.append(dict(source=source,source_file=path.name,source_row=number,
                               raw=dict(zip(header,values)),bad_shape=len(values)!=len(header),formula=formula))
    return result


def integer(value, code: str, maximum: int = 1_000_000) -> int:
    if isinstance(value,bool) or not re.fullmatch(r'\d+',str(value).strip()):raise RowError(code)
    number=int(value)
    if not 0<number<=maximum:raise RowError(code)
    return number


def normalize(item: dict) -> dict:
    if item['bad_shape']:raise RowError('row_shape_invalid')
    if item['formula']:raise RowError('formula_not_supported')
    source=item['source'];raw=item['raw'];fields=SPECS[source]['fields']
    values=[raw[f] for f in fields]
    if any(v is None or str(v).strip()=='' for v in values):raise RowError('required_field')
    transaction=str(values[0]).strip()
    if len(transaction)>100:raise RowError('transaction_id_invalid')
    line=integer(values[1],'line_invalid')
    try:
        value=values[2]
        if isinstance(value,datetime):day=value.date()
        elif isinstance(value,date):day=value
        elif source=='beta':day=datetime.strptime(str(value),'%d/%m/%Y').date()
        else:
            day=date.fromisoformat(str(value))
            if str(value)!=day.isoformat():raise ValueError('Non-canonical date')
    except (ValueError,TypeError):raise RowError('date_invalid') from None
    stores={alias(source,'store',i):f'S{i:03}' for i in range(1,7)}
    products={alias(source,'sku',i):f'P{i:03}' for i in range(1,11)}
    store=stores.get(str(values[3]).strip());sku=products.get(str(values[4]).strip())
    if not store:raise RowError('unknown_store')
    if not sku:raise RowError('unknown_sku')
    quantity=integer(values[5],'quantity_invalid')
    text=str(values[6]).strip()
    if source=='beta':
        text=text.removeprefix('₡').strip()
        if not re.fullmatch(r'(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?',text):raise RowError('price_invalid')
        text=text.replace('.','').replace(',','.')
    elif not re.fullmatch(r'\d+(?:\.\d{1,2})?',text):raise RowError('price_invalid')
    try:
        amount=Decimal(text)
        if not amount.is_finite() or amount<0 or amount>10_000_000:raise RowError('price_invalid')
        cents=int(amount*100)
    except (InvalidOperation,ValueError):raise RowError('price_invalid') from None
    return dict(source=source,transaction_id=transaction,line_no=line,sale_date=day.isoformat(),
                store_id=store,sku=sku,quantity=quantity,unit_price_cents=cents)


SCHEMA='''
CREATE TABLE IF NOT EXISTS runs(
 run_id TEXT PRIMARY KEY, started_utc TEXT NOT NULL, inserted INTEGER NOT NULL,
 unchanged INTEGER NOT NULL, duplicates INTEGER NOT NULL, rejected INTEGER NOT NULL,
 input_rows INTEGER NOT NULL, elapsed_seconds REAL NOT NULL);
CREATE TABLE IF NOT EXISTS facts(
 source TEXT NOT NULL, transaction_id TEXT NOT NULL, line_no INTEGER NOT NULL,
 sale_date TEXT NOT NULL, store_id TEXT NOT NULL, sku TEXT NOT NULL,
 quantity INTEGER NOT NULL CHECK(quantity>0), unit_price_cents INTEGER NOT NULL CHECK(unit_price_cents>=0),
 payload_hash TEXT NOT NULL, first_seen_run TEXT NOT NULL REFERENCES runs(run_id),
 source_file TEXT NOT NULL, source_row INTEGER NOT NULL,
 PRIMARY KEY(source,transaction_id,line_no));
CREATE TABLE IF NOT EXISTS row_audit(
 run_id TEXT NOT NULL REFERENCES runs(run_id), source TEXT NOT NULL,
 source_file TEXT NOT NULL, source_row INTEGER NOT NULL, outcome TEXT NOT NULL,
 reason TEXT, transaction_id TEXT, line_no INTEGER,
 PRIMARY KEY(run_id,source_file,source_row));
CREATE VIEW IF NOT EXISTS store_sales AS
 SELECT store_id,COUNT(*) AS sale_lines,SUM(quantity) AS units,
 SUM(quantity*unit_price_cents) AS revenue_cents FROM facts GROUP BY store_id;
'''


def publish_reports(connection: sqlite3.Connection, reports: Path) -> None:
    """Export only after the database transaction has committed."""
    connection.row_factory=sqlite3.Row
    runs=[dict(r) for r in connection.execute('SELECT * FROM runs ORDER BY started_utc,run_id')]
    summaries=[]
    for run in runs:
        source_summary=[dict(r) for r in connection.execute('''
          SELECT source,outcome,COUNT(*) AS rows FROM row_audit WHERE run_id=? GROUP BY source,outcome
        ''',(run['run_id'],))]
        rejected=[dict(r) for r in connection.execute('''
          SELECT source,source_file,source_row,reason,transaction_id,line_no
          FROM row_audit WHERE run_id=? AND outcome='rejected' ORDER BY source_file,source_row
        ''',(run['run_id'],))]
        summaries.append(dict(**run,by_source=source_summary,quarantine=rejected))
    totals=dict(connection.execute('SELECT COUNT(*) AS lines,SUM(quantity) AS units,SUM(quantity*unit_price_cents) AS revenue_cents FROM facts').fetchone())
    payload=dict(synthetic=True,runs=summaries,warehouse=totals)
    reports.mkdir(parents=True,exist_ok=True)
    text=json.dumps(payload,ensure_ascii=False,indent=2)+'\n'
    (reports/'quality.json').write_text(text,encoding='utf-8')
    template=(ROOT/'src/report.html').read_text(encoding='utf-8')
    embedded=json.dumps(payload,ensure_ascii=False).replace('<','\\u003c')
    (reports/'quality.html').write_text(template.replace('__PAYLOAD__',embedded),encoding='utf-8')
    reject_fields=['source','source_file','source_row','reason','transaction_id','line_no']
    emit_csv(reports/'quarantine.csv',reject_fields,summaries[-1]['quarantine'])
    sales=[dict(r) for r in connection.execute('SELECT * FROM store_sales ORDER BY store_id')]
    emit_csv(reports/'store_sales.csv',['store_id','sale_lines','units','revenue_cents'],sales)


def run(directory: Path, database: Path, reports: Path) -> dict:
    started=time.perf_counter();started_utc=datetime.now(timezone.utc).isoformat();run_id=str(uuid.uuid4())
    if reports.resolve().is_relative_to(directory.resolve()):
        raise SchemaError('Reports directory must be outside the input directory')
    items=read_exports(directory)  # Fatal schema failures leave the warehouse untouched.
    database.parent.mkdir(parents=True,exist_ok=True)
    connection=sqlite3.connect(database)
    stats=Counter(inserted=0,unchanged=0,duplicates=0,rejected=0)
    seen={}
    try:
        connection.execute('PRAGMA foreign_keys=ON');connection.executescript(SCHEMA)
        with connection:
            connection.execute('INSERT INTO runs VALUES(?,?,?,?,?,?,?,?)',(run_id,started_utc,0,0,0,0,len(items),0.0))
            for item in items:
                record=None;reason=None
                try:
                    record=normalize(item)
                    key=tuple(record[k] for k in ('source','transaction_id','line_no'))
                    digest=hashlib.sha256(json.dumps(record,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                    if key in seen:
                        if seen[key]!=digest:raise RowError('conflicting_key')
                        outcome='duplicates'
                    else:
                        seen[key]=digest
                        old=connection.execute('SELECT payload_hash FROM facts WHERE source=? AND transaction_id=? AND line_no=?',key).fetchone()
                        if old:
                            if old[0]!=digest:raise RowError('conflicting_key')
                            outcome='unchanged'
                        else:
                            connection.execute('INSERT INTO facts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                             tuple(record[k] for k in ['source']+CANONICAL)+(digest,run_id,item['source_file'],item['source_row']))
                            outcome='inserted'
                except RowError as error:
                    outcome='rejected';reason=error.code
                stats[outcome]+=1
                connection.execute('INSERT INTO row_audit VALUES(?,?,?,?,?,?,?,?)',
                 (run_id,item['source'],item['source_file'],item['source_row'],outcome,reason,
                  record['transaction_id'] if record else None,record['line_no'] if record else None))
            if sum(stats.values())!=len(items):raise RuntimeError('Rows do not reconcile')
            elapsed=round(time.perf_counter()-started,6)
            connection.execute('UPDATE runs SET inserted=?,unchanged=?,duplicates=?,rejected=?,elapsed_seconds=? WHERE run_id=?',
                               (stats['inserted'],stats['unchanged'],stats['duplicates'],stats['rejected'],elapsed,run_id))
        # Files and SQLite are separate resources. A report failure does not undo a committed load.
        try:publish_reports(connection,reports)
        except OSError as error:raise RuntimeError(f'Warehouse committed; report export failed: {type(error).__name__}') from error
    finally:connection.close()
    return dict(run_id=run_id,input_rows=len(items),**stats,elapsed_seconds=elapsed)


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__);commands=parser.add_subparsers(dest='command',required=True)
    sample=commands.add_parser('sample');sample.add_argument('--directory',type=Path,default=ROOT/'data/generated-sample')
    sample.add_argument('--seed',type=int,default=2026)
    process=commands.add_parser('run');process.add_argument('--input',type=Path,default=ROOT/'data/sample')
    process.add_argument('--database',type=Path,default=ROOT/'output/warehouse.sqlite')
    process.add_argument('--reports',type=Path,default=ROOT/'output/reports')
    args=parser.parse_args()
    try:
        if args.command=='sample':make_sample(args.directory,args.seed);print('Synthetic samples generated')
        else:print(json.dumps(run(args.input,args.database,args.reports),indent=2))
        return 0
    except (ValueError,OSError,sqlite3.DatabaseError,RuntimeError) as error:
        print(json.dumps(dict(status='failed',error=str(error)),ensure_ascii=True),file=sys.stderr)
        return 2


if __name__=='__main__':raise SystemExit(main())
