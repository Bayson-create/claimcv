"""Skill vocabulary. Aliases collapse to one canonical name."""

from __future__ import annotations

import re

_RAW = """
Python: python3
Java
JavaScript: js, ecmascript
TypeScript: ts
Go: golang
Rust
C++: cpp
C#: csharp
Kotlin
Swift
Ruby
PHP
Scala
R language: rstats
SQL
Bash: shell scripting
MATLAB
HTML
CSS
React: react.js, reactjs
Vue: vue.js, vuejs
Angular
Svelte
Next.js: nextjs
Node.js: nodejs, node
Django
Flask
FastAPI
Spring Boot: springboot, spring
Rails: ruby on rails
.NET: dotnet, asp.net
GraphQL
gRPC
REST: rest api, rest apis, restful
WebSocket: websockets
PostgreSQL: postgres
MySQL
SQLite
MongoDB
Redis
Elasticsearch: elastic search
ClickHouse
DuckDB
Snowflake
BigQuery
Cassandra
Kafka: apache kafka
RabbitMQ
Airflow: apache airflow
Spark: apache spark, pyspark
Flink: apache flink
dbt
Docker: containers, containerisation, containerization, 容器化
Kubernetes: k8s
Helm
Terraform
Ansible
AWS: amazon web services
Azure
GCP: google cloud, google cloud platform
Linux
Nginx
CI/CD: ci-cd, continuous integration, continuous delivery, 持续集成
GitHub Actions
GitLab CI
Jenkins
Git
Prometheus
Grafana
OpenTelemetry
Datadog
Observability: monitoring, 可观测性
PyTorch
TensorFlow
scikit-learn: sklearn
Pandas
NumPy
Machine learning: 机器学习, ml models
Deep learning: 深度学习
Computer vision: 计算机视觉
NLP: natural language processing, 自然语言处理
LLM: llms, large language model, large language models, 大语言模型, 大模型
RAG: retrieval-augmented generation, retrieval augmented generation, 检索增强生成
Fine-tuning: finetuning, 微调
MLOps
A/B testing: ab testing, a/b tests, a/b test, experimentation, a/b 测试
Statistics: statistical analysis, 统计分析
Data engineering: data pipelines, data pipeline, 数据工程, 数据管道
Tableau
Power BI
Looker
Excel
Figma
User research: usability testing, 用户研究, 可用性测试
Accessibility: wcag, a11y, 无障碍
Design systems: design system, 设计系统
Product management: 产品管理
Agile: scrum, kanban, 敏捷
Stakeholder management: 干系人管理
Technical writing: 技术写作
Mentoring: mentored, coaching, 指导新人
Incident response: on-call, oncall, 值班, 故障响应
Security: application security, 信息安全
OAuth: oauth2, oidc
Distributed systems: 分布式系统
Microservices: microservice, 微服务
System design: 系统设计
Embedded systems: embedded software, 嵌入式
ROS 2: ros2
CARLA
Simulink
SEO
Salesforce
SAP
Jira
"""


def _parse(raw: str) -> dict[str, str]:
    table: dict[str, str] = {}
    for line in raw.strip().splitlines():
        name, _, aliases = line.partition(":")
        name = name.strip()
        for alias in (name, *aliases.split(",")):
            if alias.strip():
                table[alias.strip().lower()] = name
    return table


ALIASES = _parse(_RAW)
# These are ordinary English words too, so they only count in their usual capitalised form.
_CASE_SENSITIVE = {
    "go": "Go",
    "rust": "Rust",
    "swift": "Swift",
    "react": "React",
    "spark": "Spark",
    "helm": "Helm",
    "rest": "REST",
    "excel": "Excel",
    "node": "Node",
    "spring": "Spring",
    "express": "Express",
    "ruby": "Ruby",
    "rails": "Rails",
    "looker": "Looker",
    "ts": "TS",
    "js": "JS",
    "flask": "Flask",
    "flink": "Flink",
    "angular": "Angular",
    "scala": "Scala",
    "sap": "SAP",
    "azure": "Azure",
}


def _pattern() -> re.Pattern[str]:
    parts = []
    for alias in sorted(ALIASES, key=len, reverse=True):
        if alias in _CASE_SENSITIVE:
            parts.append(re.escape(_CASE_SENSITIVE[alias]))
        else:
            parts.append(f"(?i:{re.escape(alias)})")
    joined = "|".join(parts)
    return re.compile(rf"(?<![A-Za-z0-9_.+#@])(?:{joined})(?![A-Za-z0-9_+#]|\.[A-Za-z])")


_SKILL = _pattern()


def find_skills(text: str) -> list[tuple[str, int, int]]:
    """Canonical skill, start, end. Sentence-initial 'Go' as a verb is ignored."""
    found = []
    for match in _SKILL.finditer(text):
        word = match.group(0)
        if word == "Go" and re.match(r"\s+(?:to|beyond|for|ahead|through)\b", text[match.end() :]):
            continue
        found.append((ALIASES[word.lower()], match.start(), match.end()))
    return found


def skill_names(text: str) -> set[str]:
    return {name for name, _, _ in find_skills(text)}
