"""Temporal worker entry point for the CPQ workflow."""
from __future__ import annotations

import asyncio

from temporalio.client import Client
from temporalio.worker import Worker
from temporalio.contrib.openai_agents import OpenAIAgentsPlugin

from src.workflows.activities import (
    run_agent_turn,
    select_configuration,
    validate_configuration_activity,
    expand_bom_activity,
    calculate_pricing_activity,
    persist_canvas_activity,
)
from src.workflows.quote_workflow import QuoteWorkflow

TASK_QUEUE = "cpq-task-queue"


async def main() -> None:
    client = await Client.connect("localhost:7233")
    worker = Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[QuoteWorkflow],
        activities=[
            run_agent_turn,
            select_configuration,
            validate_configuration_activity,
            expand_bom_activity,
            calculate_pricing_activity,
            persist_canvas_activity,
        ],
        plugins=[OpenAIAgentsPlugin()],
    )
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
