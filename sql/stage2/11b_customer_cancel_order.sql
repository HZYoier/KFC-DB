CREATE OR ALTER PROCEDURE dbo.sp_customer_cancel_order
    @mobile VARCHAR(20), @pickup_code VARCHAR(32)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    SET ANSI_WARNINGS ON;
    SET ARITHABORT ON;
    SET CONCAT_NULL_YIELDS_NULL ON;
    SET NUMERIC_ROUNDABORT OFF;

    SET @mobile = LTRIM(RTRIM(@mobile));
    SET @pickup_code = UPPER(LTRIM(RTRIM(@pickup_code)));
    IF @mobile IS NULL OR LEN(@mobile) <> 11 OR @mobile COLLATE Latin1_General_100_BIN2 LIKE '%[^0-9]%'
       OR @pickup_code IS NULL OR LEN(@pickup_code) NOT IN (20,32) OR @pickup_code COLLATE Latin1_General_100_BIN2 LIKE '%[^0-9A-F]%'
        THROW 53000, 'A valid mobile number and pickup code are required.', 1;

    DECLARE @entry_trancount INT = @@TRANCOUNT, @customer_id BIGINT, @order_id BIGINT,
            @status VARCHAR(20), @now DATETIME2(0) = SYSDATETIME();
    BEGIN TRY
        IF @entry_trancount = 0 BEGIN TRANSACTION;
        ELSE SAVE TRANSACTION B_guest_cancel;

        SELECT @customer_id = customer_id FROM dbo.Customer WITH (HOLDLOCK)
        WHERE mobile = @mobile AND status = 'ACTIVE';
        SELECT @order_id = order_id, @status = order_status
        FROM dbo.SalesOrder WITH (UPDLOCK, HOLDLOCK)
        WHERE customer_id = @customer_id
          AND ((LEN(@pickup_code) = 20 AND fulfillment_method = 'PICKUP' AND pickup_code = @pickup_code)
            OR (LEN(@pickup_code) = 32 AND fulfillment_method = 'DELIVERY' AND order_no = @pickup_code));
        IF @order_id IS NULL THROW 53001, 'Order not found.', 1;
        -- Repeating a successful cancellation must not release stock twice.
        IF @status <> 'CANCELLED'
        BEGIN
            IF @status <> 'PENDING_PAYMENT'
               OR EXISTS (SELECT 1 FROM dbo.Payment WITH (UPDLOCK, HOLDLOCK) WHERE order_id = @order_id)
               OR EXISTS (SELECT 1 FROM dbo.PointLedger WITH (UPDLOCK, HOLDLOCK)
                          WHERE order_id = @order_id AND ledger_status <> 'PENDING')
                THROW 53002, 'Only unpaid orders can be cancelled by the customer.', 1;

            EXEC dbo.sp_release_order_inventory @order_id = @order_id, @reason = 'CANCEL';
            UPDATE dbo.SalesOrder
            SET order_status = 'CANCELLED', cancelled_at = @now, updated_at = @now
            WHERE order_id = @order_id;
            UPDATE dbo.PointLedger SET ledger_status = 'VOIDED'
            WHERE order_id = @order_id AND ledger_status = 'PENDING';
        END;
        IF @entry_trancount = 0 COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @entry_trancount = 0 AND XACT_STATE() <> 0 ROLLBACK TRANSACTION;
        ELSE IF @entry_trancount > 0 AND XACT_STATE() = 1 ROLLBACK TRANSACTION B_guest_cancel;
        THROW;
    END CATCH;
END;
GO
