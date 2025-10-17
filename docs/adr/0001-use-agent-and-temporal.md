# ADR 0001: Use OpenAI Agents SDK and Temporal for CPQ System

## Status
Accepted

## Context
We need to build a CPQ (Configure, Price, Quote) system for industrial pumps that:
- Converses naturally with buyers to gather requirements
- Validates complex business rules and constraints
- Maintains reliable state through multi-step processes
- Handles failures gracefully
- Provides audit trail and observability

## Decision
We will use:
1. **OpenAI Agents SDK** for conversational AI and tool-calling
2. **Temporal** for workflow orchestration and state management

## Rationale

### OpenAI Agents SDK
**Chosen for conversational AI because:**
- Lightweight framework with minimal abstractions
- Built-in tool calling with `@function_tool` decorator
- Automatic conversation history management
- Provider-agnostic (can switch LLMs if needed)
- Type-safe with Pydantic model support
- Simple integration with business logic

**Alternatives considered:**
- LangChain: Too heavy, more abstractions than needed
- Raw OpenAI API: Would require manual conversation management
- Custom agent framework: Unnecessary development time

### Temporal
**Chosen for orchestration because:**
- Automatic state persistence across steps
- Built-in retry and failure recovery
- Workflow versioning support
- Observable execution with Web UI
- Deterministic workflow execution
- Perfect for multi-step CPQ process (intake → select → validate → price → BOM → persist)

**Alternatives considered:**
- Plain async/await: No state persistence, manual error handling
- Celery: Task-based, not workflow-oriented
- Apache Airflow: Designed for batch/ETL, overkill for this use case
- AWS Step Functions: Cloud vendor lock-in

## Architecture Pattern

```
CLI Entry Point
    ↓
Temporal Workflow (QuoteWorkflow)
    ↓
Activities (each activity may use Agent + Tools)
    ├── CollectRequirementsActivity (uses Agent)
    ├── SelectConfigurationActivity (uses Agent + SearchCatalog tool)
    ├── ValidateConstraintsActivity (deterministic rules)
    ├── GenerateBOMActivity (deterministic calculation)
    ├── CalculatePricingActivity (deterministic calculation)
    └── PersistCanvasActivity (file I/O)
```

### Mental Model
- **State lives in Temporal**, not in the LLM
- **Agent is a tool-using function** that gathers info and proposes actions
- **Determinism via rules + tests**: Business logic in code, LLM fills conversational gaps
- **Activities are independently retryable**: Each step can fail and retry without losing progress

## Consequences

### Positive
- Clear separation of concerns (conversation vs. orchestration)
- Fault-tolerant execution with automatic retries
- Full audit trail of all workflow executions
- Easy to test (can mock activities, test workflows independently)
- Scalable: Workers can be scaled horizontally
- Maintainable: Business rules in code, not prompts

### Negative
- Requires Temporal server running (additional infrastructure)
- Learning curve for Temporal concepts (workflows, activities, task queues)
- Local development needs Temporal CLI installed
- More complex than a simple script (justified by reliability requirements)

### Neutral
- Two frameworks to maintain instead of one
- Need to manage API keys for OpenAI
- Temporal adds ~50MB to deployment

## Implementation Notes

1. **Agent Tools** (`@function_tool`):
   - SearchCatalog
   - ValidateConstraints
   - PriceCalculator
   - BOMExpander
   - PersistCanvas

2. **Temporal Activities**:
   - Wrap agent interactions as activities
   - Keep activities idempotent for safe retries
   - Set appropriate timeouts (agent conversations: 5-10 min, deterministic: 10-30 sec)

3. **State Management**:
   - Workflow state is authoritative
   - Agent responses inform state updates
   - Never rely on LLM for critical data storage

## Review Date
To be reviewed after initial implementation and 3 test scenarios pass.

## Date
2025-10-15
