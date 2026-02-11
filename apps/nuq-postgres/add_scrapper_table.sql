-- Создание таблицы только если её нет
CREATE TABLE IF NOT EXISTS extracted_data (
    id SERIAL PRIMARY KEY,
    url VARCHAR(2048) NOT NULL,
    title TEXT,
    description TEXT,
    author VARCHAR(255),
    published_date TIMESTAMP WITH TIME ZONE,
    content TEXT,
    extracted_at TIMESTAMP WITHOUT TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    confidence FLOAT,
    extraction_method VARCHAR(50),
    category JSONB,
    tags JSONB,
    extraction_time_ms FLOAT,
    q_metric INT,
    owner VARCHAR(10) DEFAULT 'aics'
);

-- Индексы для производительности
CREATE INDEX IF NOT EXISTS idx_extracted_data_url ON extracted_data(url);
CREATE INDEX IF NOT EXISTS idx_extracted_data_extracted_at ON extracted_data(extracted_at);
CREATE INDEX IF NOT EXISTS idx_extracted_data_confidence ON extracted_data(confidence);
