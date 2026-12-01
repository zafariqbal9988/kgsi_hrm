CREATE DATABASE kgsi_hrm
CHARACTER SET utf8mb4
COLLATE utf8mb4_unicode_ci;

USE kgsi_hrm;

SHOW CREATE TABLE users;

USE kgsi_hrm;
SET FOREIGN_KEY_CHECKS = 0;

DELETE FROM chat_messages;
DELETE FROM team_members;
DELETE FROM teams;
DELETE FROM attendance;
DELETE FROM leave_requests;
DELETE FROM invitations;
DELETE FROM posts;
DELETE FROM employees
 WHERE user_id IS NULL
    OR user_id NOT IN (SELECT id FROM users WHERE role = 'admin');
DELETE FROM users WHERE role <> 'admin';

SET FOREIGN_KEY_CHECKS = 1;
SET SQL_SAFE_UPDATES = 0;



-- KGSI HRM database schema (MySQL 8 / InnoDB). Generated from the current app models.
CREATE DATABASE IF NOT EXISTS kgsi_hrm CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE kgsi_hrm;
SET NAMES utf8mb4;

CREATE TABLE holidays (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(160) NOT NULL, 
	holiday_date DATE NOT NULL, 
	description VARCHAR(500), 
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX ix_holidays_holiday_date ON holidays (holiday_date);

CREATE TABLE invitations (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	token_hash VARCHAR(64) NOT NULL, 
	email VARCHAR(254) NOT NULL, 
	emp_id VARCHAR(40) NOT NULL, 
	full_name VARCHAR(160) NOT NULL, 
	`role` VARCHAR(20) NOT NULL, 
	expires_at DATETIME NOT NULL, 
	used_at DATETIME, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX ix_invitations_email ON invitations (email);
CREATE UNIQUE INDEX ix_invitations_token_hash ON invitations (token_hash);

CREATE TABLE users (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	email VARCHAR(254) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	`role` VARCHAR(20) NOT NULL, 
	is_active BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE UNIQUE INDEX ix_users_email ON users (email);
CREATE INDEX ix_users_role ON users (`role`);

CREATE TABLE employees (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER, 
	emp_id VARCHAR(40) NOT NULL, 
	full_name VARCHAR(160) NOT NULL, 
	email VARCHAR(254) NOT NULL, 
	department VARCHAR(100), 
	designation VARCHAR(100), 
	is_active BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE UNIQUE INDEX ix_employees_email ON employees (email);
CREATE UNIQUE INDEX ix_employees_emp_id ON employees (emp_id);

CREATE TABLE job_applications (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	job_role VARCHAR(160) NOT NULL, 
	full_name VARCHAR(160) NOT NULL, 
	email VARCHAR(254) NOT NULL, 
	phone VARCHAR(30) NOT NULL, 
	education VARCHAR(200) NOT NULL, 
	resume_filename VARCHAR(255) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	admin_notes VARCHAR(1000), 
	interview_at DATETIME, 
	reviewed_by_user_id INTEGER, 
	reviewed_at DATETIME, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX ix_job_applications_email ON job_applications (email);
CREATE INDEX ix_job_applications_status ON job_applications (status);

CREATE TABLE posts (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	title VARCHAR(200) NOT NULL, 
	body TEXT NOT NULL, 
	author_user_id INTEGER, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(author_user_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX ix_posts_created_at ON posts (created_at);

CREATE TABLE teams (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(120) NOT NULL, 
	project_name VARCHAR(160), 
	created_by_user_id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name), 
	FOREIGN KEY(created_by_user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;


CREATE TABLE attendance (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	employee_id INTEGER NOT NULL, 
	work_date DATE NOT NULL, 
	clock_in DATETIME, 
	clock_in_lat FLOAT, 
	clock_in_lng FLOAT, 
	clock_out DATETIME, 
	clock_out_lat FLOAT, 
	clock_out_lng FLOAT, 
	status VARCHAR(30) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_attendance_employee_day UNIQUE (employee_id, work_date), 
	FOREIGN KEY(employee_id) REFERENCES employees (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX ix_attendance_employee_id ON attendance (employee_id);
CREATE INDEX ix_attendance_work_date ON attendance (work_date);

CREATE TABLE chat_messages (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	team_id INTEGER NOT NULL, 
	sender_employee_id INTEGER NOT NULL, 
	message TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	expires_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(team_id) REFERENCES teams (id) ON DELETE CASCADE, 
	FOREIGN KEY(sender_employee_id) REFERENCES employees (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4; 

CREATE INDEX ix_chat_messages_created_at ON chat_messages (created_at);
CREATE INDEX ix_chat_messages_expires_at ON chat_messages (expires_at);
CREATE INDEX ix_chat_messages_team_id ON chat_messages (team_id);

CREATE TABLE chat_attachments (
	id INT NOT NULL AUTO_INCREMENT,
	message_id INT NOT NULL,
	file_name VARCHAR(255) NOT NULL,
	file_type VARCHAR(150) NOT NULL,
	file_size INT NOT NULL,
	file_data MEDIUMBLOB NOT NULL,
	created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
	PRIMARY KEY (id),
	CONSTRAINT fk_chat_attachment_message
		FOREIGN KEY (message_id)
		REFERENCES chat_messages(id)
		ON DELETE CASCADE,
	INDEX idx_attachment_message (message_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE leave_requests (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	employee_id INTEGER NOT NULL, 
	start_date DATE NOT NULL, 
	end_date DATE NOT NULL, 
	reason TEXT NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	reviewed_by_user_id INTEGER, 
	reviewed_at DATETIME, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(employee_id) REFERENCES employees (id) ON DELETE CASCADE, 
	FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX ix_leave_requests_employee_id ON leave_requests (employee_id);
CREATE INDEX ix_leave_requests_status ON leave_requests (status);

CREATE TABLE team_members (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	team_id INTEGER NOT NULL, 
	employee_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_team_member UNIQUE (team_id, employee_id), 
	FOREIGN KEY(team_id) REFERENCES teams (id) ON DELETE CASCADE, 
	FOREIGN KEY(employee_id) REFERENCES employees (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX ix_team_members_employee_id ON team_members (employee_id);
CREATE INDEX ix_team_members_team_id ON team_members (team_id);

