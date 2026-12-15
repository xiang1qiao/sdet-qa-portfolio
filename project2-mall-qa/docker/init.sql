SET NAMES utf8mb4;
CREATE DATABASE IF NOT EXISTS mall_qa DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE mall_qa;

DROP TABLE IF EXISTS mall_order_items;
DROP TABLE IF EXISTS mall_orders;
DROP TABLE IF EXISTS mall_cart_items;
DROP TABLE IF EXISTS mall_products;
DROP TABLE IF EXISTS mall_users;

CREATE TABLE mall_users (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    nickname VARCHAR(50) NOT NULL,
    status TINYINT DEFAULT 1 COMMENT '1正常 0禁用',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE mall_products (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    sku_code VARCHAR(50) NOT NULL UNIQUE,
    name VARCHAR(120) NOT NULL,
    category VARCHAR(40) NOT NULL,
    description VARCHAR(500) NOT NULL DEFAULT '',
    price DECIMAL(10, 2) NOT NULL,
    stock INT NOT NULL DEFAULT 0,
    status VARCHAR(20) NOT NULL DEFAULT 'ON_SALE' COMMENT 'ON_SALE / OFF_SALE',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_cat_status_price (category, status, price),
    INDEX idx_name (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE mall_cart_items (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    user_id BIGINT NOT NULL,
    product_id BIGINT NOT NULL,
    quantity INT NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uk_user_product (user_id, product_id),
    CONSTRAINT fk_cart_user FOREIGN KEY (user_id) REFERENCES mall_users(id) ON DELETE CASCADE,
    CONSTRAINT fk_cart_product FOREIGN KEY (product_id) REFERENCES mall_products(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE mall_orders (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    order_no VARCHAR(64) NOT NULL UNIQUE,
    user_id BIGINT NOT NULL,
    idempotency_key VARCHAR(64) DEFAULT NULL UNIQUE,
    total_amount DECIMAL(10, 2) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING_PAY' COMMENT 'PENDING_PAY / PAID / CANCELLED',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_user_created (user_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE mall_order_items (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    order_id BIGINT NOT NULL,
    product_id BIGINT NOT NULL,
    product_name VARCHAR(120) NOT NULL,
    unit_price DECIMAL(10, 2) NOT NULL,
    quantity INT NOT NULL,
    subtotal DECIMAL(10, 2) NOT NULL,
    INDEX idx_order_id (order_id),
    CONSTRAINT fk_item_order FOREIGN KEY (order_id) REFERENCES mall_orders(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO mall_users (id, username, password_hash, nickname, status) VALUES
(1, 'buyer1', 'seed_plain:Buyer@123', '测试买家一号', 1),
(2, 'buyer2', 'seed_plain:Buyer@123', '测试买家二号', 1),
(3, 'admin_mall', 'seed_plain:Admin@123', '商城运营管理员', 1);

INSERT INTO mall_products (id, sku_code, name, category, description, price, stock, status) VALUES
(1, 'SKU-LAPTOP-001', 'ProBook 14 轻薄笔记本电脑', 'electronics', '高色域屏幕 16GB 内存 512GB 固态硬盘 适合研发与测试工程师', 5999.00, 100, 'ON_SALE'),
(2, 'SKU-KB-002', 'KeyPro 87 机械键盘', 'electronics', '热插拔茶轴 三模蓝牙无线 静音办公编程利器', 399.50, 50, 'ON_SALE'),
(3, 'SKU-MOUSE-003', 'ErgoMouse 无线人体工学鼠标', 'electronics', '低延迟双模无线 长续航 防手腕疲劳', 199.00, 80, 'ON_SALE'),
(4, 'SKU-BOOK-004', '软件测试艺术与工程实践', 'books', '系统讲解黑盒白盒自动化性能与测开平台架构', 89.90, 200, 'ON_SALE'),
(5, 'SKU-FLASH-005', '限量秒杀智能降噪耳机', 'electronics', '旗舰主动降噪 限量秒杀库存用于并发防超卖验证', 299.00, 5, 'ON_SALE'),
(6, 'SKU-OFF-006', '已下架测试商品', 'electronics', '用于验证下架商品禁止加购与下单的反向用例', 499.00, 10, 'OFF_SALE');
