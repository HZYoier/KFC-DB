:on error exit
USE KFC_DB;
GO
SET XACT_ABORT ON;
SET NOCOUNT ON;
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
BEGIN TRANSACTION;
IF NOT EXISTS (SELECT 1 FROM dbo.SchemaVersion WHERE version_code='v1.1')
    OR EXISTS (SELECT 1 FROM dbo.SchemaVersion WHERE version_code='v1.2')
    THROW 54500, N'Expected v1.1 without v1.2.', 1;
GO
:r sql/stage4/31_prediction_schema.sql
:r sql/stage4/32_prediction_writeback.sql
INSERT dbo.SchemaVersion(version_code,object_digest,batch_id,applied_at,note)
SELECT 'v1.2',dbo.fn_stage2_schema_digest(),batch_id,SYSDATETIME(),N'Week 16 prediction writeback'
FROM dbo.SchemaVersion WHERE version_code='v1.1';
COMMIT;
PRINT N'RESULT: pass=1 fail=0 (v1.2)';
GO
