"""Skill vocabulary used to normalise Claude's output and as a no-API keyword fallback."""
import re

# canonical name -> regex aliases
SKILLS: dict[str, list[str]] = {
    # languages
    "Python": [r"\bpython\b"], "JavaScript": [r"\bjavascript\b", r"\bjs\b"], "TypeScript": [r"\btypescript\b"],
    "Java": [r"\bjava\b(?!script)"], "Go": [r"\bgolang\b", r"\bgo\s+(language|lang)\b"], "SQL": [r"\bsql\b"],
    "C#": [r"c#", r"\.net\b"], "Bash": [r"\bbash\b", r"\bshell scripting\b"],
    # GenAI
    "LLMs": [r"\bllms?\b", r"large language models?"], "Generative AI": [r"\bgen\s?ai\b", r"generative ai"],
    "RAG": [r"\brag\b", r"retrieval[- ]augmented"], "Prompt engineering": [r"prompt engineering", r"\bprompting\b"],
    "AI agents": [r"\bai agents?\b", r"\bagentic\b", r"\bmulti-agent\b"], "LangChain": [r"langchain"],
    "LangGraph": [r"langgraph"], "LlamaIndex": [r"llama\s?index"], "Fine-tuning": [r"fine[- ]tun"],
    "Evals": [r"\bevals?\b", r"\bevaluations? (framework|harness|of (llm|model))"],
    "Vector databases": [r"vector (db|database|store|search)", r"\bpinecone\b", r"\bweaviate\b", r"\bpgvector\b", r"\bqdrant\b"],
    "Embeddings": [r"\bembeddings?\b"], "MCP": [r"\bmcp\b", r"model context protocol"],
    "OpenAI API": [r"openai api", r"\bgpt-?\d"], "Claude / Anthropic API": [r"\bclaude\b", r"anthropic api"],
    "Machine learning": [r"machine learning", r"\bml\b"], "Deep learning": [r"deep learning"],
    "PyTorch": [r"pytorch"], "TensorFlow": [r"tensorflow"], "NLP": [r"\bnlp\b", r"natural language processing"],
    "Computer vision": [r"computer vision"], "MLOps": [r"\bmlops\b", r"\bllmops\b"],
    # cloud / infra
    "AWS": [r"\baws\b", r"amazon web services"], "Azure": [r"\bazure\b"], "GCP": [r"\bgcp\b", r"google cloud"],
    "Kubernetes": [r"kubernetes", r"\bk8s\b"], "Docker": [r"\bdocker\b", r"\bcontainers?\b"],
    "Terraform": [r"terraform"], "CI/CD": [r"ci/cd", r"\bcicd\b", r"continuous (integration|delivery)"],
    "Linux": [r"\blinux\b"], "Networking": [r"\bnetworking\b", r"tcp/ip", r"\bdns\b"],
    "Security": [r"\bsecurity\b", r"\bsso\b", r"\bsaml\b", r"\boauth\b"],
    "Observability": [r"observability", r"monitoring", r"\blogging\b"],
    # data
    "Spark": [r"\bspark\b", r"pyspark"], "Databricks": [r"databricks"], "Snowflake": [r"snowflake"],
    "Data engineering": [r"data engineering", r"\betl\b", r"\belt\b", r"data pipelines?"],
    "Data warehousing": [r"data warehous", r"\bbigquery\b", r"\bredshift\b"], "dbt": [r"\bdbt\b"],
    "Kafka": [r"\bkafka\b"], "PostgreSQL": [r"postgres"], "MongoDB": [r"mongodb"],
    "Data analytics": [r"\banalytics\b"], "BI tools": [r"power bi", r"tableau", r"looker"],
    # web / integration
    "REST APIs": [r"\brest\b", r"\bapis?\b", r"restful"], "GraphQL": [r"graphql"], "Webhooks": [r"webhooks?"],
    "System integration": [r"integrations?\b", r"\bmiddleware\b"], "SaaS": [r"\bsaas\b"],
    "Microservices": [r"microservices?"], "React": [r"\breact\b"], "Node.js": [r"node\.?js"],
    # pre-sales / customer-facing
    "Product demos": [r"\bdemos?\b", r"demonstrations?"], "Proofs of concept": [r"\bpocs?\b", r"proofs? of concept", r"\bpilots?\b"],
    "Technical discovery": [r"\bdiscovery\b"], "Solution design": [r"solution (design|architecture)", r"architect(ing)? solutions"],
    "RFP / RFI responses": [r"\brfps?\b", r"\brfis?\b", r"\brfqs?\b"], "Stakeholder management": [r"stakeholder"],
    "Executive communication": [r"(c-level|c-suite|executive) (stakeholders|audiences|communication|presence)"],
    "Presentation skills": [r"presentation skills", r"\bpresent(ing)? to\b"],
    "Enterprise sales": [r"enterprise (sales|customers|accounts)", r"sales cycles?"],
    "Customer success": [r"customer success"], "Technical writing": [r"technical writing", r"documentation"],
    "Workshops / training": [r"\bworkshops?\b", r"\benablement\b"], "Value selling": [r"value selling", r"\bmeddpicc\b", r"\bmeddic\b", r"business case"],
    "CRM (Salesforce)": [r"salesforce", r"\bcrm\b", r"hubspot"], "Project management": [r"project management"],
    "Agile": [r"\bagile\b", r"\bscrum\b"],
    # domains / languages spoken
    "Fintech / payments": [r"\bfintech\b", r"\bpayments?\b"], "Crypto / blockchain": [r"\bcrypto", r"blockchain", r"web3"],
    "Arabic": [r"\barabic\b"], "English": [r"\benglish\b"], "French": [r"\bfrench\b"],
}

_COMPILED = {k: [re.compile(p, re.I) for p in v] for k, v in SKILLS.items()}
_CANON = {k.lower(): k for k in SKILLS}


def find_skills(text: str) -> list[str]:
    return [k for k, pats in _COMPILED.items() if any(p.search(text or "") for p in pats)]


def canonical(skill: str) -> str:
    """Map a free-text skill from Claude onto the vocabulary when it clearly matches, else keep it."""
    s = skill.strip()
    if s.lower() in _CANON:
        return _CANON[s.lower()]
    hits = find_skills(s)
    if len(hits) == 1 and len(s) <= 40:
        return hits[0]
    return s[:60]
