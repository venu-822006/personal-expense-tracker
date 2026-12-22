-- ============================================================================
-- LedgerFlow - Personal Expense Tracker
-- Optional MySQL Seed Reference
--
-- Note: The Flask app automatically seeds default categories on user signup
-- and populates 6 months of dynamic demo records when clicking "Try Demo".
-- Use this script if you want to inspect sample data directly in MySQL.
--
-- Usage:
--   mysql -u root -p expense_tracker < database/seed.sql
-- ============================================================================

USE expense_tracker;

-- Password for sample@ledgerflow.app below is NOT meant for production login;
-- prefer registering via the UI or clicking "Try Demo Account" so bcrypt hashes
-- are generated cleanly.
INSERT IGNORE INTO users (name, email, password_hash, currency, is_demo)
VALUES (
  'Sample User',
  'sample@ledgerflow.app',
  '$2b$12$8uR3v2M5gW7h9x1K4m6pPe9zQ2wE4rT6yU8iO0aS2dF4gH6jK8lM0',
  'USD',
  1
);

SET @uid := (SELECT id FROM users WHERE email = 'sample@ledgerflow.app' LIMIT 1);

INSERT IGNORE INTO categories (user_id, name, type, color, icon) VALUES
  (@uid, 'Food & Dining', 'expense', '#E11D48', 'utensils'),
  (@uid, 'Groceries',     'expense', '#D97706', 'shopping-cart'),
  (@uid, 'Housing',       'expense', '#2563EB', 'home'),
  (@uid, 'Transport',     'expense', '#7C3AED', 'car'),
  (@uid, 'Utilities',     'expense', '#0891B2', 'bolt'),
  (@uid, 'Health',        'expense', '#059669', 'heart'),
  (@uid, 'Entertainment', 'expense', '#DB2777', 'film'),
  (@uid, 'Shopping',      'expense', '#EA580C', 'bag'),
  (@uid, 'Salary',        'income',  '#0F766E', 'briefcase'),
  (@uid, 'Freelance',     'income',  '#0284C7', 'laptop'),
  (@uid, 'Investments',   'income',  '#4F46E5', 'trending-up');

INSERT INTO transactions (user_id, category_id, type, title, amount, transaction_date, payment_method, notes)
SELECT @uid, c.id, 'income', 'Monthly Salary', 5400.00, DATE_SUB(CURDATE(), INTERVAL 12 DAY), 'bank_transfer', 'Primary paycheck'
FROM categories c WHERE c.user_id = @uid AND c.name = 'Salary' AND c.type = 'income'
  AND NOT EXISTS (SELECT 1 FROM transactions WHERE user_id = @uid AND title = 'Monthly Salary');

INSERT INTO transactions (user_id, category_id, type, title, amount, transaction_date, payment_method, notes)
SELECT @uid, c.id, 'expense', 'Apartment Rent', 1650.00, DATE_SUB(CURDATE(), INTERVAL 10 DAY), 'bank_transfer', 'Monthly lease payment'
FROM categories c WHERE c.user_id = @uid AND c.name = 'Housing' AND c.type = 'expense'
  AND NOT EXISTS (SELECT 1 FROM transactions WHERE user_id = @uid AND title = 'Apartment Rent');

INSERT INTO transactions (user_id, category_id, type, title, amount, transaction_date, payment_method, notes)
SELECT @uid, c.id, 'expense', 'Weekly Market Run', 142.35, DATE_SUB(CURDATE(), INTERVAL 4 DAY), 'card', 'Produce and pantry staples'
FROM categories c WHERE c.user_id = @uid AND c.name = 'Groceries' AND c.type = 'expense'
  AND NOT EXISTS (SELECT 1 FROM transactions WHERE user_id = @uid AND title = 'Weekly Market Run');

INSERT INTO transactions (user_id, category_id, type, title, amount, transaction_date, payment_method, notes)
SELECT @uid, c.id, 'expense', 'Electric & Internet', 118.40, DATE_SUB(CURDATE(), INTERVAL 2 DAY), 'bank_transfer', 'Monthly utilities'
FROM categories c WHERE c.user_id = @uid AND c.name = 'Utilities' AND c.type = 'expense'
  AND NOT EXISTS (SELECT 1 FROM transactions WHERE user_id = @uid AND title = 'Electric & Internet');

INSERT IGNORE INTO budgets (user_id, category_id, month_key, monthly_limit)
SELECT @uid, c.id, DATE_FORMAT(CURDATE(), '%Y-%m'), 550.00
FROM categories c WHERE c.user_id = @uid AND c.name = 'Groceries' AND c.type = 'expense';

INSERT IGNORE INTO budgets (user_id, category_id, month_key, monthly_limit)
SELECT @uid, c.id, DATE_FORMAT(CURDATE(), '%Y-%m'), 350.00
FROM categories c WHERE c.user_id = @uid AND c.name = 'Food & Dining' AND c.type = 'expense';
