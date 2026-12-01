-- Read-only overview of everything stored in the Q-Scope database.
-- Run with: make db-summary   (never selects password hashes)

\echo '=== Migration version ==='
SELECT version_num FROM alembic_version;

\echo ''
\echo '=== Row counts ==='
SELECT 'users' AS table_name, count(*) AS rows FROM users
UNION ALL SELECT 'datasets', count(*) FROM datasets
UNION ALL SELECT 'accounts', count(*) FROM accounts
UNION ALL SELECT 'transactions', count(*) FROM transactions
UNION ALL SELECT 'processing_jobs', count(*) FROM processing_jobs
UNION ALL SELECT 'import_validation_errors', count(*) FROM import_validation_errors
UNION ALL SELECT 'graphs', count(*) FROM graphs
UNION ALL SELECT 'audit_logs', count(*) FROM audit_logs
ORDER BY table_name;

\echo ''
\echo '=== Users (no password hashes) ==='
SELECT user_id, email, role, is_active, created_at FROM users ORDER BY created_at;

\echo ''
\echo '=== Datasets ==='
SELECT d.dataset_id, u.email AS owner, d.name, d.version_number, d.status,
       d.original_file_name, left(d.source_file_sha256, 12) AS sha256_prefix, d.created_at
FROM datasets d JOIN users u ON u.user_id = d.owner_user_id
ORDER BY d.created_at;

\echo ''
\echo '=== Processing jobs ==='
SELECT job_id, dataset_id, status, accepted_transaction_count, rejected_row_count,
       started_at, finished_at, failure_message
FROM processing_jobs ORDER BY created_at;

\echo ''
\echo '=== Latest 25 audit events ==='
SELECT a.created_at, a.action, a.outcome, u.email AS actor, a.ip_address, a.details
FROM audit_logs a LEFT JOIN users u ON u.user_id = a.actor_user_id
ORDER BY a.created_at DESC
LIMIT 25;
