# CPQ Agent - Industrial Pump Configuration System

An AI-powered Configure, Price, Quote (CPQ) system for industrial pumps, built with OpenAI Agents SDK and Temporal workflow orchestration.

## Overview

This system uses an AI agent to:
1. Converse with buyers to gather requirements
2. Select appropriate pump configurations
3. Validate technical constraints
4. Generate Bill of Materials (BOM)
5. Calculate pricing with discounts
6. Output a complete CPQ Canvas quote

## Architecture

- **Agent Framework**: OpenAI Agents SDK for conversational AI
- **Workflow Orchestration**: Temporal for reliable, fault-tolerant execution
- **State Management**: Temporal workflows maintain state
- **Data Storage**: Local CSV/JSON files

## Project Structure

```
cpq-agent/
├── data/                          # Input data files
│   ├── catalog.csv               # Pump families & specifications
│   ├── options.csv               # Configuration options & constraints
│   ├── flow_head_map.csv         # GPM/Head to configuration mapping
│   ├── bom_rules.json            # Bill of Materials rules
│   └── pricing_rules.json        # Pricing & discount rules
├── src/
│   ├── agent/                    # Agent configuration
│   ├── tools/                    # Agent tools (5 core tools)
│   ├── workflows/                # Temporal workflows & activities
│   ├── models/                   # Pydantic models
│   └── cli/                      # CLI entry point
├── tests/                        # Test scenarios
├── runs/                         # Generated quotes
└── docs/adr/                     # Architecture decision records
```

## Prerequisites

- Python 3.9+
- Temporal CLI (for local development server)

## Installation

### 1. Install Temporal CLI

```bash
# macOS
brew install temporal

# Or download from: https://github.com/temporalio/cli/releases
```

### 2. Set up Python environment

```bash
# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### 3. Configure environment variables

```bash
# Copy .env.example to .env and add your API key
cp .env.example .env

# Edit .env and add:
OPENAI_API_KEY=your_api_key_here
```

## Running the System

### Terminal 1: Start Temporal Server

```bash
temporal server start-dev --db-filename temporal.db
```

Access Temporal Web UI at: http://localhost:8233

### Terminal 2: Start Worker

```bash
python -m src.workers.quote_worker
```

### Terminal 3: Run Quote CLI

```bash
python -m src.cli.start_quote --customer "Sam" --company "Acme Co"
```

## Usage

The CLI starts an interactive conversation where the agent will ask questions to gather:

- Flow rate (GPM)
- Head pressure (feet)
- Fluid type
- Available power (230V_1ph or 460V_3ph)
- Environment (ATEX/non-ATEX)
- Budget vs maintenance preference

After collecting requirements, the system will:
1. Search the catalog
2. Validate configuration constraints
3. Generate BOM
4. Calculate pricing
5. Save quote to `runs/quote-<timestamp>.json` and `.md`

## Business Rules

### Selection Logic
- Use flow/head to select pump family and motor HP
- If multiple options match, pick lowest HP
- Material: CastIron (default) or Stainless (for corrosive/ATEX)
- Seal: Packing (budget) or Mechanical (low maintenance)
- Mount: CloseCoupled (HP ≤ 7.5) or Base

### Constraints
- **230V_1ph** → requires motor HP ≤ 3
- **460V_3ph** → requires motor HP ≥ 5
- **CloseCoupled** → requires motor HP ≤ 7.5
- **ATEX** → requires Stainless + Mechanical + 460V_3ph + Base + HP ≥ 5

### Pricing
- List price = sum of all BOM component prices
- Net price = list × (1 - discount%/100)
- Default discount = 20%

## Testing

Run the test scenarios:

```bash
pytest tests/test_scenarios.py -v
```

Expected scenarios:
1. **Small, budget**: 40 GPM @ 60 ft → P100, 3HP, 230V_1ph (~$1,412)
2. **Medium, low maintenance**: 75 GPM @ 100 ft → P100, 5HP, 460V_3ph (~$1,908)
3. **ATEX environment**: 120 GPM @ 150 ft → P200, 10HP, ATEX package (~$4,332)

## Development

### Adding New Tools

Tools are defined in `src/tools/` using the `@function_tool` decorator:

```python
from agents import function_tool

@function_tool
def my_tool(param: str) -> dict:
    """Tool description for the agent.

    Args:
        param: Parameter description

    Returns:
        Result dictionary
    """
    # Implementation
    return {"result": "value"}
```

### Modifying Workflows

Workflows are in `src/workflows/` and use Temporal SDK patterns:

```python
from temporalio import workflow

@workflow.defn
class MyWorkflow:
    @workflow.run
    async def run(self, input: str) -> dict:
        # Workflow logic
        pass
```

## Reference Documentation

- `openai_agents_sdk_reference.md` - OpenAI Agents SDK usage guide
- `temporal_sdk_reference.md` - Temporal workflow patterns
- `docs/adr/0001-use-agent-and-temporal.md` - Architecture decisions

## License

MIT License

## Support

For issues or questions, please refer to:
- OpenAI Agents SDK: https://github.com/openai/openai-agents-python
- Temporal Docs: https://docs.temporal.io/develop/python
