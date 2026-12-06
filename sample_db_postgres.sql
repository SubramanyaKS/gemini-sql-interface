-- =============================================================
-- Sample PostgreSQL Database for Text-to-SQL Explorer
-- =============================================================
-- Step 1 (run once while connected to the default 'postgres' DB):
--   CREATE DATABASE text_to_sql_demo;
--
-- Step 2:
--   Connect to 'text_to_sql_demo' (in psql: \c text_to_sql_demo)
--   and run the rest of this script.
-- =============================================================

-- Drop tables if re-running
DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS customers;

-- 1. Customers
CREATE TABLE customers (
    customer_id SERIAL PRIMARY KEY,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(120) UNIQUE NOT NULL,
    city VARCHAR(60) NOT NULL,
    country VARCHAR(60) NOT NULL,
    signup_date DATE NOT NULL
);

-- 2. Products
CREATE TABLE products (
    product_id SERIAL PRIMARY KEY,
    product_name VARCHAR(120) NOT NULL,
    category VARCHAR(60) NOT NULL,
    unit_price NUMERIC(10, 2) NOT NULL,
    stock_quantity INT NOT NULL
);

-- 3. Orders
CREATE TABLE orders (
    order_id SERIAL PRIMARY KEY,
    customer_id INT NOT NULL REFERENCES customers(customer_id),
    order_date DATE NOT NULL,
    status VARCHAR(30) NOT NULL,
    total_amount NUMERIC(10, 2) NOT NULL
);

-- 4. Order Items
CREATE TABLE order_items (
    order_item_id SERIAL PRIMARY KEY,
    order_id INT NOT NULL REFERENCES orders(order_id),
    product_id INT NOT NULL REFERENCES products(product_id),
    quantity INT NOT NULL,
    line_total NUMERIC(10, 2) NOT NULL
);

-- Insert Customers
INSERT INTO customers (full_name, email, city, country, signup_date) VALUES
('Aarav Sharma',    'aarav@example.com',    'Bengaluru', 'India',          '2025-01-12'),
('Priya Nair',      'priya@example.com',    'Mumbai',    'India',          '2025-02-05'),
('Liam Johnson',    'liam@example.com',     'Austin',    'United States',  '2025-02-18'),
('Sophia Martinez', 'sophia@example.com',   'Seattle',   'United States',  '2025-03-04'),
('Noah Weber',      'noah@example.com',     'Berlin',    'Germany',        '2025-03-22'),
('Emma Clarke',     'emma@example.com',     'London',    'United Kingdom', '2025-04-10'),
('Rohan Patel',     'rohan@example.com',    'Pune',      'India',          '2025-05-01'),
('Olivia Chen',     'olivia@example.com',   'Toronto',   'Canada',         '2025-05-19');

-- Insert Products
INSERT INTO products (product_name, category, unit_price, stock_quantity) VALUES
('Mechanical Keyboard',  'Electronics', 129.99, 45),
('Wireless Mouse',       'Electronics',  49.50, 120),
('27-inch 4K Monitor',   'Electronics', 379.00, 25),
('Ergonomic Chair',      'Furniture',   289.00, 18),
('Standing Desk',        'Furniture',   499.00, 12),
('USB-C Hub',            'Accessories',  39.99, 200),
('Laptop Stand',         'Accessories',  34.50, 95),
('Noise-Cancel Headset', 'Electronics', 199.00, 40);

-- Insert Orders
INSERT INTO orders (customer_id, order_date, status, total_amount) VALUES
(1, '2025-06-01', 'Completed', 508.99),
(2, '2025-06-05', 'Completed', 323.50),
(3, '2025-06-12', 'Completed', 698.00),
(4, '2025-06-20', 'Pending',   179.49),
(5, '2025-07-02', 'Completed', 499.00),
(6, '2025-07-10', 'Completed', 238.99),
(1, '2025-07-15', 'Completed', 233.50),
(7, '2025-08-01', 'Cancelled', 379.00),
(8, '2025-08-08', 'Completed', 578.00),
(3, '2025-08-14', 'Completed', 164.49);

-- Insert Order Items
INSERT INTO order_items (order_id, product_id, quantity, line_total) VALUES
(1, 3, 1, 379.00),
(1, 1, 1, 129.99),
(2, 4, 1, 289.00),
(2, 7, 1,  34.50),
(3, 5, 1, 499.00),
(3, 8, 1, 199.00),
(4, 1, 1, 129.99),
(4, 2, 1,  49.50),
(5, 5, 1, 499.00),
(6, 8, 1, 199.00),
(6, 6, 1,  39.99),
(7, 8, 1, 199.00),
(7, 7, 1,  34.50),
(8, 3, 1, 379.00),
(9, 4, 2, 578.00),
(10, 1, 1, 129.99),
(10, 7, 1,  34.50);
