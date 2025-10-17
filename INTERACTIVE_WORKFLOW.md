# Interactive CPQ Workflow - Quick Start Guide

This guide shows you how to run the interactive conversational CPQ workflow.

## Overview

The interactive workflow maintains conversation state in Temporal and allows you to have a back-and-forth conversation with the agent to gather requirements, then automatically generates a quote.

## Prerequisites

1. **Temporal Server Running**
   ```bash
   temporal server start-dev
   ```

2. **Environment Variables Set**
   Make sure your `.env` file has:
   ```
   OPENAI_API_KEY=your_key_here
   ```

## Running the Workflow

### Step 1: Start the Worker

In one terminal, start the Temporal worker:

```bash
python -m src.workflows.worker
```

You should see:
```
✓ Worker started on task queue: cpq-quote-tq
✓ Registered workflows:
  - CPQWorkflow (main multi-agent flow)
  - RequirementsWorkflow (requirements only)
  - QuoteGenerationWorkflow (quote only)
  - InteractiveCPQWorkflow (interactive conversational)
✓ Registered 5 activities
✓ OpenAI Agents plugin enabled

Worker is running. Press Ctrl+C to stop.
```

### Step 2: Run the Interactive Client

In another terminal, run the interactive client:

```bash
python -m src.workflows.interactive_client
```

## Example Conversation Flow

```
============================================================
Welcome to the Interactive Pump CPQ Assistant!
============================================================

Describe your pump requirements (or press Enter for default):
Hi, I'm looking for a pump for my chemical plant.

🚀 Starting workflow...

✓ Workflow started (ID: interactive-cpq-1234567.89)

👤 You: Hi, I'm looking for a pump for my chemical plant.

🤖 Agent: Hello! I'd be happy to help you select a pump for your chemical plant.
To get started, could you please provide me with the following information:

1. What is your name?
2. What is your company name?
3. What flow rate do you need (in gallons per minute)?

Your response: My name is Harshit and I work for amexindia

👤 You: My name is Harshit and I work for amexindia

🤖 Agent: Thank you, Harshit! Nice to meet you. Now, could you tell me:
1. What flow rate do you need (in gallons per minute)?
2. What head pressure do you require (in feet)?

Your response: I need 130 GPM at 150 feet

👤 You: I need 130 GPM at 150 feet

🤖 Agent: Great! Now I need a few more details:
1. What type of fluid will you be pumping? (e.g., water, hydrocarbon, chemical)
2. What power is available? (230V single phase or 460V three phase)

Your response: Water, and I have 230V single phase

👤 You: Water, and I have 230V single phase

🤖 Agent: Perfect! Just a couple more questions:
1. What is the environment type? (ATEX or non-ATEX)
2. Do you have a preference between budget or low maintenance?

Your response: non-ATEX and low maintenance

👤 You: non-ATEX and low maintenance

🤖 Agent: Thank you! Let me confirm all the details:
- Name: Harshit
- Company: amexindia
- Flow rate: 130 GPM
- Head pressure: 150 ft
- Fluid: Water
- Power: 230V single phase
- Environment: non-ATEX
- Preference: Low maintenance

Is this correct?

Your response: yes

👤 You: yes

✓ Workflow complete! Fetching results...

============================================================
FINAL QUOTE SUMMARY
============================================================
[Quote details with BOM, pricing, and configuration]

📄 Quote saved to: /path/to/runs/quote_12345.json

Would you like to see the full conversation history? (y/n):
```

## How It Works

1. **Conversation State**: Temporal maintains the full conversation history as workflow state
2. **Signals**: User messages are sent to the workflow via signals
3. **Queries**: The client polls the workflow to get agent responses
4. **Handoff**: When requirements are complete, the workflow automatically hands off to QuoteAgent
5. **Persistence**: The entire conversation and state is persisted by Temporal

## Key Features

- ✅ Maintains full conversation context
- ✅ Agent remembers all previously collected information
- ✅ Automatic handoff to quote generation
- ✅ Conversation history preserved
- ✅ Fault-tolerant (can resume if interrupted)

## Troubleshooting

### "Not in workflow event loop" error
Make sure the worker is running before starting the client.

### Timeout
The workflow waits 10 minutes for user input. If you take longer, the workflow will timeout.

### Connection refused
Make sure Temporal server is running on localhost:7233
