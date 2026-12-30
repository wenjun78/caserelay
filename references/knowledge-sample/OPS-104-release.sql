-- Fictional workshop data
USE demo_catalog;
SELECT c.component_id, r.release_id, r.completed_at
FROM workshop.component_cost c
JOIN workshop.release_log r ON r.market = c.market
WHERE c.market = 'MY' AND r.status = 'FINISHED';
