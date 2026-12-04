import hashlib
import shutil
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pipeline import make_sample,run,read_exports,normalize,SchemaError,RowError


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.inputs=self.root/'input';self.database=self.root/'warehouse.sqlite';self.reports=self.root/'reports'
        make_sample(self.inputs)

    def tearDown(self):self.temp.cleanup()

    def execute(self):return run(self.inputs,self.database,self.reports)

    def test_first_load_and_rerun_reconcile_without_duplicates(self):
        first=self.execute();second=self.execute()
        self.assertEqual([first[k] for k in ['input_rows','inserted','unchanged','duplicates','rejected']],[129,120,0,3,6])
        self.assertEqual([second[k] for k in ['input_rows','inserted','unchanged','duplicates','rejected']],[129,0,120,3,6])
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM facts').fetchone()[0],120)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM row_audit').fetchone()[0],258)

    def test_renamed_file_does_not_create_sales(self):
        self.execute();(self.inputs/'alpha_sales.csv').rename(self.inputs/'alpha_renamed.csv')
        result=self.execute();self.assertEqual(result['inserted'],0);self.assertEqual(result['unchanged'],120)

    def test_schema_drift_preserves_database_and_previous_report(self):
        self.execute();before=self.database.read_bytes();report=(self.reports/'quality.json').read_bytes()
        file=self.inputs/'beta_sales.csv';text=file.read_text(encoding='utf-8').replace('comprobante;','documento;',1)
        file.write_text(text,encoding='utf-8')
        with self.assertRaises(SchemaError):self.execute()
        self.assertEqual(self.database.read_bytes(),before)
        self.assertEqual((self.reports/'quality.json').read_bytes(),report)

    def test_conflict_does_not_overwrite_original(self):
        self.execute()
        with closing(sqlite3.connect(self.database)) as db:
            cents=db.execute("SELECT unit_price_cents FROM facts WHERE source='alpha' AND transaction_id='T001' AND line_no=1").fetchone()[0]
            self.assertNotEqual(cents,100)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM row_audit WHERE reason='conflicting_key'").fetchone()[0],1)

    def test_different_transactions_same_store_sku_day_are_kept(self):
        self.execute();file=self.inputs/'alpha_sales.csv'
        with file.open('a',encoding='utf-8') as handle:
            handle.write('NEW-TICKET,1,2026-10-02,A-1,A001,2,7999.00\n')
        self.assertEqual(self.execute()['inserted'],1)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM facts').fetchone()[0],121)

    def test_locale_price_and_aliases(self):
        item=next(x for x in read_exports(self.inputs) if x['source']=='beta')
        item['raw']['precio']='₡15.999,90';item['raw']['fecha']='31/10/2026'
        normalized=normalize(item)
        self.assertEqual(normalized['unit_price_cents'],1599990)
        self.assertEqual(normalized['sale_date'],'2026-10-31')
        self.assertEqual(normalized['store_id'],'S001')

    def test_formulas_and_fractional_quantities_are_rejected(self):
        item=next(x for x in read_exports(self.inputs) if x['source']=='gamma')
        item['formula']=True
        with self.assertRaisesRegex(RowError,'formula_not_supported'):normalize(item)
        item['formula']=False;item['raw']['Unidades']=1.5
        with self.assertRaisesRegex(RowError,'quantity_invalid'):normalize(item)

    def test_seed_reproduces_semantic_rows(self):
        other=self.root/'other';make_sample(other)
        self.assertEqual(read_exports(self.inputs),read_exports(other))

    def test_duplicate_headers_and_unregistered_files_fail_before_writes(self):
        file=self.inputs/'alpha_sales.csv'
        file.write_text(file.read_text(encoding='utf-8').replace('qty,','sku,',1),encoding='utf-8')
        with self.assertRaises(SchemaError):self.execute()
        self.assertFalse(self.database.exists())
        file.unlink();(self.inputs/'unknown.csv').write_text('a\n1\n',encoding='utf-8')
        with self.assertRaises(SchemaError):self.execute()
        self.assertFalse(self.database.exists())


if __name__=='__main__':unittest.main()
