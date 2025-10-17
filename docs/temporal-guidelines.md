# Guidelines for Building with Temporal + OpenAI Agents

## Overview

This document provides comprehensive guidelines for building durable AI agents using Temporal's workflow orchestration and the OpenAI Agents SDK. This integration enables you to build agents that never lose progress, handle long-running workflows, and provide production-grade reliability.

---

## Core Architecture Principles

### Separation of Concerns

The Temporal + OpenAI Agents integration separates agent logic into two distinct components:

#### 1. Workflows (Deterministic)
- **Purpose**: Contain agent orchestration logic that coordinates model calls and tool invocations
- **Characteristics**:
  - Must be deterministic (same inputs → same outputs)
  - Can run for extended periods (days, weeks, months)
  - Resume exactly where interrupted after crashes or restarts
  - Cannot perform direct I/O operations
  - Cannot use random number generation (without seeding from workflow time)
  - Cannot make direct external API calls

- **Example**:
```python
from temporalio import workflow
from openai_agents import Agent, Runner

@workflow.defn
class MyAgent:
    @workflow.run
    async def run(self, prompt: str) -> str:
        agent = Agent(
            name="Assistant",
            instructions="Your system instructions here.",
        )
        result = await Runner.run(agent, input=prompt)
        return result.final_output
```

#### 2. Activities (Non-Deterministic)
- **Purpose**: Execute model calls and I/O-bound tool invocations
- **Characteristics**:
  - Can perform any I/O operations (API calls, database queries, file operations)
  - Have automatic retry capabilities
  - Restart from beginning if interrupted (not resumable mid-execution)
  - Can have timeouts and custom retry policies
  - Tracked individually in Temporal UI

- **Example**:
```python
from temporalio import activity

@activity.defn
async def get_weather(city: str) -> dict:
    """Get weather data from external API."""
    # Can make API calls, database queries, etc.
    response = await weather_api.get(city)
    return response.json()
```

### Golden Rule
> **"Model invocations and tool calls run inside activities, while the logic that coordinates them lives in the workflow."**

---

## Setting Up the Worker

### Basic Worker Configuration

```python
from temporalio.client import Client
from temporalio.worker import Worker
from temporalio.worker.workflow_runner import WorkflowRunner
from temporalio.contrib.openai_agents import OpenAIAgentsPlugin

async def main():
    client = await Client.connect("localhost:7233")

    worker = Worker(
        client,
        task_queue="my-task-queue",
        workflows=[MyWorkflow],
        activities=[my_activity_1, my_activity_2],
        workflow_runner=WorkflowRunner(
            plugins=[OpenAIAgentsPlugin()]
        ),
    )

    await worker.run()
```

### What OpenAIAgentsPlugin Does

The plugin automatically handles:
1. **Serialization**: Converts agent objects to/from Temporal's storage format
2. **Context Propagation**: Manages tracing and debugging context
3. **Activity Registration**: Registers model-calling activities for LLM invocations
4. **Error Handling**: Wraps agent errors appropriately for Temporal

---

## Tool Integration Patterns

### Pattern 1: Activities as Tools (Recommended for I/O)

Use `activity_as_tool` to convert Temporal activities into agent tools. This provides durability, retries, and timeouts.

```python
from temporalio import activity, workflow
from temporalio.contrib import openai_agents
from openai_agents import Agent, Runner
from datetime import timedelta

@activity.defn
async def search_database(query: str) -> list[dict]:
    """Search the product database."""
    # Database I/O operation
    results = await db.query(query)
    return results

@activity.defn
async def send_email(to: str, subject: str, body: str) -> bool:
    """Send an email notification."""
    # External API call
    await email_service.send(to, subject, body)
    return True

@workflow.defn
class CustomerServiceAgent:
    @workflow.run
    async def run(self, customer_query: str) -> str:
        agent = Agent(
            name="CustomerServiceBot",
            instructions="Help customers with their queries.",
            tools=[
                openai_agents.workflow.activity_as_tool(
                    search_database,
                    start_to_close_timeout=timedelta(seconds=30),
                    retry_policy={
                        "maximum_attempts": 3,
                    }
                ),
                openai_agents.workflow.activity_as_tool(
                    send_email,
                    start_to_close_timeout=timedelta(seconds=10),
                )
            ],
        )

        result = await Runner.run(agent, input=customer_query)
        return result.final_output
```

**When to Use:**
- ✅ External API calls (weather, databases, third-party services)
- ✅ File operations (read/write files)
- ✅ Network requests
- ✅ Operations that need retries or timeouts
- ✅ Long-running operations (>1 second)

**Benefits:**
- Automatic retries on failure
- Configurable timeouts
- Individual tracking in Temporal UI
- Durable execution

### Pattern 2: Function Tools (For Pure Computation)

Use standard `@function_tool` decorator for simple computations without external dependencies.

```python
from openai_agents import function_tool, Agent, Runner
from temporalio import workflow

@function_tool
def calculate_tax(amount: float, tax_rate: float) -> float:
    """Calculate tax on an amount."""
    return amount * tax_rate

@function_tool
def format_currency(amount: float, currency: str = "USD") -> str:
    """Format a number as currency."""
    symbols = {"USD": "$", "EUR": "€", "GBP": "£"}
    return f"{symbols.get(currency, '$')}{amount:,.2f}"

@workflow.defn
class FinanceAgent:
    @workflow.run
    async def run(self, prompt: str) -> str:
        agent = Agent(
            name="FinanceCalculator",
            instructions="Help with financial calculations.",
            tools=[calculate_tax, format_currency],
        )

        result = await Runner.run(agent, input=prompt)
        return result.final_output
```

**When to Use:**
- ✅ Pure mathematical calculations
- ✅ String formatting/parsing
- ✅ Data transformations
- ✅ Fast operations (<100ms)
- ✅ No external dependencies

**Benefits:**
- Faster execution (no activity overhead)
- Simpler code
- Can update workflow context

---

## Multi-Agent Patterns

### Agent Handoff Pattern

Multiple agents can collaborate by handing off control to each other.

```python
from openai_agents import Agent, Runner, handoff
from temporalio import workflow

@workflow.defn
class MultiAgentWorkflow:
    @workflow.run
    async def run(self, user_input: str) -> str:
        # Requirements gathering agent
        requirements_agent = Agent(
            name="RequirementsGatherer",
            instructions="Collect user requirements and hand off to specialist.",
            handoffs=[
                handoff(
                    agent="SpecialistAgent",
                    description="Hand off to specialist for processing"
                )
            ],
        )

        # Specialist processing agent
        specialist_agent = Agent(
            name="SpecialistAgent",
            instructions="Process requirements and generate solution.",
            tools=[
                # Tools for specialist...
            ],
        )

        # Run with handoff support
        result = await Runner.run(
            requirements_agent,
            input=user_input,
            agents=[specialist_agent],
        )

        return result.final_output
```

### Agents as Tools Pattern

Use one agent as a tool within another agent for hierarchical orchestration.

```python
from temporalio import workflow
from openai_agents import Agent, Runner

@workflow.defn
class HierarchicalAgent:
    @workflow.run
    async def run(self, task: str) -> str:
        # Specialized sub-agent
        research_agent = Agent(
            name="Researcher",
            instructions="Research topics thoroughly.",
            tools=[web_search, read_document],
        )

        # Main orchestrator agent
        orchestrator = Agent(
            name="Orchestrator",
            instructions="Coordinate research and writing.",
            tools=[
                research_agent.as_tool(),  # Use agent as tool
                generate_report,
            ],
        )

        result = await Runner.run(orchestrator, input=task)
        return result.final_output
```

---

## Best Practices

### 1. Workflow Design

#### DO:
- ✅ Keep workflow logic deterministic
- ✅ Use activities for all I/O operations
- ✅ Set appropriate timeouts on activities
- ✅ Design idempotent activities (safe to retry)
- ✅ Use meaningful workflow and activity names
- ✅ Structure agent instructions clearly
- ✅ Return structured data when possible

#### DON'T:
- ❌ Perform I/O directly in workflows
- ❌ Use randomness without seeding from workflow time
- ❌ Make direct API calls in workflow code
- ❌ Use non-deterministic libraries in workflows
- ❌ Store large objects in workflow state
- ❌ Create infinite loops without sleep/timers

### 2. Activity Design

#### DO:
- ✅ Make activities idempotent (can run multiple times safely)
- ✅ Set realistic timeouts based on expected duration
- ✅ Use structured return types (Pydantic models)
- ✅ Include detailed docstrings (agents read them!)
- ✅ Handle errors gracefully
- ✅ Log important operations
- ✅ Validate inputs

#### DON'T:
- ❌ Store state between activity invocations
- ❌ Rely on global variables
- ❌ Perform operations that can't be retried
- ❌ Return unserializable objects

### 3. Agent Instructions

#### DO:
- ✅ Be specific and clear about the agent's role
- ✅ Explain when to use which tools
- ✅ Provide examples in instructions if helpful
- ✅ Define success criteria
- ✅ Specify output format expectations

#### DON'T:
- ❌ Make instructions too vague
- ❌ Contradict yourself in instructions
- ❌ Overload with unnecessary details
- ❌ Assume the agent knows domain-specific knowledge

### 4. Tool Descriptions

#### DO:
- ✅ Write clear, descriptive docstrings
- ✅ Specify parameter types and constraints
- ✅ Explain what the tool returns
- ✅ Mention any prerequisites or limitations
- ✅ Include examples in docstring if complex

**Good Example:**
```python
@activity.defn
async def search_catalog(gpm: float, head_ft: float) -> dict:
    """
    Search the pump catalog by flow rate and head requirements.

    Args:
        gpm: Flow rate in gallons per minute (20-150)
        head_ft: Total head in feet (40-180)

    Returns:
        Dict with matching pump configurations including:
        - family: Pump family (P100, P200)
        - motor_hp: Motor horsepower
        - impeller: Impeller code
        - matches: List of all matching options

    If no exact match, returns nearest suggestion.
    """
    # Implementation...
```

**Bad Example:**
```python
@activity.defn
async def search(x: float, y: float) -> dict:
    """Search stuff."""
    # Implementation...
```

---

## Error Handling

### Activity Errors

```python
from temporalio import activity
from temporalio.exceptions import ApplicationError

@activity.defn
async def risky_operation(data: str) -> dict:
    try:
        result = await external_api.call(data)
        return result
    except ValidationError as e:
        # Non-retryable error
        raise ApplicationError(
            f"Invalid data: {e}",
            non_retryable=True
        )
    except NetworkError as e:
        # Retryable error (will retry based on retry policy)
        raise ApplicationError(f"Network issue: {e}")
```

### Workflow Error Handling

```python
from temporalio import workflow
from temporalio.exceptions import ActivityError

@workflow.defn
class RobustWorkflow:
    @workflow.run
    async def run(self, input: str) -> str:
        try:
            agent = Agent(
                name="Agent",
                instructions="Process input",
                tools=[...],
            )
            result = await Runner.run(agent, input=input)
            return result.final_output
        except ActivityError as e:
            # Handle activity failures
            workflow.logger.error(f"Activity failed: {e}")
            # Could fall back to default behavior
            return "Unable to process request"
```

---

## Observability & Debugging

### Logging

```python
from temporalio import workflow, activity

@activity.defn
async def my_activity(data: str) -> dict:
    activity.logger.info(f"Processing: {data}")
    result = await process(data)
    activity.logger.info(f"Completed with: {result}")
    return result

@workflow.defn
class MyWorkflow:
    @workflow.run
    async def run(self, input: str) -> str:
        workflow.logger.info(f"Workflow started with: {input}")
        # Workflow logic...
        workflow.logger.info("Workflow completed")
        return result
```

### Temporal Web UI

Access at `http://localhost:8233` to:
- View workflow execution history
- See activity timelines
- Inspect input/output payloads
- Debug failed executions
- Monitor active workers

### Query Handlers

Expose workflow state for external queries:

```python
@workflow.defn
class QueryableWorkflow:
    def __init__(self):
        self._status = "initializing"

    @workflow.run
    async def run(self, input: str) -> str:
        self._status = "processing"
        # Work...
        self._status = "completed"
        return result

    @workflow.query
    def get_status(self) -> str:
        return self._status
```

Query from client:
```python
status = await handle.query("get_status")
```

---

## Testing

### Testing Activities

```python
import pytest
from src.workflows.activities import act_search_catalog

@pytest.mark.asyncio
async def test_search_catalog():
    result = await act_search_catalog(gpm=75, head_ft=100)
    assert result["family"] == "P100"
    assert result["motor_hp"] == 5
```

### Testing Workflows

```python
import pytest
from temporalio.testing import WorkflowEnvironment
from src.workflows.quote_workflow import QuoteWorkflow

@pytest.mark.asyncio
async def test_quote_workflow():
    async with WorkflowEnvironment() as env:
        # Register activities
        worker = Worker(
            env.client,
            task_queue="test-queue",
            workflows=[QuoteWorkflow],
            activities=[...],
        )

        async with worker:
            result = await env.client.execute_workflow(
                QuoteWorkflow.run,
                test_input,
                id="test-workflow",
                task_queue="test-queue",
            )

            assert result.status == "success"
```

---

## Performance Optimization

### 1. Minimize Workflow State

```python
# BAD - Storing large data in workflow
@workflow.defn
class BadWorkflow:
    def __init__(self):
        self._large_data = []  # Stored in every event

    @workflow.run
    async def run(self, input: str) -> str:
        self._large_data.append(huge_object)  # Creates large history
        # ...

# GOOD - Store references, fetch in activities
@workflow.defn
class GoodWorkflow:
    @workflow.run
    async def run(self, input: str) -> str:
        data_id = await workflow.execute_activity(
            store_data,
            huge_object,
            start_to_close_timeout=timedelta(seconds=10)
        )
        # Later fetch by ID if needed
```

### 2. Parallel Activity Execution

```python
import asyncio
from temporalio import workflow

@workflow.defn
class ParallelWorkflow:
    @workflow.run
    async def run(self, items: list[str]) -> list[dict]:
        # Execute activities in parallel
        results = await asyncio.gather(*[
            workflow.execute_activity(
                process_item,
                item,
                start_to_close_timeout=timedelta(seconds=30)
            )
            for item in items
        ])
        return results
```

### 3. Appropriate Timeouts

```python
# Fast operations
fast_tool = openai_agents.workflow.activity_as_tool(
    quick_lookup,
    start_to_close_timeout=timedelta(seconds=5)
)

# Slow operations
slow_tool = openai_agents.workflow.activity_as_tool(
    complex_computation,
    start_to_close_timeout=timedelta(minutes=5)
)
```

---

## Common Patterns

### Pattern: Requirements → Processing → Output

```python
@workflow.defn
class ThreePhaseWorkflow:
    @workflow.run
    async def run(self, user_input: str) -> dict:
        # Phase 1: Gather requirements
        requirements_agent = Agent(
            name="RequirementsGatherer",
            instructions="Collect detailed requirements from user.",
        )
        requirements = await Runner.run(
            requirements_agent,
            input=user_input
        )

        # Phase 2: Process with tools
        processing_agent = Agent(
            name="Processor",
            instructions="Process requirements using available tools.",
            tools=[search_tool, validate_tool, calculate_tool],
        )
        processed = await Runner.run(
            processing_agent,
            input=requirements.final_output
        )

        # Phase 3: Format output
        result = await workflow.execute_activity(
            format_output,
            processed.final_output,
            start_to_close_timeout=timedelta(seconds=10)
        )

        return result
```

### Pattern: Human-in-the-Loop

```python
from temporalio import workflow

@workflow.defn
class ApprovalWorkflow:
    @workflow.run
    async def run(self, request: str) -> str:
        # Agent generates proposal
        agent = Agent(
            name="ProposalGenerator",
            instructions="Generate proposal based on request.",
            tools=[...],
        )
        proposal = await Runner.run(agent, input=request)

        # Wait for human approval (signal)
        approved = await workflow.wait_condition(
            lambda: self._approval_received
        )

        if approved:
            # Proceed with execution
            result = await workflow.execute_activity(
                execute_proposal,
                proposal.final_output,
                start_to_close_timeout=timedelta(minutes=10)
            )
            return result
        else:
            return "Proposal rejected"

    @workflow.signal
    async def approve(self):
        self._approval_received = True
```

---

## Limitations & Constraints

### Unsupported Features

The Temporal + OpenAI Agents integration does **NOT** support:

- ❌ **Streaming agents** - Only non-streaming response formats
- ❌ **Voice agents** - Audio input/output not supported
- ❌ **LocalShellTool** - Unsuitable for distributed environments
- ❌ **ComputerTool** - Desktop automation not supported
- ❌ **SQLiteSession storage** - Use Temporal's state instead
- ❌ **REPL utilities** - Interactive tools not compatible

### Supported Model Providers

- ✅ **OpenAI** (GPT-4, GPT-3.5, etc.)
- ✅ **LiteLLM** (supports Anthropic, Azure, etc.)
- ❌ Direct Anthropic SDK (use via LiteLLM)

### Context Limitations

- **Activity-based tools**: Receive read-only context copies (cannot update workflow context)
- **Function tools**: Can update workflow context directly

---

## Migration Checklist

If migrating from standalone OpenAI Agents to Temporal integration:

- [ ] Identify all I/O operations and convert to activities
- [ ] Add `@workflow.defn` to agent runner classes
- [ ] Add `@activity.defn` to tool functions with I/O
- [ ] Set up worker with `OpenAIAgentsPlugin`
- [ ] Convert tools to use `activity_as_tool` pattern
- [ ] Add appropriate timeouts to all activities
- [ ] Set up Temporal server (dev or production)
- [ ] Update client code to use Temporal client
- [ ] Add error handling for activity failures
- [ ] Set up logging and observability
- [ ] Write tests for workflows and activities
- [ ] Configure retry policies for activities

---

## Additional Resources

- **Temporal Python SDK Docs**: https://docs.temporal.io/dev-guide/python
- **OpenAI Agents SDK**: https://github.com/openai/openai-agents-python
- **Temporal Samples**: https://github.com/temporalio/samples-python/tree/main/openai_agents
- **Temporal Web UI**: http://localhost:8233 (when running dev server)

---

## Quick Reference

### Workflow Template

```python
from temporalio import workflow
from openai_agents import Agent, Runner

@workflow.defn
class MyWorkflow:
    @workflow.run
    async def run(self, input: str) -> str:
        agent = Agent(
            name="AgentName",
            instructions="Clear instructions here.",
            tools=[...],
        )
        result = await Runner.run(agent, input=input)
        return result.final_output
```

### Activity Template

```python
from temporalio import activity

@activity.defn
async def my_activity(param: str) -> dict:
    """Clear description of what this does."""
    # I/O operations here
    return result
```

### Worker Template

```python
from temporalio.client import Client
from temporalio.worker import Worker
from temporalio.worker.workflow_runner import WorkflowRunner
from temporalio.contrib.openai_agents import OpenAIAgentsPlugin

async def main():
    client = await Client.connect("localhost:7233")
    worker = Worker(
        client,
        task_queue="my-queue",
        workflows=[MyWorkflow],
        activities=[my_activity],
        workflow_runner=WorkflowRunner(
            plugins=[OpenAIAgentsPlugin()]
        ),
    )
    await worker.run()

if __name__ == "__main__":
    asyncio.run(main())
```

---

**Last Updated**: 2025-10-16
