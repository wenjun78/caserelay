-- Fictional workshop data
USE demo_catalog;
SELECT component_id, imported_at, released_at
FROM workshop.component_cost
WHERE market = 'MY' AND component_id = 'DEMO-SAMPLE-050';
