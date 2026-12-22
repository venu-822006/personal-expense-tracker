-- ============================================================================
-- LedgerFlow - College Student Personal Expense Tracker
-- Optional MySQL Seed Reference
--
-- Note: The Flask app automatically seeds default student categories on signup
-- and populates 6 months of dynamic demo records when clicking "Try Demo".
-- Use this script if you want to inspect sample data directly in MySQL.
--
-- Usage:
--   mysql -u root -p expense_tracker < database/seed.sql
-- ============================================================================

USE expense_tracker;

-- Password for student@ledgerflow.app below is a placeholder;
-- prefer registering via the UI or clicking "Try Demo Account" so bcrypt hashes
-- are generated cleanly.
INSERT IGNORE INTO users (name, email, password_hash, currency, is_demo)
VALUES (
  'Rohan Verma',
  'student@ledgerflow.app',
  '$2b$12$8uR3v2M5gW7h9x1K4m6pPe9zQ2wE4rT6yU8iO0aS2dF4gH6jK8lM0',
  'INR',
  1
);

SET @uid := (SELECT id FROM users WHERE email = 'student@ledgerflow.app' LIMIT 1);

INSERT IGNORE INTO categories (user_id, name, type, color, icon) VALUES
  (@uid, 'Mess & Canteen',     'expense', '#E11D48', 'utensils'),
  (@uid, 'Hostel / PG',        'expense', '#2563EB', 'home'),
  (@uid, 'Books & Stationery', 'expense', '#D97706', 'book'),
  (@uid, 'Tuition & Fees',     'expense', '#4F46E5', 'briefcase'),
  (@uid, 'Transport / Metro',  'expense', '#7C3AED', 'car'),
  (@uid, 'Mobile & Wi-Fi',     'expense', '#0891B2', 'bolt'),
  (@uid, 'Outings & Fun',      'expense', '#DB2777', 'film'),
  (@uid, 'Health & Gym',       'expense', '#059669', 'heart'),
  (@uid, 'Pocket Money',       'income',  '#0F766E', 'gift'),
  (@uid, 'Internship',         'income',  '#0284C7', 'laptop'),
  (@uid, 'Scholarship',        'income',  '#4F46E5', 'trending-up'),
  (@uid, 'Freelance',          'income',  '#EA580C', 'tag');

INSERT INTO transactions (user_id, category_id, type, title, amount, transaction_date, payment_method, notes)
SELECT @uid, c.id, 'income', 'Monthly Family Allowance', 12000.00, DATE_SUB(CURDATE(), INTERVAL 12 DAY), 'upi', 'Allowance from home'
FROM categories c WHERE c.user_id = @uid AND c.name = 'Pocket Money' AND c.type = 'income'
  AND NOT EXISTS (SELECT 1 FROM transactions WHERE user_id = @uid AND title = 'Monthly Family Allowance');

INSERT INTO transactions (user_id, category_id, type, title, amount, transaction_date, payment_method, notes)
SELECT @uid, c.id, 'expense', 'PG Room Rent', 4500.00, DATE_SUB(CURDATE(), INTERVAL 10 DAY), 'upi', 'Shared room monthly rent'
FROM categories c WHERE c.user_id = @uid AND c.name = 'Hostel / PG' AND c.type = 'expense'
  AND NOT EXISTS (SELECT 1 FROM transactions WHERE user_id = @uid AND title = 'PG Room Rent');

INSERT INTO transactions (user_id, category_id, type, title, amount, transaction_date, payment_method, notes)
SELECT @uid, c.id, 'expense', 'Monthly Mess Bill', 1829.00, DATE_SUB(CURDATE(), INTERVAL 5 DAY), 'upi', 'Hostel mess pass'
FROM categories c WHERE c.user_id = @uid AND c.name = 'Mess & Canteen' AND c.type = 'expense'
  AND NOT EXISTS (SELECT 1 FROM transactions WHERE user_id = @uid AND title = 'Monthly Mess Bill');

INSERT INTO transactions (user_id, category_id, type, title, amount, transaction_date, payment_method, notes)
SELECT @uid, c.id, 'expense', 'Lab Manuals & Printouts', 840.00, DATE_SUB(CURDATE(), INTERVAL 2 DAY), 'cash', 'Semester notes and xerox'
FROM categories c WHERE c.user_id = @uid AND c.name = 'Books & Stationery' AND c.type = 'expense'
  AND NOT EXISTS (SELECT 1 FROM transactions WHERE user_id = @uid AND title = 'Lab Manuals & Printouts');

INSERT IGNORE INTO budgets (user_id, category_id, month_key, monthly_limit)
SELECT @uid, c.id, DATE_FORMAT(CURDATE(), '%Y-%m'), 3200.00
FROM categories c WHERE c.user_id = @uid AND c.name = 'Mess & Canteen' AND c.type = 'expense';

INSERT IGNORE INTO budgets (user_id, category_id, month_key, monthly_limit)
SELECT @uid, c.id, DATE_FORMAT(CURDATE(), '%Y-%m'), 1100.00
FROM categories c WHERE c.user_id = @uid AND c.name = 'Outings & Fun' AND c.type = 'expense';
