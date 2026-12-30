import unittest

from sql_catalog import extract_sql, table_mentions


class SqlCatalogTests(unittest.TestCase):
    def test_messages(self):
        rows = extract_sql("""Hi,
SQL: SELECT x.a, y.b
FROM [Sales].[dbo].[Orders] x
LEFT JOIN `db`.`Items` y ON x.id=y.id
WHERE y.n >= 1.2e-3
Thanks
查询：SELECT * FROM 库.清单;
{code:sql}
SELECT 12;
{code}
""")
        self.assertEqual([r['line'] for r in rows], [2, 7, 9])
        self.assertEqual(rows[0]['tables'], ['Sales.dbo.Orders', 'db.Items'])
        self.assertEqual(rows[1]['tables'], ['库.清单'])
        self.assertNotIn('Thanks', rows[0]['sql'])
        self.assertNotIn('1.2', rows[0]['sql'])
        self.assertEqual(rows[2]['sql'], 'SELECT ?')

    def test_ctes(self):
        row, = extract_sql("""WITH a(i) AS (
SELECT i FROM db.t1
), b AS (SELECT i FROM a JOIN db.t2 ON a.i=t2.i)
SELECT * FROM b JOIN db.t3 ON b.i=t3.i;""")
        self.assertEqual(row['kind'], 'SELECT')
        self.assertEqual(row['tables'], ['db.t1', 'db.t2', 'db.t3'])
        self.assertTrue(row['complete'])

    def test_writes(self):
        rows = extract_sql("""USE [Warehouse];
CREATE TABLE db.result AS SELECT * FROM db.src;
INSERT INTO db.target(v) SELECT v FROM db.other;
SELECT v INTO dbo.t FROM dbo.u;
UPDATE s SET n=1 FROM db.sales s;
DELETE FROM x WHERE n=2;
MERGE INTO dbo.x USING dbo.y ON x.id=y.id WHEN MATCHED THEN UPDATE SET n=1;
""", True)
        self.assertEqual([r['tables'] for r in rows], [
            ['db.result', 'db.src'], ['db.target', 'db.other'], ['dbo.t', 'dbo.u'],
            ['db.sales'], ['x'], ['dbo.x', 'dbo.y']])
        self.assertTrue(all(r['database'] == 'Warehouse' for r in rows))
        self.assertTrue(all(r['complete'] for r in rows))

    def test_dynamic(self):
        rows = extract_sql("""SET @part='sample'; SELECT GROUP_CONCAT(f) INTO @part_sql FROM INFORMATION_SCHEMA.COLUMNS WHERE table_schema='db';
PREPARE s FROM @part_sql;
EXECUTE s;
SELECT * FROM your_table;""", True)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['tables'], ['INFORMATION_SCHEMA.COLUMNS'])
        self.assertIn('INTO @part_sql', rows[0]['sql'])
        self.assertEqual(rows[1]['tables'], [])

    def test_nested_replace(self):
        row, = extract_sql("""SELECT GROUP_CONCAT(
 CONCAT(
 REPLACE(TABLE_NAME, 'prefix', ''),
 REPLACE(COLUMN_NAME, 'prefix', '')
 ))
 INTO @part_sql, @pair_sql
 FROM INFORMATION_SCHEMA.COLUMNS;""", True)
        self.assertEqual(row['kind'], 'SELECT')
        self.assertEqual(row['tables'], ['INFORMATION_SCHEMA.COLUMNS'])
        self.assertTrue(row['complete'])

    def test_privacy(self):
        rows = extract_sql("""/* SELECT * FROM ignored; */
SELECT id, 0xFF, 'sample;''sample', N'sample', $tag$sample$tag$, "sample"
FROM t /* sample;
SELECT 2 */ WHERE a = 3.2e5; -- sample
SELECT password FROM ignored;
ALTER USER demo IDENTIFIED BY 'sample';
SELECT * FROM ignored WHERE api_key = 'sample';
CREATE LOGIN demo WITH PASSWORD='sample';
""", True)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['sql'], 'SELECT id, ?, ?, ?, ?, ? FROM t WHERE a = ?')

    def test_double_quoted_filters(self):
        for clause in ('= "sample"', '= "sample@example.invalid"',
                       '= "sample".', '= "sample""quoted"', r'= "sample\"quoted"',
                       'IS NOT DISTINCT FROM "sample"'):
            with self.subTest(clause=clause):
                row, = extract_sql('SELECT t."id" FROM "db"."events" t WHERE x ' + clause)
                self.assertEqual(row['tables'], ['db.events'])
                self.assertNotIn('sample', str(row))
                self.assertIn('t."id"', row['sql'])
                self.assertIn('?', row['sql'])

    def test_multiline_literals(self):
        row, = extract_sql("""SELECT * FROM t WHERE a="sample
SELECT sample FROM other;
sample" OR b=q'[Don't reveal sample]' OR c=nq'!it's sample!';""", True)
        self.assertEqual(row['tables'], ['t'])
        self.assertNotIn('sample', str(row))
        self.assertEqual(row['sql'].count('?'), 3)

    def test_numeric_literal_separators(self):
        row, = extract_sql('SELECT ARRAY[123], 42_456, 0xCA_FE, 1_2.3_4e-5_6 FROM t')
        self.assertEqual(row['sql'], 'SELECT ARRAY [?], ?, ?, ? FROM t')

    def test_mentions(self):
        self.assertEqual(table_mentions("""Ticket refers to table alpha.beta.
Table: cost.example
表名：`库`.`表`，abc.def
TABLES: [Demo].[Orders], cost.example
Table: your_table"""), ['cost.example', '库.表', 'abc.def', 'Demo.Orders'])

    def test_comments_functions_aliases(self):
        row, = extract_sql("""SELECT EXTRACT(year FROM created)
INTO #tmp
FROM db.history h, events events
/* outer /* nested */ sample */ WHERE h.id = events.id #sample
For more context please check attachments.""")
        self.assertEqual(row['tables'], ['#tmp', 'db.history', 'events'])
        self.assertNotIn('sample', row['sql'])
        self.assertNotIn('attachments', row['sql'])

    def test_cte_boundaries(self):
        rows = extract_sql("""WITH a AS (SELECT * FROM db.src)
SELECT * FROM a
SELECT * FROM db.other
On Monday, Jill wrote:""")
        self.assertEqual([r['tables'] for r in rows], [['db.src'], ['db.other']])
        self.assertNotIn('Jill', str(rows))

    def test_fragments(self):
        rows = extract_sql("""Select a date from the list.
Update on the report
Delete this example
```sql
SELECT a FROM db.t WHERE
```
SELECT * FROM (SELECT id FROM y
""")
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(not r['complete'] for r in rows))


if __name__ == '__main__':
    unittest.main()
