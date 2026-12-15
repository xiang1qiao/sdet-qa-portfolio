SET NAMES utf8mb4;
CREATE DATABASE IF NOT EXISTS ry_vue DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE ry_vue;

DROP TABLE IF EXISTS sys_user_role;
DROP TABLE IF EXISTS sys_user;
DROP TABLE IF EXISTS sys_role;
DROP TABLE IF EXISTS sys_dept;

CREATE TABLE sys_dept (
    dept_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    parent_id BIGINT DEFAULT 0,
    dept_name VARCHAR(50) NOT NULL,
    status CHAR(1) DEFAULT '0',
    del_flag CHAR(1) DEFAULT '0',
    create_time DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE sys_role (
    role_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    role_name VARCHAR(50) NOT NULL,
    role_key VARCHAR(100) NOT NULL UNIQUE,
    role_sort INT DEFAULT 0,
    permissions TEXT NOT NULL,
    status CHAR(1) DEFAULT '0' COMMENT '0正常 1停用',
    del_flag CHAR(1) DEFAULT '0' COMMENT '0存在 2删除',
    remark VARCHAR(500) DEFAULT '',
    create_time DATETIME DEFAULT CURRENT_TIMESTAMP,
    update_time DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE sys_user (
    user_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    dept_id BIGINT DEFAULT 100,
    user_name VARCHAR(30) NOT NULL UNIQUE,
    nick_name VARCHAR(30) NOT NULL,
    email VARCHAR(100) DEFAULT '',
    phonenumber VARCHAR(20) DEFAULT '',
    sex CHAR(1) DEFAULT '0',
    password_hash VARCHAR(255) NOT NULL,
    status CHAR(1) DEFAULT '0' COMMENT '0正常 1停用',
    del_flag CHAR(1) DEFAULT '0' COMMENT '0存在 2删除',
    remark VARCHAR(500) DEFAULT '',
    create_time DATETIME DEFAULT CURRENT_TIMESTAMP,
    update_time DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_user_status (status, del_flag)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE sys_user_role (
    user_id BIGINT NOT NULL,
    role_id BIGINT NOT NULL,
    PRIMARY KEY (user_id, role_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO sys_dept (dept_id, parent_id, dept_name) VALUES
(100, 0, '若依科技总公司'),
(101, 100, '研发中心'),
(102, 100, '质量保障部');

INSERT INTO sys_role (role_id, role_name, role_key, role_sort, permissions, status, remark) VALUES
(1, '超级管理员', 'admin', 1, '["*:*:*"]', '0', '内置超级管理员角色'),
(2, '只读审计员', 'viewer', 2, '["system:user:list","system:user:query","system:role:list","system:role:query"]', '0', '仅允许查询，禁止写操作'),
(3, '普通员工', 'common', 3, '["profile:self:read","profile:self:edit"]', '0', '无后台用户与角色管理权限');

-- Passwords seeded using SHA256 salted format verified by sut-ruoyi/app.py:
-- admin / admin123
-- viewer / viewer123
-- common / common123
-- common_b / common123
-- disabled_user / disabled123
INSERT INTO sys_user (user_id, dept_id, user_name, nick_name, email, phonenumber, password_hash, status, remark) VALUES
(1, 100, 'admin', '超级管理员', 'admin@ruoyi.local', '13800000001', 'seed_plain:admin123', '0', '超级管理员'),
(2, 102, 'viewer', '只读测试员', 'viewer@ruoyi.local', '13800000002', 'seed_plain:viewer123', '0', '仅具备列表查询权限'),
(3, 101, 'common', '普通员工A', 'common@ruoyi.local', '13800000003', 'seed_plain:common123', '0', '无后台管理权限'),
(4, 101, 'common_b', '普通员工B', 'common_b@ruoyi.local', '13800000004', 'seed_plain:common123', '0', '用于水平越权验证'),
(5, 101, 'disabled_user', '已停用账号', 'disabled@ruoyi.local', '13800000005', 'seed_plain:disabled123', '1', '停用状态账号');

INSERT INTO sys_user_role (user_id, role_id) VALUES
(1, 1),
(2, 2),
(3, 3),
(4, 3),
(5, 3);
