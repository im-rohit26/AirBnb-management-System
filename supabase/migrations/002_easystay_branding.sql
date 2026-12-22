-- EasyStay Namibia branding, registration, website, and banking details columns
ALTER TABLE properties ADD COLUMN IF NOT EXISTS registration_no VARCHAR(100) DEFAULT '16657091';
ALTER TABLE properties ADD COLUMN IF NOT EXISTS website VARCHAR(255) DEFAULT 'www.easystaynamibia.com';
ALTER TABLE properties ADD COLUMN IF NOT EXISTS bank_name VARCHAR(150) DEFAULT 'FNB Namibia';
ALTER TABLE properties ADD COLUMN IF NOT EXISTS bank_account_name VARCHAR(150) DEFAULT 'EasyStay Homes';
ALTER TABLE properties ADD COLUMN IF NOT EXISTS bank_account_number VARCHAR(100) DEFAULT '64291630943';
