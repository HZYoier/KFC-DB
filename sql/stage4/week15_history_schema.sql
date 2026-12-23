CREATE TABLE dbo.SaleCalendar (
    sale_date date PRIMARY KEY,
    is_weekend bit NOT NULL,
    is_holiday bit NOT NULL
);
CREATE TABLE dbo.Product (
    product_id bigint PRIMARY KEY,
    product_name nvarchar(100) NOT NULL,
    product_type varchar(10) NOT NULL CHECK (product_type IN ('SINGLE', 'COMBO'))
);
CREATE TABLE dbo.Ingredient (
    ingredient_id bigint PRIMARY KEY,
    ingredient_name nvarchar(100) NOT NULL
);
CREATE TABLE dbo.ProductRecipe (
    product_id bigint REFERENCES dbo.Product(product_id),
    ingredient_id bigint REFERENCES dbo.Ingredient(ingredient_id),
    usage_qty decimal(15,3) NOT NULL CHECK (usage_qty > 0),
    PRIMARY KEY (product_id, ingredient_id)
);
CREATE TABLE dbo.SalesOrder (
    order_id int PRIMARY KEY,
    ordered_at datetime2(0) NOT NULL,
    completed_at datetime2(0) NULL,
    order_status varchar(20) NOT NULL,
    CHECK ((order_status IN ('PICKED_UP','COMPLETED') AND completed_at >= ordered_at
           AND completed_at IS NOT NULL)
        OR (order_status = 'CANCELLED' AND completed_at IS NULL))
);
CREATE TABLE dbo.SalesOrderItem (
    order_id int REFERENCES dbo.SalesOrder(order_id),
    line_no int NOT NULL,
    product_id bigint NOT NULL REFERENCES dbo.Product(product_id),
    item_role varchar(10) NOT NULL CHECK (item_role IN ('SELLABLE','COMPONENT')),
    quantity int NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (order_id, line_no)
);
CREATE TABLE dbo.InventoryDaily (
    sale_date date REFERENCES dbo.SaleCalendar(sale_date),
    ingredient_id bigint REFERENCES dbo.Ingredient(ingredient_id),
    received_qty decimal(15,3) NOT NULL CHECK (received_qty >= 0),
    opening_on_hand decimal(15,3) NOT NULL,
    opening_locked decimal(15,3) NOT NULL,
    consumed_qty decimal(15,3) NOT NULL CHECK (consumed_qty >= 0),
    closing_on_hand decimal(15,3) NOT NULL,
    CHECK (opening_locked >= 0 AND opening_on_hand >= opening_locked + consumed_qty),
    CHECK (closing_on_hand = opening_on_hand - consumed_qty),
    PRIMARY KEY (sale_date, ingredient_id)
);
