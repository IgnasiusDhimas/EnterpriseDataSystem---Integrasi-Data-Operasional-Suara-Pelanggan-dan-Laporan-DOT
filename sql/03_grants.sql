-- =====================================================================
-- 03_grants.sql : hak akses berbasis peran
--   administrator  : pemilik objek (role koneksi admin)
--   __ETL_ROLE__   : membaca/menulis stg, dw, ops (menjalankan pipeline)
--   __READER_ROLE__: hanya membaca dw dan ringkasan ops (dashboard/analis);
--                    TIDAK punya akses ke stg (teks tweet mentah)
-- =====================================================================
GRANT USAGE, CREATE ON SCHEMA stg, dw, ops TO __ETL_ROLE__;
GRANT ALL ON ALL TABLES    IN SCHEMA stg, dw, ops TO __ETL_ROLE__;
GRANT ALL ON ALL SEQUENCES IN SCHEMA stg, dw, ops TO __ETL_ROLE__;

GRANT USAGE ON SCHEMA dw, ops TO __READER_ROLE__;
GRANT SELECT ON ALL TABLES IN SCHEMA dw TO __READER_ROLE__;
GRANT SELECT ON ops.pipeline_run, ops.dataset_manifest, ops.dq_result,
                ops.v_dq_latest, ops.v_dq_by_dimension TO __READER_ROLE__;
REVOKE ALL ON SCHEMA stg FROM __READER_ROLE__;
