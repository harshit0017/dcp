"""Interactive CLI for the Temporal-backed CPQ agent."""
from __future__ import annotations

import asyncio
import contextlib
import uuid

from temporalio.client import Client
from temporalio.worker import Worker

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


async def _read_input(prompt: str) -> str:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: input(prompt))


async def _await_new_assistant_message(handle, last_seen: int) -> int:
    """Wait for new assistant messages and print them. Returns updated last_seen index."""
    prev_count = last_seen
    max_wait_cycles = 10  # 2 seconds max (10 * 0.2s)
    cycles_without_change = 0

    # Wait at least once to give the workflow time to respond
    await asyncio.sleep(0.2)

    while cycles_without_change < max_wait_cycles:
        history = await handle.query("conversation_history")
        current_count = len(history)

        if current_count > prev_count:
            # New messages arrived - print all new assistant messages
            new_messages = history[prev_count:]
            assistant_messages = [msg for msg in new_messages if msg["role"] == "assistant"]

            if assistant_messages:
                for message in assistant_messages:
                    print(f"\n🤖 Agent: {message['content']}\n")

            prev_count = current_count
            cycles_without_change = 0  # Reset counter when we see new messages
        else:
            cycles_without_change += 1

        await asyncio.sleep(0.2)

    return prev_count


async def run_cli() -> None:
    client = await Client.connect("localhost:7233")

    from temporalio.contrib.openai_agents import OpenAIAgentsPlugin

    try:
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
    except RuntimeError as err:
        cause = err.__cause__
        if cause:
            print(f"Failed to initialise worker: {cause!r}")
        raise

    worker_task = asyncio.create_task(worker.run())

    try:
        workflow_id = f"cpq-chat-{uuid.uuid4()}"
        handle = await client.start_workflow(
            QuoteWorkflow.run,
            id=workflow_id,
            task_queue=TASK_QUEUE,
        )

        print("============================================================")
        print(" Welcome to the Pump CPQ Conversational Assistant")
        print("============================================================\n")

        last_seen = await _await_new_assistant_message(handle, 0)

        while True:
            status = await handle.query("status")
            if status["completed"]:
                canvas_path = status.get("canvas_path", "")
                print("✅ Quote completed!")
                if canvas_path:
                    print(f"📄 Saved quote at: {canvas_path}")
            user_input = (await _read_input("You: ")).strip()
            if user_input.lower() in {"exit", "quit"}:
                print("Ending conversation without generating a quote.")
                handle.cancel()
                break

            await handle.signal("submit_user_input", user_input)
            last_seen = await _await_new_assistant_message(handle, last_seen)

        with contextlib.suppress(asyncio.CancelledError):
            await handle.result()

    finally:
        worker_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await worker_task


def main() -> None:
    asyncio.run(run_cli())


if __name__ == "__main__":
    main()
