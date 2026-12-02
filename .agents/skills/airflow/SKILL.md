---
name: Airflow Expert v2.0
description: Enterprise-grade Apache Airflow skill with strict architectural patterns. PostgreSQL-only, Docker-based, no Kubernetes. Defines orchestration vs execution separation, resilient scheduling with 6 retry attempts, comprehensive testing, observability, and security standards.
---

# Airflow Expert v2.0

This skill defines the non-negotiable rules and excellence standards for creating any project using Apache Airflow. **PostgreSQL is mandatory** — no SQLite allowed. Whenever requested to create or maintain an Airflow project, **you must strictly follow these guidelines**, where DAGs act as organizers and Tasks as executors.

## 1. Topology and Directory Structure
Airflow can operate isolated (Standalone) or integrated into a larger application (e.g., DDD, Clean, SOLID architecture).
The folder structure must adapt to this, maintaining the following patterns:

### 1.1 Root Location
- **Standalone:** The `airflow` folder must be placed at the **root** of the project.
- **Integrated (App/DDD):** The `airflow` folder must be placed inside `src/` (e.g., `src/airflow/`).

### 1.2 Internal Structure of the `airflow` folder
Regardless of whether it is at the root or within `src/`, the `airflow` folder MUST contain:
- `dags/`: Contains ONLY the DAG declaration files (the orchestrators).
- `scripts/`: Contains the execution Python scripts (the Tasks). Every script must have descriptive naming (e.g., `name_of_task.py`). For instance: a script that downloads an Official Gazette using Playwright will be in this folder.
- `data/`: Directory where Airflow will save locally processed/downloaded files. IMPORTANT: Whenever downloading a file, the task script must validate if the file already exists in the `data` folder to prevent any form of duplication.
- `tests/`: Contains all test files (see section 9).

### 1.3 Configuration Structure (`config/` folder)
There must always be a `config/` folder at the root of the project to parameterize the system. (Note: in integrated applications, if this folder already exists, use it).
- **Volumes (Local vs PROD):** Definitions should make maintenance fluid. There must be dev and PROD configurations, keeping one line pointing to the `data` folder for local processing, and another line **commented out** pointing to the folder within the volume when running in Production (as the volume might be on separate storage or cloud).
- **Database:** PostgreSQL is mandatory for all environments (see section 3.2).

## 2. Design Philosophy: The DAG -&gt; Executes -&gt; Script.py Mechanics
- **DAGs organize:** The DAG, located in the `dags/` folder, will always have the role of executing at the planned time and conditions.
- **Tasks execute:** The task (e.g., `script.py` inside the `scripts/` folder) does the heavy lifting. The flow will always be: DAG -&gt; executes -&gt; script.py.

### 2.1 Task Implementation Patterns
- **Pattern A (Scripts - Default):** DAG -&gt; BashOperator -&gt; `scripts/task.py` (standard for complex logic)
- **Pattern B (TaskFlow):** Decorators `@task` with inline logic (recommended for simple transformations)
- **Pattern C (Hybrid - Preferred):** TaskFlow for orchestration, scripts for heavy execution

## 3. Deployment (`deployment/` folder)
There must be a `deployment/` folder at the root of the project containing Airflow's initialization files. It must never be duplicated if the folder already exists.
- **Golden Rule:** Airflow **must always run via Docker**.
- Existing or not, the process must generate inside `deployment/` the `dockerfile.airflow` (or similar) parameterized with the container run configurations.

### 3.1 Executor Configuration
- **Development:** LocalExecutor (single-node, parallel tasks)
- **Production:** CeleryExecutor (multi-worker) or LocalExecutor if single-node sufficient
- **NEVER use** SequentialExecutor (prohibited)

### 3.2 Database (PostgreSQL Mandatory)
- **ALL environments** must use PostgreSQL — SQLite is strictly prohibited.
- **Configuration:**
  ```yaml
  # docker-compose.yml
  postgres:
    image: postgres:15-alpine
    environment:
      POSTGRES_USER: airflow
      POSTGRES_PASSWORD: airflow
      POSTGRES_DB: airflow
    volumes:
      - postgres_data:/var/lib/postgresql/data