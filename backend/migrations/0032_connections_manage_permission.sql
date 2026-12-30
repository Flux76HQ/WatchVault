-- 0032 — connections.manage permission
-- Creating, changing, clearing and deleting source connections (and reading
-- their libraries/accounts with the stored credentials) is an admin task.
-- Members keep ingest.write for imports and for running a sync.

INSERT INTO permissions (key, description) VALUES
    ('connections.manage', 'Create, change, clear and delete source connections')
ON CONFLICT (key) DO NOTHING;

INSERT INTO role_permissions (role_id, permission_key)
SELECT r.id, 'connections.manage' FROM roles r WHERE r.key = 'admin'
ON CONFLICT DO NOTHING;
