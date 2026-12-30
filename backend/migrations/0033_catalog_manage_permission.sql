-- 0033 — catalog.manage permission
-- Permanently deleting a title (shared by the whole household) and removing
-- watch history of another profile is an admin task. Members keep ingest.write
-- to manage their own profile's history.

INSERT INTO permissions (key, description) VALUES
    ('catalog.manage', 'Delete shared titles and remove watch history of other profiles')
ON CONFLICT (key) DO NOTHING;

INSERT INTO role_permissions (role_id, permission_key)
SELECT r.id, 'catalog.manage' FROM roles r WHERE r.key = 'admin'
ON CONFLICT DO NOTHING;
