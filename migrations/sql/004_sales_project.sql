-- A sale knows its project even when it isn't linked to something in stock (needed when the money comes later).
ALTER TABLE sales ADD COLUMN project_id INTEGER REFERENCES projects(id);
UPDATE sales SET project_id = COALESCE(
    (SELECT project_id FROM items WHERE items.id = sales.item_id),
    (SELECT project_id FROM transactions t WHERE t.sale_id = sales.id AND t.project_id IS NOT NULL LIMIT 1));
