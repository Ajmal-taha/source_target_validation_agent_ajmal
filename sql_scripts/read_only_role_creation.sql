/*
Creating a read only role that can be used to 
read the contents inside the database.

The role llm_readonly can access the schemas
source_schema and target schema and peform
SELECT queries on the tables inside the schemas.

The role can also access the inforamtion schema
to infer the schema of the database.

this is primarily created to provide ai agent
a safe indirect access to database with only read access.
*/

CREATE ROLE llm_readonly WITH LOGIN PASSWORD 'my_password';

GRANT CONNECT ON DATABASE source_target_db TO llm_readonly;
GRANT USAGE ON SCHEMA source_schema TO llm_readonly;
GRANT USAGE ON SCHEMA target_schema TO llm_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA source_schema TO llm_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA target_schema TO llm_readonly;

ALTER DEFAULT PRIVILEGES IN SCHEMA source_schema
  GRANT SELECT ON TABLES TO llm_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA target_schema
  GRANT SELECT ON TABLES TO llm_readonly;

ALTER ROLE llm_readonly SET statement_timeout = '15s';